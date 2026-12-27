"""Localiza e lê as linhas de texto da imagem.

O modelo universal (PP-OCRv6) lê chinês, japonês, inglês, português e outros
idiomas latinos, mas não tem nenhuma letra coreana. Por isso, as linhas que ele
lê mal são relidas pelo modelo coreano, e fica a melhor das duas leituras.
"""

from __future__ import annotations

import logging
from typing import Protocol

import numpy as np

from .modelos import Caixa, Linha

log = logging.getLogger(__name__)

CONFIANCA_MINIMA = 0.6
CONFIANCA_DUVIDOSA = 0.9
LADO_MAXIMO = 4096


class MotorOCR(Protocol):
    """Contrato de um motor de OCR; permite trocar a implementação."""

    def ler(self, imagem: np.ndarray) -> list[Linha]: ...


def tem_hangul(texto: str) -> bool:
    return any("가" <= letra <= "힣" or "ㄱ" <= letra <= "ㆎ" for letra in texto)


class MotorRapidOCR:
    """OCR local: a imagem não sai da máquina."""

    def __init__(self, coreano: bool = True):
        from rapidocr import RapidOCR

        self._universal = RapidOCR(
            params={
                "Global.log_level": "error",
                "Global.max_side_len": LADO_MAXIMO,
                # O classificador de orientação lê "NO!" de ponta-cabeça.
                "Global.use_cls": False,
            }
        )
        self._usar_coreano = coreano
        self._coreano = None

    def ler(self, imagem: np.ndarray) -> list[Linha]:
        deteccao = self._universal(imagem, use_det=True, use_cls=False, use_rec=False)
        if deteccao.boxes is None or len(deteccao.boxes) == 0:
            return []
        recortes = self._universal.crop_text_regions(imagem, deteccao.boxes)
        leituras = self._reconhecer(self._universal, recortes)

        duvidosas = [i for i, (_, nota) in enumerate(leituras) if nota < CONFIANCA_DUVIDOSA]
        if duvidosas and self._carregar_coreano():
            releituras = self._reconhecer(self._coreano, [recortes[i] for i in duvidosas])
            for i, releitura in zip(duvidosas, releituras):
                if tem_hangul(releitura[0]) and releitura[1] > leituras[i][1]:
                    leituras[i] = releitura

        linhas = []
        for pontos, (texto, nota) in zip(deteccao.boxes, leituras):
            texto = texto.strip()
            if texto and nota >= CONFIANCA_MINIMA:
                x1, y1 = pontos.min(axis=0)
                x2, y2 = pontos.max(axis=0)
                linhas.append(Linha(Caixa(int(x1), int(y1), int(x2), int(y2)), texto, nota))
        return linhas

    @staticmethod
    def _reconhecer(motor, recortes: list[np.ndarray]) -> list[tuple[str, float]]:
        resultado = motor.recognize_txt(recortes)
        return [(texto, float(nota)) for texto, nota in zip(resultado.txts, resultado.scores)]

    def _carregar_coreano(self) -> bool:
        if self._coreano is None and self._usar_coreano:
            from rapidocr import LangRec, ModelType, OCRVersion, RapidOCR

            try:
                motor = RapidOCR(
                    params={
                        "Global.log_level": "error",
                        "Rec.lang_type": LangRec.KOREAN,
                        "Rec.model_type": ModelType.MOBILE,
                        "Rec.ocr_version": OCRVersion.PPOCRV5,
                    }
                )
                # Força o download (só na primeira vez) e o carregamento.
                motor.recognize_txt([np.full((48, 96, 3), 255, np.uint8)])
                self._coreano = motor
            except Exception as erro:  # sem rede, o restante continua funcionando
                log.warning("modelo coreano indisponível; coreano não será lido (%s)", erro)
                self._usar_coreano = False
        return self._coreano is not None
