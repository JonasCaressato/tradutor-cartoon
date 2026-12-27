"""Decide onde, em que cor e em que tamanho cada tradução é escrita.

Todas as medidas são em pixels da imagem capturada.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from ..modelos import Balao, Caixa, Pagina

Cor = tuple[int, int, int]  # vermelho, verde, azul
# Recebe texto, tamanho da letra e largura; devolve a largura e a altura ocupadas.
Medidor = Callable[[str, int, int], tuple[int, int]]

LETRA_MINIMA = 12
LETRA_MAXIMA = 48
# Lado do maior retângulo que cabe em uma elipse, em relação ao lado dela.
MIOLO = 0.7


@dataclass(frozen=True)
class Remendo:
    """Tradução pronta para desenhar."""

    texto: str
    tamanho_letra: int
    fundo: Cor
    cor: Cor
    apagar: Caixa
    """Área do texto original, a ser coberta."""
    escrever: Caixa
    """Área da tradução, também coberta com a cor de fundo."""
    vizinhanca: Caixa
    """Se algo mudar aqui, o remendo não está mais no lugar certo."""


def ampliar(caixa: Caixa, folga: int, largura: int, altura: int) -> Caixa:
    """Aumenta a caixa para todos os lados, sem sair da imagem."""
    return Caixa(
        max(0, caixa.x1 - folga),
        max(0, caixa.y1 - folga),
        min(largura, caixa.x2 + folga),
        min(altura, caixa.y2 + folga),
    )


def _cor_em_volta(imagem: np.ndarray, caixa: Caixa) -> Cor:
    borda = np.concatenate(
        [
            imagem[caixa.y1, caixa.x1 : caixa.x2],
            imagem[caixa.y2 - 1, caixa.x1 : caixa.x2],
            imagem[caixa.y1 : caixa.y2, caixa.x1],
            imagem[caixa.y1 : caixa.y2, caixa.x2 - 1],
        ]
    )
    azul, verde, vermelho = (int(v) for v in np.median(borda, axis=0))
    return vermelho, verde, azul


def _centralizada(centro: tuple[float, float], largura: int, altura: int, imagem) -> Caixa:
    """Caixa do tamanho pedido, empurrada para dentro da imagem se preciso."""
    altura_total, largura_total = imagem.shape[:2]
    largura, altura = min(largura, largura_total), min(altura, altura_total)
    x = min(max(0, round(centro[0] - largura / 2)), largura_total - largura)
    y = min(max(0, round(centro[1] - altura / 2)), altura_total - altura)
    return Caixa(x, y, x + largura, y + altura)


def _encaixar(texto: str, largura: int, altura: int, letra: int, medir: Medidor):
    """Maior letra com que o texto cabe; na menor, deixa a área crescer."""
    for tamanho in range(letra, LETRA_MINIMA - 1, -1):
        ocupada = medir(texto, tamanho, largura)
        if ocupada[0] <= largura and ocupada[1] <= altura:
            return tamanho, ocupada
    for folga in (1.25, 1.5, 2.0, 2.5):
        ocupada = medir(texto, LETRA_MINIMA, round(largura * folga))
        if ocupada[0] <= largura * folga and ocupada[1] <= altura * folga:
            break
    return LETRA_MINIMA, ocupada


def _criar(imagem: np.ndarray, balao: Balao, medir: Medidor) -> Remendo:
    altura, largura = imagem.shape[:2]
    linha = float(np.median([linha.tamanho_letra for linha in balao.linhas]))
    # A caixa do OCR tem folga em volta das letras. Encolher um pouco evita apagar o
    # traço do balão quando o texto encosta nele.
    letra = round(0.75 * linha)
    apagar = ampliar(balao.caixa_texto, -round(linha / 20), largura, altura)

    if balao.tem_contorno:
        util_x = round(balao.caixa.largura * MIOLO)
        util_y = round(balao.caixa.altura * MIOLO)
        centro = balao.caixa.centro
    else:
        util_x, util_y = apagar.largura, apagar.altura
        centro = apagar.centro
    letra = min(max(letra, LETRA_MINIMA), LETRA_MAXIMA)
    tamanho, (ocupa_x, ocupa_y) = _encaixar(balao.traducao, util_x, util_y, letra, medir)
    escrever = _centralizada(centro, ocupa_x + 6, ocupa_y + 6, imagem)

    fundo = _cor_em_volta(imagem, apagar)
    claro = 0.299 * fundo[0] + 0.587 * fundo[1] + 0.114 * fundo[2] > 127
    return Remendo(
        texto=balao.traducao,
        tamanho_letra=tamanho,
        fundo=fundo,
        cor=(0, 0, 0) if claro else (255, 255, 255),
        apagar=apagar,
        escrever=escrever,
        vizinhanca=ampliar(balao.caixa.unir(apagar).unir(escrever), 24, largura, altura),
    )


def descartar_cortados(pagina: Pagina) -> None:
    """Tira falas cortadas pela borda da área: pela metade, a tradução sai errada."""
    pagina.baloes = [
        balao
        for balao in pagina.baloes
        if balao.caixa_texto.x1 > 2
        and balao.caixa_texto.y1 > 2
        and balao.caixa_texto.x2 < pagina.largura - 2
        and balao.caixa_texto.y2 < pagina.altura - 2
    ]


def criar_remendos(imagem: np.ndarray, pagina: Pagina, medir: Medidor) -> list[Remendo]:
    return [
        _criar(imagem, balao, medir)
        for balao in pagina.baloes
        if balao.traducao and balao.traducao != balao.texto
    ]
