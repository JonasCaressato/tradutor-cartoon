"""Junta as etapas: imagem -> balões -> linhas -> idioma."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, replace

import cv2
import numpy as np

from .baloes import ordenar_baloes, ordenar_linhas
from .detector import Detector
from .idioma import identificar, identificar_pagina
from .modelos import Balao, Caixa, Fala, Linha, Pagina
from .ocr import MotorOCR, MotorRapidOCR


FOLGA = 10  # pixels em volta do texto, para o OCR não cortar letras
AMPLIAR_ATE = 700  # pixels


@dataclass(frozen=True)
class Recorte:
    """Pedaço da página com uma fala."""

    imagem: np.ndarray
    fala: Fala  # em coordenadas do recorte
    posicao: Caixa  # lugar da fala na página, para a ordem de leitura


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
    def __init__(self, ocr: MotorOCR | None = None, detector: Detector | None = None):
        self._ocr = ocr or MotorRapidOCR()
        self._detector = detector or Detector()
        # Uma fala curta não basta para saber o idioma; as anteriores ajudam.
        self._recentes: deque[str] = deque(maxlen=12)

    def ler(self, imagem: np.ndarray, na_tela: bool = False) -> Pagina:
        """Lê uma página inteira. Com `na_tela`, ignora o que não é quadrinho."""
        if na_tela:
            falas, _ = self._detector.detectar_na_tela(imagem)
        else:
            falas = self._detector.detectar(imagem)
        baloes = [b for b in (self.ler_fala(imagem, fala) for fala in falas) if b]
        idioma = identificar_pagina([balao.texto for balao in baloes])
        for balao in baloes:
            balao.idioma = identificar(balao.texto, idioma)
        altura, largura = imagem.shape[:2]
        return Pagina(largura, altura, idioma, ordenar_baloes(baloes, idioma == "ja"))

    def ler_recortes(self, recortes: list[Recorte]) -> tuple[Pagina, list[Balao | None]]:
        """Lê falas soltas de uma mesma página.

        Devolve a página, em ordem de leitura, e o balão de cada recorte, na ordem
        recebida (None quando não há texto legível).
        """
        lidos = [self.ler_fala(recorte.imagem, recorte.fala) for recorte in recortes]
        baloes = [balao for balao in lidos if balao]
        self._recentes.extend(balao.texto for balao in baloes)
        idioma = identificar_pagina(list(self._recentes))
        for balao in baloes:
            balao.idioma = identificar(balao.texto, idioma)
        lugar = {id(b): r.posicao for b, r in zip(lidos, recortes) if b}
        baloes = ordenar_baloes(baloes, idioma == "ja", lambda b: lugar[id(b)])
        return Pagina(0, 0, idioma, baloes), lidos

    def ler_fala(self, imagem: np.ndarray, fala: Fala) -> Balao | None:
        tudo = Caixa(0, 0, imagem.shape[1], imagem.shape[0])
        recorte = fala.texto.ampliar(FOLGA, tudo)
        pedaco = imagem[recorte.y1 : recorte.y2, recorte.x1 : recorte.x2]
        # Letra desenhada à mão e pequena é lida bem melhor ampliada.
        escala = 2 if max(recorte.largura, recorte.altura) < AMPLIAR_ATE else 1
        if escala > 1:
            pedaco = cv2.resize(pedaco, None, fx=escala, fy=escala, interpolation=cv2.INTER_CUBIC)
        linhas = []
        for linha in self._ocr.ler(pedaco):
            c = linha.caixa
            caixa = Caixa(c.x1 // escala, c.y1 // escala, c.x2 // escala, c.y2 // escala)
            linhas.append(replace(linha, caixa=caixa.mover(recorte.x1, recorte.y1)))
        if not linhas:
            return None
        balao = Balao(linhas, fala.caixa, tem_contorno=fala.balao is not None)
        balao.linhas = ordenar_linhas(linhas, balao.vertical)
        balao.caixa = balao.caixa.unir(balao.caixa_texto)
        balao.texto = juntar_texto(balao.linhas)
        return balao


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
