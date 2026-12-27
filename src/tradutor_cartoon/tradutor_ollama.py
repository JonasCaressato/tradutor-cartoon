"""Tradução com um modelo aberto rodando na própria máquina, pelo Ollama.

Gratuita, sem conta e sem chave: o texto não sai do computador.
"""

from __future__ import annotations

import http.client
import json
import os
import urllib.error
import urllib.request

from .tradutor import ErroDeTraducao, RespostaInvalida, TradutorLLM

MODELO_PADRAO = "gemma4:e4b"
TEMPO_LIMITE = 600.0  # a primeira chamada carrega o modelo; sem placa de vídeo é lento
CONTEXTO = 8192
MANTER_CARREGADO = "30m"  # para não recarregar a cada pausa na leitura


def endereco() -> str:
    """Endereço do Ollama, respeitando a mesma variável que ele usa."""
    valor = os.environ.get("OLLAMA_HOST", "").strip().rstrip("/") or "127.0.0.1"
    esquema, separador, resto = valor.rpartition("://")
    if not separador:
        esquema = "http"
    if ":" not in resto:
        resto += ":11434" if esquema == "http" else ""
    # 0.0.0.0 serve para o servidor escutar, não para se conectar a ele.
    return f"{esquema}://{resto.replace('0.0.0.0', '127.0.0.1')}"


class TradutorOllama(TradutorLLM):
    def __init__(self, modelo: str = MODELO_PADRAO, url: str | None = None):
        super().__init__()
        self._modelo = modelo
        self._url = (url or endereco()) + "/api/chat"
        # Ignora o proxy do sistema, que não alcança a própria máquina.
        self._http = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def preparar(self) -> None:
        # Sem mensagens, o Ollama só carrega o modelo.
        corpo = {
            "model": self._modelo,
            "keep_alive": MANTER_CARREGADO,
            "options": {"num_ctx": CONTEXTO},
        }
        try:
            self._enviar(corpo)
        except ErroDeTraducao:
            pass  # o mesmo erro aparece, com explicação, na primeira tradução

    def _chamar(self, instrucoes: str, pedido: str, ids: list[int]) -> dict[int, str]:
        # Um campo obrigatório por fala: modelos pequenos esquecem itens de listas.
        chaves = [str(numero) for numero in ids]
        corpo = {
            "model": self._modelo,
            "messages": [
                {"role": "system", "content": instrucoes},
                {"role": "user", "content": pedido},
            ],
            "format": {
                "type": "object",
                "properties": {chave: {"type": "string"} for chave in chaves},
                "required": chaves,
            },
            "stream": False,
            "think": False,
            "keep_alive": MANTER_CARREGADO,
            "options": {"temperature": 0.2, "num_ctx": CONTEXTO, "num_predict": 3000},
        }
        resposta = self._enviar(corpo)
        if resposta.get("done_reason") == "length":
            raise RespostaInvalida("resposta cortada")
        try:
            falas = json.loads(resposta["message"]["content"])
            return {numero: str(falas[str(numero)]) for numero in ids if str(numero) in falas}
        except (KeyError, TypeError, ValueError) as erro:
            raise RespostaInvalida("JSON inesperado") from erro

    def _enviar(self, corpo: dict) -> dict:
        pedido = urllib.request.Request(
            self._url,
            data=json.dumps(corpo).encode(),
            headers={"content-type": "application/json"},
        )
        try:
            with self._http.open(pedido, timeout=TEMPO_LIMITE) as resposta:
                return json.load(resposta)
        except urllib.error.HTTPError as erro:
            if erro.code == 404:
                raise ErroDeTraducao(
                    f"o modelo não está instalado; rode: ollama pull {self._modelo}",
                    definitivo=True,
                ) from erro
            detalhe = erro.read(500).decode(errors="replace")
            raise ErroDeTraducao(
                f"falha no Ollama ({erro.code}): {detalhe}", definitivo=erro.code == 400
            ) from erro
        except TimeoutError as erro:
            raise ErroDeTraducao("o Ollama demorou demais; tente um modelo menor") from erro
        except urllib.error.URLError as erro:
            if isinstance(erro.reason, TimeoutError):
                raise ErroDeTraducao("o Ollama demorou demais para responder") from erro
            raise ErroDeTraducao(
                f"o Ollama não está rodando em {self._url.removesuffix('/api/chat')}; "
                "abra o programa ou veja o README",
                definitivo=True,
            ) from erro
        except (http.client.HTTPException, OSError, ValueError) as erro:
            raise ErroDeTraducao(f"a conexão com o Ollama falhou: {erro}") from erro
