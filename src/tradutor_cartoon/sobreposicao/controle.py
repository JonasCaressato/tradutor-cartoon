"""Acompanha a página: encontra balões enquanto ela rola e mantém as traduções no lugar.

Não depende de interface gráfica. Cada balão é guardado com a posição na página, não
na tela. A cada `avancar`:

- mede-se quanto a página rolou desde a última captura, e tudo anda junto;
- se a tela mudou, os balões são procurados de novo, em segundo plano;
- balões novos são marcados na hora, e lidos e traduzidos em segundo plano;
- só aparece o que ainda confere com a tela: um menu por cima esconde a tradução.

O que a sobreposição desenha também sai na captura. Esses pixels são trocados pelos da
captura anterior, já limpa, na posição para onde a página rolou.
"""

from __future__ import annotations

import logging
import queue
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field

import cv2
import numpy as np

from ..captura import mudou
from ..detector import ErroDeDeteccao
from ..leitor import Recorte
from ..modelos import Caixa, Fala
from ..tradutor import ErroDeTraducao
from .remendos import Remendo
from .rolagem import medir_rolagem

log = logging.getLogger(__name__)

FOLGA = 3  # pixels em volta do que foi desenhado, por causa da escala do monitor
TRACO = 4  # pixels; espessura da marca em volta de um balão ainda sem tradução
ROLAGEM_RAPIDA = 100  # pixels por captura; acima disso, a tradução só atrapalharia
TOLERANCIA = 3  # capturas sem relação com a anterior antes de recomeçar
ENTRE_BUSCAS = 1.5  # segundos, com a página parada (anúncios animados)
ENTRE_TENTATIVAS = 10.0  # segundos, depois de uma falha na tradução
MAXIMO_GUARDADO = 200  # falas

Capturar = Callable[[], tuple[np.ndarray, list[Caixa]]]
"""Devolve a tela e as partes dela tampadas pelo próprio programa."""
Detectar = Callable[[np.ndarray, "Caixa | None"], tuple[list[Fala], list[Caixa]]]
Publicar = Callable[[list["Remendo | None"], list[bool]], None]
"""Remendo de cada recorte e se a tradução dele já terminou."""
Processar = Callable[[list[Recorte], Publicar], None]


@dataclass
class Quadro:
    """O que deve estar desenhado agora, em coordenadas da captura."""

    remendos: list[Remendo] = field(default_factory=list)
    marcas: list[Caixa] = field(default_factory=list)
    limite: Caixa | None = None  # não desenhar fora daqui

    def areas(self) -> list[Caixa]:
        """Retângulos ocupados pelo desenho."""
        ocupadas = [c for r in self.remendos for c in (r.apagar, r.escrever)]
        for m in self.marcas:
            ocupadas += [
                Caixa(m.x1, m.y1, m.x2, m.y1 + TRACO),
                Caixa(m.x1, m.y2 - TRACO, m.x2, m.y2),
                Caixa(m.x1, m.y1, m.x1 + TRACO, m.y2),
                Caixa(m.x2 - TRACO, m.y1, m.x2, m.y2),
            ]
        if self.limite:
            ocupadas = [c.cortar(self.limite) for c in ocupadas]
        return [c for c in ocupadas if c.largura and c.altura]


@dataclass(eq=False)
class _Acompanhada:
    fala: Fala  # em coordenadas da página, como `area`
    area: Caixa
    foto: np.ndarray  # a página, sem desenhos, em `area`
    cortada: bool  # parte da fala estava fora da tela
    situacao: str = "nova"  # nova -> lendo -> pronta
    remendo: Remendo | None = None  # em coordenadas da foto


@dataclass
class _Busca:
    imagem: np.ndarray
    posicao: int
    tampadas: list[Caixa]
    pagina: int
    falas: list[Fala] = field(default_factory=list)
    arte: list[Caixa] = field(default_factory=list)
    erro: str | None = None


@dataclass
class _Resultado:
    pedidas: list[_Acompanhada]
    remendos: list[Remendo | None]
    prontas: list[bool]
    final: bool = False
    erro: str | None = None
    definitivo: bool = False


class Controle:
    def __init__(
        self,
        capturar: Capturar,
        detectar: Detectar,
        processar: Processar,
        agora: Callable[[], float] = time.monotonic,
    ):
        self._capturar = capturar
        self._detectar = detectar
        self._processar = processar
        self._agora = agora
        self._buscas: queue.SimpleQueue[_Busca] = queue.SimpleQueue()
        self._resultados: queue.SimpleQueue[_Resultado] = queue.SimpleQueue()
        self.buscando = False
        self.traduzindo = False
        self._comecou_em = 0.0
        self.pausado = False
        self.erro: str | None = None
        self._tentar_em = 0.0
        self._pagina = 0
        self._desenhados = [Quadro(), Quadro()]
        self._recomecar()

    def _recomecar(self) -> None:
        """Esquece a página atual."""
        self._pagina += 1
        self._falas: list[_Acompanhada] = []
        self._posicao = 0  # quanto a página já rolou para baixo
        self._anterior: np.ndarray | None = None  # última captura, limpa
        self._nao_vistos: np.ndarray | None = None  # pixels dela ainda desconhecidos
        self._perdidas = 0
        self._rolavel: Caixa | None = None
        self._arte: list[Caixa] = []
        self._buscada: np.ndarray | None = None
        self._buscou_em = float("-inf")
        self.em_movimento = False
        self.quadro = Quadro()

    @property
    def segundos(self) -> int:
        """Há quanto tempo a tradução em andamento começou."""
        return int(self._agora() - self._comecou_em)

    def pausar(self) -> None:
        self.pausado = True
        self._recomecar()

    def continuar(self) -> None:
        self.pausado = False
        self.erro = None
        self._tentar_em = 0.0

    def avancar(self) -> Quadro:
        """Faz uma rodada e devolve o que deve estar na tela."""
        self._receber_traducoes()
        if self.pausado:
            self._receber_buscas()
            self.quadro = Quadro()
        else:
            self.quadro = self._acompanhar()
        # A janela pode demorar uma captura para se redesenhar: guarda as duas últimas.
        self._desenhados = [self._desenhados[1], self.quadro]
        return self.quadro

    # Captura e rolagem

    def _acompanhar(self) -> Quadro:
        atual, tampadas = self._capturar()
        desenhado = self._mascara(atual)
        completa = True
        if self._anterior is None:
            if desenhado is not None:
                return Quadro()  # espera os desenhos antigos sumirem
            andou = 0
        else:
            andou = self._medir(atual, desenhado)
            if andou is None:
                self.em_movimento = True
                self._perdidas += 1
                if self._perdidas > TOLERANCIA:
                    self._recomecar()
                return Quadro()
            if andou:
                self._aprender_rolavel(atual, desenhado)
            self._nao_vistos = self._limpar(atual, desenhado, andou)
            completa = self._nao_vistos is None
        self._perdidas = 0
        self._posicao -= andou
        self.em_movimento = andou != 0
        self._anterior = atual

        self._receber_buscas()
        if completa:
            self._buscar_se_preciso(atual, tampadas)
        if not self.traduzindo:
            self._traduzir_pendentes(atual.shape[0])
        if abs(andou) > ROLAGEM_RAPIDA:
            return Quadro()
        return self._montar(atual, desenhado, tampadas)

    def _mascara(self, imagem: np.ndarray) -> np.ndarray | None:
        """Pixels da captura que podem ter sido desenhados por nós."""
        areas = [area for quadro in self._desenhados for area in quadro.areas()]
        if not areas:
            return None
        tela = Caixa(0, 0, imagem.shape[1], imagem.shape[0])
        mascara = np.zeros(imagem.shape[:2], bool)
        for area in areas:
            c = area.ampliar(FOLGA, tela)
            mascara[c.y1 : c.y2, c.x1 : c.x2] = True
        return mascara

    def _medir(self, atual: np.ndarray, desenhado: np.ndarray | None) -> int | None:
        if atual.shape != self._anterior.shape:
            return None
        # Fora da arte e da parte que rola há barras paradas, que atrapalham a medida.
        x1, x2, y1, y2 = 0, atual.shape[1], 0, atual.shape[0]
        if self._arte:
            x1, x2 = min(c.x1 for c in self._arte), max(c.x2 for c in self._arte)
        if self._rolavel and self._rolavel.altura > 0.5 * y2:
            y1, y2 = self._rolavel.y1, self._rolavel.y2
        area = np.s_[y1:y2, x1:x2]
        return medir_rolagem(
            self._anterior[area],
            atual[area],
            None if desenhado is None else desenhado[area],
        )

    def _limpar(
        self, atual: np.ndarray, desenhado: np.ndarray | None, andou: int
    ) -> np.ndarray | None:
        """Troca os desenhos pelo que há embaixo deles.

        Devolve a máscara dos pixels que ainda não foram vistos, ou None se não houver.
        """
        if desenhado is None:
            return None
        linhas, colunas = np.nonzero(desenhado)
        y1, y2 = (self._rolavel.y1, self._rolavel.y2) if self._rolavel else (0, len(atual))
        rola = (linhas >= y1) & (linhas < y2)
        origem = np.where(rola, linhas - andou, linhas)
        visto = ~rola | ((origem >= y1) & (origem < y2))
        if self._nao_vistos is not None:
            visto[visto] = ~self._nao_vistos[origem[visto], colunas[visto]]
        atual[linhas[visto], colunas[visto]] = self._anterior[origem[visto], colunas[visto]]
        if visto.all():
            return None
        atual[linhas[~visto], colunas[~visto]] = 128
        faltam = np.zeros_like(desenhado)
        faltam[linhas[~visto], colunas[~visto]] = True
        return faltam

    def _aprender_rolavel(self, atual: np.ndarray, desenhado: np.ndarray | None) -> None:
        """Descobre que parte da tela rola; o resto são barras do navegador e do site."""
        if not self._arte:
            return
        x1, x2 = min(c.x1 for c in self._arte), max(c.x2 for c in self._arte)
        diferenca = cv2.absdiff(atual[:, x1:x2], self._anterior[:, x1:x2]).max(axis=2) > 25
        if desenhado is not None:
            diferenca &= ~desenhado[:, x1:x2]
        linhas = np.flatnonzero(diferenca.mean(axis=1) > 0.02)
        if len(linhas):
            nova = Caixa(x1, int(linhas[0]), x2, int(linhas[-1]) + 1)
            self._rolavel = self._rolavel.unir(nova) if self._rolavel else nova

    # Busca de balões

    def _buscar_se_preciso(self, atual: np.ndarray, tampadas: list[Caixa]) -> None:
        if self.buscando or not mudou(self._buscada, atual):
            return
        if not self.em_movimento and self._agora() - self._buscou_em < ENTRE_BUSCAS:
            # Ao parar de rolar, a última busca pode ser de antes: refaz sem esperar.
            if self._posicao == self._posicao_buscada:
                return
        self.buscando = True
        self._buscada = atual
        self._posicao_buscada = self._posicao
        self._buscou_em = self._agora()
        busca = _Busca(atual, self._posicao, tampadas, self._pagina)
        threading.Thread(target=self._procurar, args=(busca, self._rolavel), daemon=True).start()

    def _procurar(self, busca: _Busca, rolavel: Caixa | None) -> None:
        try:
            busca.falas, busca.arte = self._detectar(busca.imagem, rolavel)
        except ErroDeDeteccao as erro:
            busca.erro = str(erro)
        except Exception as erro:  # a janela precisa continuar viva para mostrar o erro
            log.exception("falha ao procurar balões")
            busca.erro = f"falha inesperada: {erro}"
        self._buscas.put(busca)

    def _receber_buscas(self) -> None:
        while not self._buscas.empty():
            busca = self._buscas.get()
            self.buscando = False
            if self.pausado or busca.pagina != self._pagina:
                continue
            if busca.erro:
                self.pausar()
                self.erro = busca.erro
                return
            self._arte = busca.arte
            self._juntar(busca)

    def _juntar(self, busca: _Busca) -> None:
        altura, largura = busca.imagem.shape[:2]
        tela = Caixa(0, 0, largura, altura)
        visivel = self._rolavel or tela
        # O conteúdo foi trocado sem a página rolar: o que se sabia não vale mais.
        self._falas = [
            a
            for a in self._falas
            if a.area.mover(0, -busca.posicao).fracao_em(visivel) < 1
            or _confere(a, busca.imagem, busca.posicao, None, busca.tampadas)
        ]
        for fala in busca.falas:
            if any(fala.texto.fracao_em(t) > 0 for t in busca.tampadas):
                continue  # embaixo do painel; aparece quando a página rolar
            c = fala.caixa
            cortada = (
                c.y1 <= visivel.y1 + 3
                or c.y2 >= visivel.y2 - 3
                or c.x1 <= 2
                or c.x2 >= largura - 2
            )
            # Espaço em volta para a tradução, que pode ser maior que o original.
            folga = 16 if fala.balao else max(16, round(0.75 * max(fala.texto.largura, fala.texto.altura)))
            area = fala.caixa.ampliar(folga, tela)
            nova = _Acompanhada(
                fala.mover(0, busca.posicao),
                area.mover(0, busca.posicao),
                busca.imagem[area.y1 : area.y2, area.x1 : area.x2].copy(),
                cortada,
            )
            iguais = [a for a in self._falas if _mesma(a, nova)]
            if any(not _melhor(nova, a) for a in iguais):
                continue
            self._falas = [a for a in self._falas if a not in iguais] + [nova]
        self._falas = self._falas[-MAXIMO_GUARDADO:]

    # Tradução

    def _traduzir_pendentes(self, altura: int) -> None:
        if self._agora() < self._tentar_em:
            return
        pendentes = [a for a in self._falas if a.situacao == "nova" and not a.cortada]
        # Primeiro o que a pessoa está vendo; depois, o que ficou para trás.
        na_tela = [
            a
            for a in pendentes
            if self._posicao < a.fala.texto.y2 and a.fala.texto.y1 < self._posicao + altura
        ]
        pedidas = na_tela or pendentes[-8:]
        if not pedidas or self.em_movimento:
            return
        for a in pedidas:
            a.situacao = "lendo"
        self.traduzindo = True
        self._comecou_em = self._agora()
        self.erro = None
        # Daemon: fechar o programa não espera a LLM terminar.
        threading.Thread(target=self._traduzir, args=(pedidas,), daemon=True).start()

    def _traduzir(self, pedidas: list[_Acompanhada]) -> None:
        nada = [None] * len(pedidas), [False] * len(pedidas)

        def publicar(remendos: list[Remendo | None], prontas: list[bool]) -> None:
            self._resultados.put(_Resultado(pedidas, list(remendos), list(prontas)))

        recortes = [
            Recorte(a.foto, a.fala.mover(-a.area.x1, -a.area.y1), a.fala.caixa) for a in pedidas
        ]
        fim = _Resultado(pedidas, *nada, final=True)
        try:
            self._processar(recortes, publicar)
        except ErroDeTraducao as erro:
            fim.erro, fim.definitivo = str(erro), erro.definitivo
        except Exception as erro:  # idem
            log.exception("falha ao traduzir")
            fim.erro, fim.definitivo = f"falha inesperada: {erro}", True
        self._resultados.put(fim)

    def _receber_traducoes(self) -> None:
        while not self._resultados.empty():
            resultado = self._resultados.get()
            for a, remendo, pronta in zip(
                resultado.pedidas, resultado.remendos, resultado.prontas
            ):
                if pronta:
                    a.remendo, a.situacao = remendo, "pronta"
            if not resultado.final:
                continue
            self.traduzindo = False
            if resultado.definitivo:
                self.pausar()
            elif resultado.erro:
                self._tentar_em = self._agora() + ENTRE_TENTATIVAS
            self.erro = resultado.erro
            for a in resultado.pedidas:
                if a.situacao == "lendo":
                    a.situacao = "nova" if resultado.erro else "pronta"

    # Desenho

    def _montar(
        self, atual: np.ndarray, desenhado: np.ndarray | None, tampadas: list[Caixa]
    ) -> Quadro:
        quadro = Quadro(limite=self._rolavel)
        tela = Caixa(0, 0, atual.shape[1], atual.shape[0])
        for a in self._falas:
            if a.situacao == "pronta" and a.remendo is None:
                continue
            if not _confere(a, atual, self._posicao, desenhado, tampadas, self._rolavel):
                continue
            # Desenhar aqui impediria de ver o que falta: espera aparecer.
            if self._nao_vistos is not None:
                c = a.area.mover(0, -self._posicao).ampliar(4 * FOLGA, tela)
                if self._nao_vistos[c.y1 : c.y2, c.x1 : c.x2].any():
                    continue
            if a.remendo:
                quadro.remendos.append(a.remendo.mover(a.area.x1, a.area.y1 - self._posicao))
            else:
                quadro.marcas.append(a.fala.caixa.mover(0, -self._posicao).ampliar(4, tela))
        return quadro


def _mesma(a: _Acompanhada, b: _Acompanhada) -> bool:
    def coincidem(x: Caixa, y: Caixa) -> bool:
        return max(x.fracao_em(y), y.fracao_em(x)) > 0.5

    if coincidem(a.fala.texto, b.fala.texto):
        return True
    # De uma fala cortada, o detector erra o lugar do texto; o balão é mais confiável.
    return (a.cortada or b.cortada) and coincidem(a.fala.caixa, b.fala.caixa)


def _melhor(nova: _Acompanhada, antiga: _Acompanhada) -> bool:
    """Se vale trocar: a fala antiga estava incompleta e a nova mostra mais."""
    if nova.cortada:
        return antiga.cortada and nova.fala.texto.altura > antiga.fala.texto.altura
    return antiga.cortada or nova.fala.texto.altura > 1.25 * antiga.fala.texto.altura


def _confere(
    a: _Acompanhada,
    imagem: np.ndarray,
    posicao: int,
    desenhado: np.ndarray | None,
    tampadas: list[Caixa],
    rolavel: Caixa | None = None,
) -> bool:
    """Se a fala está mesmo naquele lugar da tela."""
    tela = rolavel or Caixa(0, 0, imagem.shape[1], imagem.shape[0])
    alvo = a.fala.caixa.mover(0, -posicao).ampliar(8, a.area.mover(0, -posicao))
    c = alvo.cortar(tela)
    if c.largura * c.altura < 0.3 * alvo.largura * alvo.altura:
        return False
    x, y = c.x1 - a.area.x1, c.y1 + posicao - a.area.y1
    foto = a.foto[y : y + c.altura, x : x + c.largura]
    recorte = np.s_[c.y1 : c.y2, c.x1 : c.x2]
    diferente = cv2.absdiff(foto, imagem[recorte]).max(axis=2) > 30
    vale = np.ones(diferente.shape, bool) if desenhado is None else ~desenhado[recorte]
    for t in tampadas:
        t = t.cortar(c).mover(-c.x1, -c.y1)
        vale[t.y1 : t.y2, t.x1 : t.x2] = False
    return not vale.any() or float(diferente[vale].mean()) < 0.15
