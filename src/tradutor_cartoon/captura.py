"""Obtém a imagem a analisar: da tela ou de um arquivo. Sempre em BGR."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import cv2
import numpy as np

Regiao = tuple[int, int, int, int]  # x, y, largura, altura


class ErroDeCaptura(Exception):
    pass


def ler_arquivo(caminho: str | Path) -> np.ndarray:
    # cv2.imread falha com acentos no caminho no Windows; por isso lemos os bytes.
    try:
        dados = np.fromfile(caminho, dtype=np.uint8)
    except OSError as erro:
        raise ErroDeCaptura(f"não consegui abrir {caminho}: {erro.strerror}") from erro
    imagem = cv2.imdecode(dados, cv2.IMREAD_COLOR) if dados.size else None
    if imagem is None:
        raise ErroDeCaptura(f"{caminho} não é uma imagem reconhecida")
    return imagem


def salvar_arquivo(caminho: str | Path, imagem: np.ndarray) -> None:
    caminho = Path(caminho)
    try:
        ok, dados = cv2.imencode(caminho.suffix or ".png", imagem)
        if not ok:
            raise ErroDeCaptura(f"não consegui gerar {caminho}")
        caminho.parent.mkdir(parents=True, exist_ok=True)
        caminho.write_bytes(dados.tobytes())
    except (OSError, cv2.error) as erro:
        raise ErroDeCaptura(f"não consegui salvar {caminho}: {erro}") from erro


class Tela:
    """Fotografa um monitor, inteiro ou só uma região dele."""

    def __init__(self, sessao, monitor: int = 1, regiao: Regiao | None = None):
        self._sessao = sessao
        monitores = sessao.monitors  # o índice 0 é a união de todos
        if not 0 <= monitor < len(monitores):
            raise ErroDeCaptura(
                f"monitor {monitor} não existe (disponíveis: 0 a {len(monitores) - 1})"
            )
        self._area = dict(monitores[monitor])
        if regiao:
            x, y, largura, altura = regiao
            self._area = {
                "left": self._area["left"] + x,
                "top": self._area["top"] + y,
                "width": largura,
                "height": altura,
            }

    def capturar(self) -> np.ndarray:
        import mss

        try:
            bgra = np.asarray(self._sessao.grab(self._area))
        except mss.exception.ScreenShotError as erro:
            raise ErroDeCaptura(f"não consegui capturar a tela: {erro}") from erro
        return bgra[:, :, :3].copy()


@contextmanager
def abrir_tela(monitor: int = 1, regiao: Regiao | None = None) -> Iterator[Tela]:
    import mss

    try:
        sessao = mss.MSS()
    except mss.exception.ScreenShotError as erro:
        raise ErroDeCaptura(f"não consegui acessar a tela: {erro}") from erro
    with sessao:
        yield Tela(sessao, monitor, regiao)


@contextmanager
def abrir_area(area: Regiao) -> Iterator[Tela]:
    """Como `abrir_tela`, com a área em coordenadas globais da tela."""
    with abrir_tela(0) as tela:
        x, y, largura, altura = area
        tela._area = {"left": x, "top": y, "width": largura, "height": altura}
        yield tela


def mudou(anterior: np.ndarray | None, atual: np.ndarray) -> bool:
    """Diz se a tela mudou o bastante para valer uma nova leitura."""
    if anterior is None or anterior.shape != atual.shape:
        return True
    diferenca = cv2.absdiff(anterior, atual).max(axis=2)
    return float((diferenca > 25).mean()) > 0.005
