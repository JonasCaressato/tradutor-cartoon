"""Decide onde, em que cor e em que tamanho cada tradução é escrita.

Todas as medidas são em pixels da imagem capturada.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace

import numpy as np

from ..modelos import Balao, Caixa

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

    def mover(self, x: int, y: int) -> Remendo:
        return replace(self, apagar=self.apagar.mover(x, y), escrever=self.escrever.mover(x, y))


def _cor_de_fundo(imagem: np.ndarray, caixa: Caixa) -> Cor:
    """Cor mais comum atrás do texto; as letras ocupam menos espaço que o fundo."""
    pixels = imagem[caixa.y1 : caixa.y2, caixa.x1 : caixa.x2].reshape(-1, 3)
    faixas = (pixels // 32).astype(np.int32) @ (64, 8, 1)
    comuns = pixels[faixas == np.bincount(faixas).argmax()]
    azul, verde, vermelho = (int(v) for v in np.median(comuns, axis=0))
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


def criar_remendo(imagem: np.ndarray, balao: Balao, medir: Medidor) -> Remendo | None:
    """Remendo do balão, ou None se não há o que trocar."""
    if not balao.traducao or balao.traducao == balao.texto:
        return None
    altura, largura = imagem.shape[:2]
    tudo = Caixa(0, 0, largura, altura)
    linha = float(np.median([linha.tamanho_letra for linha in balao.linhas]))
    # A caixa do OCR tem folga em volta das letras. Encolher um pouco evita apagar o
    # traço do balão quando o texto encosta nele.
    letra = round(0.75 * linha)
    apagar = balao.caixa_texto.ampliar(-round(linha / 20), tudo)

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

    fundo = _cor_de_fundo(imagem, apagar)
    claro = 0.299 * fundo[0] + 0.587 * fundo[1] + 0.114 * fundo[2] > 127
    return Remendo(
        texto=balao.traducao,
        tamanho_letra=tamanho,
        fundo=fundo,
        cor=(0, 0, 0) if claro else (255, 255, 255),
        apagar=apagar,
        escrever=escrever,
    )
