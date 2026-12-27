"""Tradução contra um servidor local que imita o Ollama e a API do Claude."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import anthropic
import pytest

from tradutor_cartoon import cli
from tradutor_cartoon.modelos import Balao, Caixa, Linha, Pagina
from tradutor_cartoon.tradutor import ErroDeTraducao
from tradutor_cartoon.tradutor_claude import TradutorClaude
from tradutor_cartoon.tradutor_ollama import TradutorOllama, endereco

INGLES = Path(__file__).parent / "paginas" / "en.png"


def mensagem(texto, stop_reason="end_turn"):
    return 200, {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": "claude-opus-5-6",
        "content": [
            {"type": "thinking", "thinking": "", "signature": "x"},
            {"type": "text", "text": texto},
        ],
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {"input_tokens": 1, "output_tokens": 1},
    }


def erro(status, tipo="api_error"):
    return status, {"type": "error", "error": {"type": tipo, "message": "falhou"}}


def ollama(conteudo, motivo="stop"):
    return 200, {"message": {"role": "assistant", "content": conteudo}, "done_reason": motivo}


def traduzir_tudo(pedido):
    falas = json.loads(pedido["messages"][-1]["content"])["pagina"]
    if "format" in pedido:  # Ollama
        return ollama(json.dumps({str(f["id"]): "T:" + f["texto"] for f in falas if f["traduzir"]}))
    return mensagem(
        json.dumps(
            {"falas": [{"id": f["id"], "traducao": "T:" + f["texto"]} for f in falas if f["traduzir"]]}
        )
    )


class API:
    def __init__(self):
        self.pedidos = []
        self.cabecalhos = []
        self.respostas = []  # usadas em ordem; depois delas, traduz tudo


@pytest.fixture
def api(monkeypatch):
    estado = API()

    class Rota(BaseHTTPRequestHandler):
        def do_POST(self):
            pedido = json.loads(self.rfile.read(int(self.headers["content-length"])))
            estado.pedidos.append(pedido)
            estado.cabecalhos.append(self.headers)
            status, corpo = estado.respostas.pop(0) if estado.respostas else traduzir_tudo(pedido)
            dados = json.dumps(corpo).encode()
            self.send_response(status)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(dados)))
            self.end_headers()
            self.wfile.write(dados)

        def log_message(self, *_):
            pass

    servidor = HTTPServer(("127.0.0.1", 0), Rota)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    estado.url = f"http://127.0.0.1:{servidor.server_port}"
    monkeypatch.setenv("ANTHROPIC_BASE_URL", estado.url)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "teste")
    monkeypatch.setenv("OLLAMA_HOST", estado.url)
    yield estado
    servidor.shutdown()
    servidor.server_close()


@pytest.fixture
def tradutor(api):
    return TradutorClaude(anthropic.Anthropic(base_url=api.url, api_key="teste", max_retries=0))


def pagina(*falas):
    caixa = Caixa(0, 0, 10, 10)
    return Pagina(
        100,
        100,
        baloes=[Balao([Linha(caixa, t, 1.0)], caixa, idioma=i, texto=t) for t, i in falas],
    )


def test_traduz_a_pagina_em_uma_chamada(api, tradutor):
    p = pagina(("どこへ行くの？", "ja"), ("助けて！", "ja"))
    tradutor.traduzir(p, "pt-BR")
    assert [b.traducao for b in p.baloes] == ["T:どこへ行くの？", "T:助けて！"]
    assert p.para_dict()["idioma_destino"] == "pt-BR"
    assert len(api.pedidos) == 1
    assert api.pedidos[0]["fallbacks"] == "default"
    assert "server-side-fallback-2026-07-01" in api.cabecalhos[0]["anthropic-beta"]


def test_nao_paga_pelo_que_nao_precisa(api, tradutor):
    p = pagina(("...!?", "ja"), ("JÁ ESTÁ EM PORTUGUÊS", "pt"))
    tradutor.traduzir(p, "pt-BR")
    assert api.pedidos == []
    assert [b.traducao for b in p.baloes] == ["...!?", "JÁ ESTÁ EM PORTUGUÊS"]


def test_variantes_do_chines_sao_destinos_diferentes(api, tradutor):
    tradutor.traduzir(pagina(("我们快走吧", "zh-Hans")), "zh-Hans")
    assert api.pedidos == []
    tradutor.traduzir(pagina(("我们快走吧", "zh-Hans")), "zh-Hant")
    assert len(api.pedidos) == 1


def test_falas_repetidas_vem_da_memoria_e_viram_contexto(api, tradutor):
    tradutor.traduzir(pagina(("UM", "en"), ("DOIS", "en")), "pt-BR")
    p = pagina(("DOIS", "en"), ("TRES", "en"))
    tradutor.traduzir(p, "pt-BR")
    assert [b.traducao for b in p.baloes] == ["T:DOIS", "T:TRES"]
    pedido = json.loads(api.pedidos[1]["messages"][0]["content"])
    assert [f["traduzir"] for f in pedido["pagina"]] == [False, True]
    assert pedido["falas_anteriores"] == [{"original": "UM", "traducao": "T:UM"}]

    tradutor.traduzir(p, "pt-BR")
    assert len(api.pedidos) == 2
    tradutor.traduzir(p, "es")  # outro destino não aproveita a memória
    assert len(api.pedidos) == 3


@pytest.mark.parametrize(
    "ruim",
    [mensagem('{"falas": ['), mensagem("", "schema_enforcement_failed"), mensagem("{}", "max_tokens")],
)
def test_resposta_invalida_e_repetida_uma_vez(api, tradutor, ruim):
    api.respostas = [ruim]
    p = pagina(("UM", "en"))
    tradutor.traduzir(p, "pt-BR")
    assert p.baloes[0].traducao == "T:UM"

    api.respostas = [ruim, ruim]
    with pytest.raises(ErroDeTraducao):
        tradutor.traduzir(pagina(("DOIS", "en")), "pt-BR")


@pytest.mark.parametrize(
    ("resposta", "definitivo"),
    [
        (erro(401, "authentication_error"), True),
        (erro(400, "invalid_request_error"), True),
        (erro(404, "not_found_error"), True),
        (erro(429, "rate_limit_error"), False),
        (erro(529, "overloaded_error"), False),
        (mensagem("", "refusal"), False),
    ],
)
def test_falhas_viram_erro_de_traducao(api, tradutor, resposta, definitivo):
    api.respostas = [resposta]
    with pytest.raises(ErroDeTraducao) as info:
        tradutor.traduzir(pagina(("UM", "en")), "pt-BR")
    assert info.value.definitivo is definitivo
    assert len(api.pedidos) == 1


def test_fala_que_nao_voltou_fica_sem_traducao(api, tradutor):
    api.respostas = [mensagem('{"falas": [{"id": 1, "traducao": "UM"}]}')]
    p = pagina(("ONE", "en"), ("TWO", "en"))
    tradutor.traduzir(p, "pt-BR")
    assert [b.traducao for b in p.baloes] == ["UM", None]


def test_modelo_sem_reserva(api):
    cliente = anthropic.Anthropic(base_url=api.url, api_key="teste")
    TradutorClaude(cliente, modelo="claude-haiku-5-5").traduzir(pagina(("UM", "en")), "pt-BR")
    assert "fallbacks" not in api.pedidos[0]


def test_linha_de_comando(api, capsys):
    assert cli.main(["imagem", str(INGLES), "--sem-coreano", "--traduzir", "--para", "PT-br"]) == 0
    assert api.pedidos[0]["model"] == "gemma4:e4b"
    assert "-> T:WE HAVE TO GO" in capsys.readouterr().out


def test_sem_chave_ainda_mostra_a_leitura(monkeypatch, tmp_path, capsys):
    for nome in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE"):
        monkeypatch.delenv(nome, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    with pytest.raises(SystemExit) as info:
        cli.main(["imagem", str(INGLES), "--sem-coreano", "--traduzir", "--provedor", "claude"])
    assert info.value.code == 1
    saida = capsys.readouterr()
    assert "WE HAVE TO GO RIGHT NOW!" in saida.out
    assert "falta a chave da API" in saida.err


def test_idioma_de_destino_invalido():
    with pytest.raises(SystemExit):
        cli.main(["imagem", str(INGLES), "--traduzir", "--para", "klingon"])


def test_ollama_exige_uma_traducao_por_fala(api):
    p = pagina(("...", "ja"), ("どこへ行くの？", "ja"), ("助けて！", "ja"))
    TradutorOllama(url=api.url).traduzir(p, "pt-BR")
    assert [b.traducao for b in p.baloes] == ["...", "T:どこへ行くの？", "T:助けて！"]
    assert api.pedidos[0]["format"]["required"] == ["2", "3"]


def test_ollama_repete_resposta_invalida(api):
    api.respostas = [ollama('{"1": "co', "length")]
    p = pagina(("UM", "en"))
    TradutorOllama(url=api.url).traduzir(p, "pt-BR")
    assert p.baloes[0].traducao == "T:UM"


@pytest.mark.parametrize(
    ("resposta", "trecho", "definitivo"),
    [
        ((404, {"error": "model not found"}), "ollama pull gemma4:e4b", True),
        ((500, {"error": "sem memória"}), "sem mem", False),
    ],
)
def test_falhas_do_ollama(api, resposta, trecho, definitivo):
    api.respostas = [resposta]
    with pytest.raises(ErroDeTraducao, match=trecho) as info:
        TradutorOllama(url=api.url).traduzir(pagina(("UM", "en")), "pt-BR")
    assert info.value.definitivo is definitivo


def test_ollama_desligado():
    with pytest.raises(ErroDeTraducao, match="não está rodando"):
        TradutorOllama(url="http://127.0.0.1:1").traduzir(pagina(("UM", "en")), "pt-BR")


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [
        ("", "http://127.0.0.1:11434"),
        ("0.0.0.0", "http://127.0.0.1:11434"),
        ("192.168.0.5:8080", "http://192.168.0.5:8080"),
        ("https://casa.exemplo/", "https://casa.exemplo"),
    ],
)
def test_endereco_do_ollama(monkeypatch, valor, esperado):
    monkeypatch.setenv("OLLAMA_HOST", valor)
    assert endereco() == esperado
