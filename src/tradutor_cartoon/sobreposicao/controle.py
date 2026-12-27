"""Decide quando ler a tela e quando mostrar ou esconder as traduções.

Não depende de interface gráfica. A cada `avancar`:

- se a vizinhança de uma tradução mudou (rolagem, troca de página), todas somem;
- se a tela mudou e parou, ela é lida de novo, em segundo plano;
- traduções prontas só aparecem se a tela ainda for a mesma que foi lida.

As traduções na tela também saem na captura. Para não lê-las de volta, a área delas
é trocada pela imagem original, guardada da última leitura.
"""

from __future__ import annotations

import logging
import queue
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from ..captura import mudou
from ..tradutor import ErroDeTraducao
from .remendos import Remendo, ampliar

log = logging.getLogger(__name__)

# Com um anúncio animado, a tela nunca para; depois deste tempo, lê assim mesmo.
ESPERA_MAXIMA = 4.0
FOLGA = 3  # pixels em volta do remendo, por causa de arredondamentos de escala

Publicar = Callable[[list[Remendo]], None]
# Lê e traduz uma imagem. Pode publicar um resultado parcial antes do final.
Processar = Callable[[np.ndarray, Publicar], list[Remendo]]


@dataclass
class _Resultado:
    imagem: np.ndarray
    remendos: list[Remendo]
    final: bool
    erro: str | None = None
    definitivo: bool = False


def _mascara(forma: tuple[int, ...], remendos: list[Remendo]) -> np.ndarray:
    altura, largura = forma[:2]
    mascara = np.zeros((altura, largura), bool)
    for remendo in remendos:
        for caixa in (remendo.apagar, remendo.escrever):
            c = ampliar(caixa, FOLGA, largura, altura)
            mascara[c.y1 : c.y2, c.x1 : c.x2] = True
    return mascara


def _saiu_do_lugar(
    antes: np.ndarray, agora: np.ndarray, remendos: list[Remendo], ignorar: np.ndarray | None
) -> bool:
    if antes.shape != agora.shape:
        return True
    for remendo in remendos:
        c = remendo.vizinhanca
        recorte = np.s_[c.y1 : c.y2, c.x1 : c.x2]
        diferenca = np.abs(antes[recorte].astype(np.int16) - agora[recorte]).max(axis=2) > 25
        if ignorar is not None:
            diferenca = diferenca[~ignorar[recorte]]
        if diferenca.size and diferenca.mean() > 0.02:
            return True
    return False


class Controle:
    def __init__(
        self,
        capturar: Callable[[], np.ndarray],
        processar: Processar,
        agora: Callable[[], float] = time.monotonic,
    ):
        self._capturar = capturar
        self._processar = processar
        self._agora = agora
        self._prontos: queue.SimpleQueue[_Resultado] = queue.SimpleQueue()
        self.visiveis: list[Remendo] = []
        self.trabalhando = False
        self._comecou_em = 0.0
        self.pausado = False
        self.erro: str | None = None
        self._esquecer()

    def _esquecer(self) -> None:
        self.visiveis = []
        self._mascara: np.ndarray | None = None
        self._lida: np.ndarray | None = None  # última imagem enviada para leitura
        self._resultado: list[Remendo] = []  # o que se sabe sobre ela
        self._anterior: np.ndarray | None = None
        self._mudou_em: float | None = None

    @property
    def segundos(self) -> int:
        """Há quanto tempo a leitura em andamento começou."""
        return int(self._agora() - self._comecou_em)

    def pausar(self) -> None:
        self.pausado = True
        self._esquecer()

    def continuar(self) -> None:
        self.pausado = False
        self.erro = None

    def avancar(self) -> list[Remendo]:
        """Faz uma rodada e devolve as traduções que devem estar na tela."""
        if self.pausado:
            self._receber(None)
            return []
        atual = self._capturar()
        if self.visiveis:
            if _saiu_do_lugar(self._lida_visivel, atual, self.visiveis, self._mascara):
                # A captura ainda contém os remendos antigos: só serve a próxima.
                self.visiveis = []
                self._anterior = None
                return []
            atual[self._mascara] = self._lida_visivel[self._mascara]

        self._receber(atual)
        if not self.pausado and not self.trabalhando:
            self._ler_se_preciso(atual)
        self._anterior = atual
        return self.visiveis

    def _ler_se_preciso(self, atual: np.ndarray) -> None:
        if not mudou(self._lida, atual):
            self._mudou_em = None
            if self._resultado and not self.visiveis:
                self._mostrar(self._lida, self._resultado, atual)  # voltou à mesma tela
            return
        if self._mudou_em is None:
            self._mudou_em = self._agora()
        parou = self._anterior is not None and not mudou(self._anterior, atual)
        if parou or self._agora() - self._mudou_em >= ESPERA_MAXIMA:
            self._mudou_em = None
            self._comecar(atual)

    def _comecar(self, imagem: np.ndarray) -> None:
        self._lida = imagem
        self._resultado = []
        self.trabalhando = True
        self._comecou_em = self._agora()
        self.erro = None
        # Daemon: fechar o programa não espera a LLM terminar.
        threading.Thread(target=self._trabalhar, args=(imagem,), daemon=True).start()

    def _trabalhar(self, imagem: np.ndarray) -> None:
        parcial: list[Remendo] = []

        def publicar(remendos: list[Remendo]) -> None:
            parcial[:] = remendos
            self._prontos.put(_Resultado(imagem, list(remendos), final=False))

        try:
            resultado = _Resultado(imagem, self._processar(imagem, publicar), final=True)
        except ErroDeTraducao as erro:
            resultado = _Resultado(imagem, parcial, True, str(erro), erro.definitivo)
        except Exception as erro:  # a janela precisa continuar viva para mostrar o erro
            log.exception("falha ao ler a tela")
            resultado = _Resultado(imagem, parcial, True, f"falha inesperada: {erro}", True)
        self._prontos.put(resultado)

    def _receber(self, atual: np.ndarray | None) -> None:
        while not self._prontos.empty():
            resultado = self._prontos.get()
            if resultado.final:
                self.trabalhando = False
                self.erro = resultado.erro
                if resultado.definitivo:
                    self.pausar()
            # Depois de uma pausa, um resultado antigo não vale mais.
            if self.pausado or atual is None or resultado.imagem is not self._lida:
                continue
            self._resultado = resultado.remendos
            self._mostrar(resultado.imagem, resultado.remendos, atual)

    def _mostrar(self, imagem: np.ndarray, remendos: list[Remendo], atual: np.ndarray) -> None:
        if _saiu_do_lugar(imagem, atual, remendos, None):
            self._lida = None  # a tela mudou durante a tradução: lê de novo
            self.visiveis = []
            return
        self.visiveis = remendos
        self._lida_visivel = imagem
        self._mascara = _mascara(imagem.shape, remendos)
