"""Janelas da sobreposição: seleção da área, traduções e painel de controle."""

from __future__ import annotations

import math
import signal
import sys
from collections.abc import Callable

import numpy as np
from PySide6.QtCore import QPoint, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QGuiApplication,
    QImage,
    QPainter,
    QPen,
    QRegion,
    QScreen,
)
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLabel, QPushButton, QWidget

from ..captura import ErroDeCaptura, Regiao, abrir_area
from ..modelos import Caixa, Fala
from .controle import TRACO, Controle, Processar, Quadro
from .remendos import Remendo

# Como no controle, mais a informação de que a pessoa escolheu a área à mão.
Detectar = Callable[[np.ndarray, "Caixa | None", bool], tuple[list[Fala], list[Caixa]]]

INTERVALO_ROLANDO = 40  # milissegundos

_QUEBRA = Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignCenter
_FLUTUANTE = (
    Qt.WindowType.FramelessWindowHint
    | Qt.WindowType.WindowStaysOnTopHint
    | Qt.WindowType.Tool
    | Qt.WindowType.WindowDoesNotAcceptFocus
)


def _fonte(tamanho: int) -> QFont:
    fonte = QFont()
    fonte.setFamilies(["Comic Neue", "Comic Sans MS", "Chalkboard SE", "Noto Sans", "Arial"])
    fonte.setPixelSize(tamanho)
    fonte.setBold(True)
    return fonte


def medir(texto: str, tamanho: int, largura: int) -> tuple[int, int]:
    metrica = QFontMetrics(_fonte(tamanho))
    ocupado = metrica.boundingRect(QRect(0, 0, largura, 100_000), _QUEBRA, texto)
    return ocupado.width() + 2, ocupado.height()


def _retangulo(caixa: Caixa) -> QRectF:
    return QRectF(caixa.x1, caixa.y1, caixa.largura, caixa.altura)


def pintar(pintor: QPainter, remendos: list[Remendo], folga: float = 0) -> None:
    """Desenha os remendos em coordenadas da imagem capturada.

    `folga` estende os fundos, para cobrir o arredondamento do recorte da janela.
    """
    pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
    # Primeiro todos os fundos, para nenhum cobrir a tradução vizinha.
    for remendo in remendos:
        for caixa in (remendo.apagar, remendo.escrever):
            fundo = _retangulo(caixa).adjusted(-folga, -folga, folga, folga)
            pintor.fillRect(fundo, QColor(*remendo.fundo))
    for remendo in remendos:
        pintor.setPen(QColor(*remendo.cor))
        pintor.setFont(_fonte(remendo.tamanho_letra))
        pintor.drawText(_retangulo(remendo.escrever), int(_QUEBRA), remendo.texto)


def pintar_marcas(pintor: QPainter, marcas: list[Caixa]) -> None:
    """Contorna os balões encontrados que ainda não têm tradução."""
    pintor.setBrush(Qt.BrushStyle.NoBrush)
    pintor.setPen(QPen(QColor("#4da3ff"), TRACO))
    meio = TRACO / 2
    for marca in marcas:
        pintor.drawRect(_retangulo(marca).adjusted(meio, meio, -meio, -meio))


def desenhar_na_imagem(imagem: np.ndarray, remendos: list[Remendo]) -> np.ndarray:
    """Cópia da imagem (BGR) com as traduções aplicadas."""
    copia = np.ascontiguousarray(imagem).copy()
    altura, largura = copia.shape[:2]
    tela = QImage(copia.data, largura, altura, copia.strides[0], QImage.Format.Format_BGR888)
    pintor = QPainter(tela)
    pintar(pintor, remendos)
    pintor.end()
    return copia


class Traducoes(QWidget):
    """Janela transparente e que não recebe cliques, com o formato do que desenha."""

    def __init__(self, area: QRect):
        super().__init__(None, _FLUTUANTE | Qt.WindowType.WindowTransparentForInput)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow)
        self.setGeometry(area)
        self._quadro = Quadro()
        self._escala = 1.0

    def mostrar(self, quadro: Quadro, largura_imagem: int) -> None:
        if quadro == self._quadro:
            return
        self._quadro = quadro
        areas = quadro.areas()
        if not areas:
            self.hide()
            return
        self._escala = self.width() / largura_imagem
        # Recortar a janela dispensa a transparência, que nem todo Linux oferece.
        formato = QRegion()
        for c in areas:
            e = self._escala
            recorte = QRectF(c.x1 * e, c.y1 * e, c.largura * e, c.altura * e)
            formato += QRegion(recorte.toAlignedRect())
        self.setMask(formato)
        if not self.isVisible():
            self.show()
            self._deixar_passar_o_mouse()
            self.raise_()
        # Já, e não na próxima folga: o recorte novo não pode mostrar a pintura antiga.
        self.repaint()

    def _deixar_passar_o_mouse(self) -> None:
        # No X11, o Qt ignora esta opção ao criar a janela; é preciso reaplicá-la.
        if QGuiApplication.platformName() == "xcb":
            for ligado in (False, True):
                self.windowHandle().setFlag(Qt.WindowType.WindowTransparentForInput, ligado)

    def paintEvent(self, _evento) -> None:
        pintor = QPainter(self)
        pintor.scale(self._escala, self._escala)
        pintar_marcas(pintor, self._quadro.marcas)
        pintar(pintor, self._quadro.remendos, folga=1 / self._escala)
        pintor.end()


class Painel(QWidget):
    """Mostra a situação e permite pausar, trocar a área e sair."""

    def __init__(self, ao_pausar, ao_trocar_area, ao_sair):
        super().__init__(None, _FLUTUANTE)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow)
        self.setStyleSheet(
            "Painel { background: #20222b; } QLabel { color: white; padding: 0 6px; }"
            "QPushButton { color: white; background: #3b3f4f; border: 0; padding: 6px 10px; }"
            "QPushButton:hover { background: #565c73; }"
        )
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self._situacao = QLabel("Iniciando…")
        self._situacao.setFixedWidth(230)
        self.pausa = QPushButton("Pausar")
        area = QPushButton("Área")
        sair = QPushButton("Sair")
        self.pausa.clicked.connect(ao_pausar)
        area.clicked.connect(ao_trocar_area)
        sair.clicked.connect(ao_sair)
        linha = QHBoxLayout(self)
        linha.setContentsMargins(6, 6, 6, 6)
        for item in (self._situacao, self.pausa, area, sair):
            linha.addWidget(item)
        self.adjustSize()
        self._arraste: QPoint | None = None

    def posicionar(self, tela: QScreen) -> None:
        livre = tela.availableGeometry()
        self.move(livre.right() - self.width() - 16, livre.bottom() - self.height() - 16)

    def atualizar(self, texto: str, pausado: bool) -> None:
        self.pausa.setText("Continuar" if pausado else "Pausar")
        if self._situacao.toolTip() != texto:
            largura = self._situacao.width() - 14
            corte = Qt.TextElideMode.ElideRight
            self._situacao.setText(self._situacao.fontMetrics().elidedText(texto, corte, largura))
            self._situacao.setToolTip(texto)

    def mousePressEvent(self, evento) -> None:
        self._arraste = evento.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, evento) -> None:
        if self._arraste is not None:
            self.move(evento.globalPosition().toPoint() - self._arraste)

    def mouseReleaseEvent(self, _evento) -> None:
        self._arraste = None


class Selecao(QWidget):
    """Escurece a tela para a pessoa arrastar um retângulo sobre os quadrinhos."""

    TAMANHO_MINIMO = 40

    def __init__(self, tela: QScreen, ao_escolher, ao_desistir):
        super().__init__(
            None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        # Uma foto da tela como fundo funciona mesmo onde não há transparência.
        self._foto = tela.grabWindow(0)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setGeometry(tela.geometry())
        self._ao_escolher = ao_escolher
        self._ao_desistir = ao_desistir
        self._inicio: QPoint | None = None
        self._fim = QPoint()

    def _area(self) -> QRect:
        if self._inicio is None:
            return QRect()
        return QRect(self._inicio, self._fim).normalized() & self.rect()

    def _concluir(self, area: QRect) -> None:
        self.close()
        self._ao_escolher(area.translated(self.pos()))

    def mousePressEvent(self, evento) -> None:
        self._inicio = self._fim = evento.position().toPoint()

    def mouseMoveEvent(self, evento) -> None:
        self._fim = evento.position().toPoint()
        self.update()

    def mouseReleaseEvent(self, _evento) -> None:
        area = self._area()
        if min(area.width(), area.height()) >= self.TAMANHO_MINIMO:
            self._concluir(area)
        else:
            self._inicio = None
            self.update()

    def keyPressEvent(self, evento) -> None:
        if evento.key() == Qt.Key.Key_Escape:
            self.close()
            self._ao_desistir()
        elif evento.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._concluir(self.rect())

    def paintEvent(self, _evento) -> None:
        pintor = QPainter(self)
        area = self._area()
        pintor.drawPixmap(self.rect(), self._foto)
        pintor.setClipRegion(QRegion(self.rect()) - QRegion(area))
        pintor.fillRect(self.rect(), QColor(0, 0, 0, 130))
        pintor.setClipping(False)
        if area.isEmpty():
            pintor.setPen(QColor("white"))
            fonte = QFont()
            fonte.setPixelSize(22)
            pintor.setFont(fonte)
            pintor.drawText(
                self.rect(),
                int(Qt.AlignmentFlag.AlignCenter),
                "Arraste sobre a área dos quadrinhos\nEnter: tela inteira   Esc: cancelar",
            )
            return
        pintor.setPen(QPen(QColor("#4da3ff"), 2))
        pintor.drawRect(area)


def area_nativa(area: QRect, tela: QScreen) -> Regiao:
    """Converte coordenadas do Qt para as da captura de tela.

    No macOS as duas usam pontos. Nos outros sistemas a captura usa pixels, e o Qt
    aplica a escala do monitor a partir do canto dele.
    """
    if sys.platform == "darwin":
        return area.x(), area.y(), area.width(), area.height()
    escala, canto = tela.devicePixelRatio(), tela.geometry().topLeft()
    return (
        round(canto.x() + (area.x() - canto.x()) * escala),
        round(canto.y() + (area.y() - canto.y()) * escala),
        round(area.width() * escala),
        round(area.height() * escala),
    )


class Aplicativo:
    def __init__(
        self, detectar: Detectar, processar: Processar, tela: QScreen, intervalo: float
    ):
        self._detectar = detectar
        self._processar = processar
        self._intervalo = math.ceil(intervalo * 1000)
        self._tela = tela
        self._controle: Controle | None = None
        self._traducoes: Traducoes | None = None
        self._captura = None
        self._largura_imagem = 1
        self._erro_captura: str | None = None
        self._painel = Painel(self._alternar_pausa, self.escolher_area, QApplication.quit)
        self._relogio = QTimer()
        self._relogio.setSingleShot(True)
        self._relogio.timeout.connect(self._avancar)

    def escolher_area(self) -> None:
        self._relogio.stop()
        self._painel.hide()
        if self._traducoes:
            self._traducoes.mostrar(Quadro(), 1)
        # Dá tempo de as janelas sumirem antes da foto.
        QTimer.singleShot(200, self._abrir_selecao)

    def _abrir_selecao(self) -> None:
        self._selecao = Selecao(self._tela, self.iniciar, self._desistir)
        self._selecao.show()
        self._selecao.raise_()
        self._selecao.activateWindow()

    def _desistir(self) -> None:
        if self._controle is None:
            QApplication.quit()
            return
        self._controle.pausar()
        self._controle.continuar()
        self._painel.show()
        self._relogio.start(0)

    def iniciar(self, area: QRect) -> None:
        self.fechar()
        self._area = area
        self._captura = abrir_area(area_nativa(area, self._tela))
        self._fonte_imagem = self._captura.__enter__()
        self._traducoes = Traducoes(area)
        escolhida = area != self._tela.geometry()

        def detectar(imagem, rolavel):
            return self._detectar(imagem, rolavel, escolhida)

        self._controle = Controle(self._capturar, detectar, self._processar)
        self._painel.posicionar(self._tela)
        self._painel.show()
        self._relogio.start(0)

    def fechar(self) -> None:
        self._relogio.stop()
        if self._traducoes:
            self._traducoes.close()
        if self._captura:
            self._captura.__exit__(None, None, None)
            self._captura = None

    def _capturar(self) -> tuple[np.ndarray, list[Caixa]]:
        imagem = self._fonte_imagem.capturar()
        self._largura_imagem = imagem.shape[1]
        # O painel não faz parte da página: apaga-o da captura.
        painel = self._painel.geometry() & self._area
        if not painel.isEmpty():
            escala = imagem.shape[1] / self._area.width()
            painel.translate(-self._area.topLeft())
            y1, y2 = int(painel.top() * escala), math.ceil((painel.bottom() + 1) * escala)
            x1, x2 = int(painel.left() * escala), math.ceil((painel.right() + 1) * escala)
            imagem[y1:y2, x1:x2] = 128
            return imagem, [Caixa(x1, y1, x2, y2)]
        return imagem, []

    def _alternar_pausa(self) -> None:
        if self._controle.pausado:
            self._controle.continuar()
        else:
            self._controle.pausar()
        self._avancar()

    def _avancar(self) -> None:
        try:
            estava_visivel = self._traducoes.isVisible()
            self._traducoes.mostrar(self._controle.avancar(), self._largura_imagem)
            if self._traducoes.isVisible() and not estava_visivel:
                self._painel.raise_()  # as traduções não podem cobrir os botões
            self._erro_captura = None
        except ErroDeCaptura as erro:
            self._erro_captura = str(erro)
        self._painel.atualizar(self._situacao(), self._controle.pausado)
        # Durante a rolagem, acompanha a página mais de perto.
        rapido = self._controle.em_movimento and not self._controle.pausado
        self._relogio.start(min(INTERVALO_ROLANDO, self._intervalo) if rapido else self._intervalo)

    def _situacao(self) -> str:
        controle = self._controle
        if self._erro_captura or controle.erro:
            return f"Erro: {self._erro_captura or controle.erro}"
        if controle.pausado:
            return "Pausado"
        esperando, quantidade = len(controle.quadro.marcas), len(controle.quadro.remendos)
        if controle.traduzindo:
            if esperando:
                return f"Traduzindo {esperando}… {controle.segundos} s"
            return f"Traduzindo… {controle.segundos} s"
        if not quantidade:
            return "Procurando balões" if not esperando else f"{esperando} encontrados"
        return f"{quantidade} " + ("fala traduzida" if quantidade == 1 else "falas traduzidas")


def executar(
    detectar: Detectar,
    processar: Processar,
    intervalo: float,
    monitor: int = 1,
    regiao: Regiao | None = None,
    selecionar: bool = False,
) -> int:
    """Abre a sobreposição e só retorna quando a pessoa sai."""
    app = QApplication.instance() or QApplication(["tradutor-cartoon"])
    app.setQuitOnLastWindowClosed(False)
    signal.signal(signal.SIGINT, signal.SIG_DFL)  # Ctrl+C no terminal encerra

    primaria = QGuiApplication.primaryScreen()
    telas = [primaria, *(t for t in QGuiApplication.screens() if t is not primaria)]
    if not 1 <= monitor <= len(telas):
        raise ErroDeCaptura(f"monitor {monitor} não existe (disponíveis: 1 a {len(telas)})")
    tela = telas[monitor - 1]

    aplicativo = Aplicativo(detectar, processar, tela, intervalo)
    if regiao:
        # A região vem em unidades da captura; volta para as do Qt.
        escala = 1.0 if sys.platform == "darwin" else tela.devicePixelRatio()
        x, y, largura, altura = (round(valor / escala) for valor in regiao)
        area = QRect(x, y, largura, altura).translated(tela.geometry().topLeft())
        area &= tela.geometry()
        if area.isEmpty():
            raise ErroDeCaptura("a região fica fora do monitor")
        aplicativo.iniciar(area)
    elif selecionar:
        aplicativo.escolher_area()
    else:
        aplicativo.iniciar(tela.geometry())
    try:
        return app.exec()
    finally:
        aplicativo.fechar()
