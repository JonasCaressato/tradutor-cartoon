"""Linha de comando."""

from __future__ import annotations

import argparse
import json
import logging
import sys
import threading
import time
from functools import cache

from .captura import (
    ErroDeCaptura,
    Regiao,
    abrir_tela,
    ler_arquivo,
    mudou,
    salvar_arquivo,
)
from .detector import Detector, ErroDeDeteccao
from .idioma import NOMES
from .leitor import Leitor, desenhar
from .modelos import Caixa, Pagina
from .ocr import MotorRapidOCR
from .tradutor import ErroDeTraducao, Tradutor
from .tradutor_claude import MODELO_PADRAO as MODELO_CLAUDE
from .tradutor_claude import TradutorClaude
from .tradutor_ollama import MODELO_PADRAO as MODELO_OLLAMA
from .tradutor_ollama import TradutorOllama


def _regiao(valor: str) -> Regiao:
    try:
        x, y, largura, altura = (int(parte) for parte in valor.split(","))
    except ValueError:
        raise argparse.ArgumentTypeError("use X,Y,LARGURA,ALTURA, por exemplo 100,80,900,1200")
    if x < 0 or y < 0 or largura <= 0 or altura <= 0:
        raise argparse.ArgumentTypeError("X e Y não podem ser negativos; o tamanho deve ser positivo")
    return x, y, largura, altura


def _idioma_destino(valor: str) -> str:
    base, _, variante = valor.partition("-")
    codigo = f"{base.lower()}-{variante}" if variante else base.lower()
    conhecidos = {nome.lower(): nome for nome in [*NOMES, "pt-BR"] if nome not in ("und", "zh")}
    if codigo.lower() not in conhecidos:
        raise argparse.ArgumentTypeError("use um destes: " + ", ".join(sorted(conhecidos.values())))
    return conhecidos[codigo.lower()]


def _intervalo(valor: str) -> float:
    try:
        segundos = float(valor)
    except ValueError:
        raise argparse.ArgumentTypeError("use um número de segundos")
    if not 0 < segundos < 3600:
        raise argparse.ArgumentTypeError("use um valor entre 0 e 3600 segundos")
    return segundos


def criar_parser() -> argparse.ArgumentParser:
    leitura = argparse.ArgumentParser(add_help=False)
    leitura.add_argument(
        "--sem-coreano", action="store_true", help="não baixa nem usa o modelo coreano"
    )
    traducao = leitura.add_argument_group("tradução")
    comuns = argparse.ArgumentParser(add_help=False)
    comuns.add_argument("--json", action="store_true", help="imprime o resultado em JSON")
    comuns.add_argument("--marcar", metavar="ARQUIVO", help="salva a imagem com os balões marcados")
    comuns.add_argument("--traduzir", action="store_true", help="traduz as falas com uma LLM")
    traducao.add_argument(
        "--para", type=_idioma_destino, default="pt-BR", metavar="IDIOMA", help="padrão: pt-BR"
    )
    traducao.add_argument(
        "--provedor",
        choices=("ollama", "claude"),
        default="ollama",
        help="ollama é gratuito e roda na sua máquina (padrão); claude é pago por uso",
    )
    traducao.add_argument(
        "--modelo", help=f"padrão: {MODELO_OLLAMA} no ollama e {MODELO_CLAUDE} no claude"
    )

    parser = argparse.ArgumentParser(prog="tradutor-cartoon", description=__doc__)
    comandos = parser.add_subparsers(dest="comando", required=True)

    imagem = comandos.add_parser("imagem", parents=[leitura, comuns], help="lê um arquivo de imagem")
    imagem.add_argument("arquivo")

    tela = comandos.add_parser("tela", parents=[leitura, comuns], help="lê o que está na tela")
    tela.add_argument("--monitor", type=int, default=1, help="1 é o principal; 0 é a união de todos")
    tela.add_argument("--regiao", type=_regiao, metavar="X,Y,LARGURA,ALTURA")
    tela.add_argument(
        "--continuo", action="store_true", help="relê sempre que a tela mudar (Ctrl+C encerra)"
    )
    tela.add_argument("--intervalo", type=_intervalo, default=1.0, help="segundos entre capturas")

    sobrepor = comandos.add_parser(
        "sobrepor", parents=[leitura], help="mostra a tradução por cima dos balões"
    )
    sobrepor.add_argument("--monitor", type=int, default=1, help="1 é o principal")
    area = sobrepor.add_mutually_exclusive_group()
    area.add_argument("--regiao", type=_regiao, metavar="X,Y,LARGURA,ALTURA")
    area.add_argument(
        "--selecionar", action="store_true", help="marca a área com o mouse, em vez da tela toda"
    )
    sobrepor.add_argument(
        "--intervalo", type=_intervalo, default=0.2, help="segundos entre capturas"
    )
    return parser


def _criar_tradutor(provedor: str, modelo: str | None) -> Tradutor:
    if provedor == "claude":
        return TradutorClaude(modelo=modelo or MODELO_CLAUDE)
    return TradutorOllama(modelo=modelo or MODELO_OLLAMA)


def _sobrepor(args: argparse.Namespace) -> int:
    from .sobreposicao.janela import executar, medir
    from .sobreposicao.remendos import criar_remendo

    tradutor = None

    def preparar() -> None:
        try:
            _criar_tradutor(args.provedor, args.modelo).preparar()
        except ErroDeTraducao:
            pass  # reaparece no painel, na primeira tradução

    # O modelo já vai sendo carregado enquanto os balões são procurados.
    threading.Thread(target=preparar, daemon=True).start()

    @cache
    def detector() -> Detector:
        return Detector()

    @cache
    def leitor() -> Leitor:
        return Leitor(MotorRapidOCR(coreano=not args.sem_coreano), detector())

    def detectar(imagem, rolavel, area_escolhida):
        if area_escolhida:  # a pessoa já separou os quadrinhos do resto
            tudo = Caixa(0, 0, imagem.shape[1], imagem.shape[0])
            return detector().detectar(imagem), [tudo]
        return detector().detectar_na_tela(imagem, rolavel)

    def processar(recortes, publicar):
        nonlocal tradutor
        tradutor = tradutor or _criar_tradutor(args.provedor, args.modelo)
        pagina, baloes = leitor().ler_recortes(recortes)

        def mostrar():
            remendos = [
                criar_remendo(recorte.imagem, balao, medir) if balao else None
                for recorte, balao in zip(recortes, baloes)
            ]
            publicar(remendos, [balao is None or balao.traducao is not None for balao in baloes])

        # Falas já conhecidas aparecem logo; as novas esperam a LLM.
        tradutor.adiantar(pagina, args.para)
        mostrar()
        tradutor.traduzir(pagina, args.para)
        mostrar()

    return executar(
        detectar, processar, args.intervalo, args.monitor, args.regiao, args.selecionar
    )


def _mostrar(pagina: Pagina, em_json: bool) -> None:
    if em_json:
        print(json.dumps(pagina.para_dict(), ensure_ascii=False), flush=True)
        return
    if not pagina.baloes:
        print("Nenhum texto encontrado.", flush=True)
        return
    print(f"Idioma da página: {NOMES[pagina.idioma]} ({pagina.idioma})")
    for numero, balao in enumerate(pagina.baloes, 1):
        print(f"{numero:>3}. [{balao.idioma}] {balao.texto}")
        if balao.traducao is not None and balao.traducao != balao.texto:
            print(f"     -> {balao.traducao}")
    sys.stdout.flush()


def main(argv: list[str] | None = None) -> int:
    args = criar_parser().parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="aviso: %(message)s")
    # No Windows, a saída redirecionada nem sempre aceita japonês ou coreano.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    if args.comando == "sobrepor":
        try:
            return _sobrepor(args)
        except ErroDeCaptura as erro:
            print(f"erro: {erro}", file=sys.stderr)
            return 1

    try:
        leitor = Leitor(MotorRapidOCR(coreano=not args.sem_coreano))
    except ErroDeDeteccao as erro:
        print(f"erro: {erro}", file=sys.stderr)
        return 1
    tradutor = None

    def processar(imagem) -> bool:
        """Lê, traduz e mostra; devolve False se só a tradução falhou."""
        nonlocal tradutor
        pagina = leitor.ler(imagem, na_tela=args.comando == "tela" and not args.regiao)
        falha = None
        if args.traduzir:
            try:
                tradutor = tradutor or _criar_tradutor(args.provedor, args.modelo)
                tradutor.traduzir(pagina, args.para)
            except ErroDeTraducao as erro:
                falha = erro
        _mostrar(pagina, args.json)
        if args.marcar:
            salvar_arquivo(args.marcar, desenhar(imagem, pagina.baloes))
        if falha:
            print(f"erro na tradução: {falha}", file=sys.stderr, flush=True)
            if falha.definitivo:
                raise SystemExit(1)
        return falha is None

    try:
        if args.comando == "imagem":
            return 0 if processar(ler_arquivo(args.arquivo)) else 1
        with abrir_tela(args.monitor, args.regiao) as tela:
            if not args.continuo:
                return 0 if processar(tela.capturar()) else 1
            lida = anterior = None
            while True:
                atual = tela.capturar()
                # Espera a tela parar: não vale ler (nem pagar) no meio da rolagem.
                if mudou(lida, atual) and not mudou(anterior, atual):
                    processar(atual)
                    lida = atual
                anterior = atual
                time.sleep(args.intervalo)
    except ErroDeCaptura as erro:
        print(f"erro: {erro}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 0
