"""Junta as etapas: imagem -> linhas -> balões -> idioma."""

from __future__ import annotations

import cv2
import numpy as np

from .baloes import agrupar, ordenar_baloes
from .idioma import identificar, identificar_pagina
from .modelos import Balao, Linha, Pagina
from .ocr import MotorOCR, MotorRapidOCR


def juntar_texto(linhas: list[Linha]) -> str:
    """Une as linhas de uma fala, respeitando idiomas que não usam espaço."""
    texto = ""
    for linha in linhas:
        if not texto:
            texto = linha.texto
        elif texto.endswith("-") and len(texto) > 1 and texto[-2].isalpha():
            texto = texto[:-1] + linha.texto  # palavra quebrada no fim da linha
        elif _sem_espaco(texto[-1]) or _sem_espaco(linha.texto[0]):
            texto += linha.texto
        else:
            texto += " " + linha.texto
    return texto


def _sem_espaco(letra: str) -> bool:
    # Pontuação CJK, kana, ideogramas e formas de largura cheia.
    return "\u3000" <= letra <= "\u30ff" or "\u3400" <= letra <= "\u9fff" or "\uff00" <= letra <= "\uffef"


class Leitor:
    def __init__(self, ocr: MotorOCR | None = None):
        self._ocr = ocr or MotorRapidOCR()

    def ler(self, imagem: np.ndarray) -> Pagina:
        altura, largura = imagem.shape[:2]
        baloes = agrupar(imagem, self._ocr.ler(imagem))
        for balao in baloes:
            balao.texto = juntar_texto(balao.linhas)

        idioma = identificar_pagina([balao.texto for balao in baloes])
        for balao in baloes:
            balao.idioma = identificar(balao.texto, idioma)
        return Pagina(largura, altura, idioma, ordenar_baloes(baloes, idioma == "ja"))


def desenhar(imagem: np.ndarray, baloes: list[Balao]) -> np.ndarray:
    """Marca balões (verde) e textos (vermelho) para conferência visual."""
    copia = imagem.copy()
    for numero, balao in enumerate(baloes, 1):
        c, t = balao.caixa, balao.caixa_texto
        if balao.tem_contorno:
            cv2.rectangle(copia, (c.x1, c.y1), (c.x2, c.y2), (0, 170, 0), 3)
        cv2.rectangle(copia, (t.x1, t.y1), (t.x2, t.y2), (0, 0, 230), 2)
        rotulo = f"{numero} {balao.idioma}"
        (largura, _), _ = cv2.getTextSize(rotulo, cv2.FONT_HERSHEY_SIMPLEX, 0.8, 2)
        base = max(28, c.y1)
        cv2.rectangle(copia, (c.x1, base - 28), (c.x1 + largura + 10, base), (0, 100, 0), -1)
        cv2.putText(
            copia, rotulo, (c.x1 + 5, base - 7), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2
        )
    return copia
