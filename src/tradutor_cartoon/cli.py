"""Linha de comando."""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time

from .captura import (
    ErroDeCaptura,
    Regiao,
    abrir_tela,
    ler_arquivo,
    mudou,
    salvar_arquivo,
)
from .idioma import NOMES
from .leitor import Leitor, desenhar
from .modelos import Pagina
from .ocr import MotorRapidOCR


def _regiao(valor: str) -> Regiao:
    try:
        x, y, largura, altura = (int(parte) for parte in valor.split(","))
    except ValueError:
        raise argparse.ArgumentTypeError("use X,Y,LARGURA,ALTURA, por exemplo 100,80,900,1200")
    if x < 0 or y < 0 or largura <= 0 or altura <= 0:
        raise argparse.ArgumentTypeError("X e Y não podem ser negativos; o tamanho deve ser positivo")
    return x, y, largura, altura


def _intervalo(valor: str) -> float:
    try:
        segundos = float(valor)
    except ValueError:
        raise argparse.ArgumentTypeError("use um número de segundos")
    if not 0 < segundos < 3600:
        raise argparse.ArgumentTypeError("use um valor entre 0 e 3600 segundos")
    return segundos


def criar_parser() -> argparse.ArgumentParser:
    comuns = argparse.ArgumentParser(add_help=False)
    comuns.add_argument("--json", action="store_true", help="imprime o resultado em JSON")
    comuns.add_argument("--marcar", metavar="ARQUIVO", help="salva a imagem com os balões marcados")
    comuns.add_argument(
        "--sem-coreano", action="store_true", help="não baixa nem usa o modelo coreano"
    )

    parser = argparse.ArgumentParser(prog="tradutor-cartoon", description=__doc__)
    comandos = parser.add_subparsers(dest="comando", required=True)

    imagem = comandos.add_parser("imagem", parents=[comuns], help="lê um arquivo de imagem")
    imagem.add_argument("arquivo")

    tela = comandos.add_parser("tela", parents=[comuns], help="lê o que está na tela")
    tela.add_argument("--monitor", type=int, default=1, help="1 é o principal; 0 é a união de todos")
    tela.add_argument("--regiao", type=_regiao, metavar="X,Y,LARGURA,ALTURA")
    tela.add_argument(
        "--continuo", action="store_true", help="relê sempre que a tela mudar (Ctrl+C encerra)"
    )
    tela.add_argument("--intervalo", type=_intervalo, default=1.0, help="segundos entre capturas")
    return parser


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
    sys.stdout.flush()


def main(argv: list[str] | None = None) -> int:
    args = criar_parser().parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="aviso: %(message)s")
    # No Windows, a saída redirecionada nem sempre aceita japonês ou coreano.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    leitor = None

    def processar(imagem) -> None:
        nonlocal leitor
        leitor = leitor or Leitor(MotorRapidOCR(coreano=not args.sem_coreano))
        pagina = leitor.ler(imagem)
        _mostrar(pagina, args.json)
        if args.marcar:
            salvar_arquivo(args.marcar, desenhar(imagem, pagina.baloes))

    try:
        if args.comando == "imagem":
            processar(ler_arquivo(args.arquivo))
            return 0
        with abrir_tela(args.monitor, args.regiao) as tela:
            lida = None
            while True:
                atual = tela.capturar()
                if mudou(lida, atual):
                    processar(atual)
                    lida = atual
                if not args.continuo:
                    return 0
                time.sleep(args.intervalo)
    except ErroDeCaptura as erro:
        print(f"erro: {erro}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 0
