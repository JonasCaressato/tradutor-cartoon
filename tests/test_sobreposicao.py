import os
import time

import cv2
import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from tradutor_cartoon.modelos import Balao, Caixa, Fala, Linha
from tradutor_cartoon.sobreposicao.controle import ENTRE_TENTATIVAS, Controle, Quadro
from tradutor_cartoon.sobreposicao.remendos import LETRA_MINIMA, Remendo, criar_remendo
from tradutor_cartoon.sobreposicao.rolagem import medir_rolagem
from tradutor_cartoon.tradutor import ErroDeTraducao

RNG = np.random.default_rng(0)


def textura(altura, largura):
    """Desenho aleatório com manchas grandes, como arte de verdade."""
    pequena = RNG.integers(0, 255, (altura // 20, largura // 20, 3), dtype=np.uint8)
    return cv2.resize(pequena, (largura, altura), interpolation=cv2.INTER_CUBIC)


PAGINA = textura(2000, 400)
BARRA = textura(40, 400)
FALAS = [Fala(Caixa(100, y, 200, y + 40), Caixa(80, y - 20, 220, y + 60)) for y in (100, 700, 1300)]
ALTURA = 400


class Mundo:
    """Tela simulada: barra fixa, página que rola e o que a sobreposição desenha."""

    def __init__(self):
        self.rolagem = 0
        self.tempo = 0.0
        self.pagina = PAGINA.copy()
        self.falas = list(FALAS)
        self.menu = None
        self.tampadas = []
        self.vistas = []
        self.pedidos = []
        self.falha = None
        self.controle = Controle(
            self.capturar, self.detectar, self.processar, lambda: self.tempo
        )

    def limpa(self):
        tela = self.pagina[self.rolagem : self.rolagem + ALTURA].copy()
        tela[:40] = BARRA
        if self.menu:
            tela[self.menu.y1 : self.menu.y2, self.menu.x1 : self.menu.x2] = 200
        return tela

    def capturar(self):
        tela = self.limpa()
        for c in self.controle.quadro.areas():
            tela[c.y1 : c.y2, c.x1 : c.x2] = 7
        return tela, self.tampadas

    def detectar(self, imagem, rolavel):
        self.vistas.append((imagem.copy(), self.limpa()))
        area = Caixa(0, 40, 400, ALTURA)
        achadas = []
        for fala in self.falas:
            fala = fala.mover(0, -self.rolagem)
            texto = fala.texto.cortar(area)
            if texto.altura > 5:
                achadas.append(Fala(texto, fala.balao.cortar(area)))
        return achadas, [area]

    def processar(self, recortes, publicar):
        self.pedidos.append([r.posicao.y1 for r in recortes])
        if self.falha:
            raise self.falha
        remendos = [
            Remendo("OI", 20, (255, 255, 255), (0, 0, 0), r.fala.texto, r.fala.texto)
            for r in recortes
        ]
        publicar(remendos, [True] * len(remendos))

    def avancar(self, vezes=1):
        for _ in range(vezes):
            self.tempo += 0.4
            quadro = self.controle.avancar()
            limite = time.time() + 2
            c = self.controle
            while (c.buscando and c._buscas.empty()) or (c.traduzindo and c._resultados.empty()):
                assert time.time() < limite
                time.sleep(0.001)
        return quadro

    def alturas(self, quadro):
        return sorted(r.apagar.y1 for r in quadro.remendos)


@pytest.fixture
def mundo():
    return Mundo()


def test_marca_o_balao_e_depois_traduz(mundo):
    assert mundo.avancar().areas() == []
    quadro = mundo.avancar()
    assert len(quadro.marcas) == 1 and not quadro.remendos
    quadro = mundo.avancar()
    assert mundo.alturas(quadro) == [100] and not quadro.marcas
    mundo.avancar(10)
    assert len(mundo.vistas) == 1 and len(mundo.pedidos) == 1  # parada, nada é refeito


def test_traducao_acompanha_a_rolagem_sem_reler(mundo):
    mundo.avancar(3)
    for rolagem in (15, 30, 50):
        mundo.rolagem = rolagem
        assert mundo.alturas(mundo.avancar()) == [100 - rolagem]
    mundo.avancar(3)
    assert len(mundo.pedidos) == 1


def test_baloes_sao_marcados_durante_a_rolagem(mundo):
    mundo.avancar(3)
    marcados = 0
    for _ in range(12):
        mundo.rolagem += 40
        marcados += bool(mundo.avancar().marcas)
    assert marcados
    assert len(mundo.pedidos) == 1  # a leitura espera a página parar
    assert mundo.alturas(mundo.avancar(4)) == [700 - 480]


def test_voltar_mostra_na_hora_o_que_ja_foi_traduzido(mundo):
    mundo.avancar(3)
    for _ in range(8):
        mundo.rolagem += 80
        mundo.avancar()
    mundo.avancar(3)
    for _ in range(8):
        mundo.rolagem -= 80
        mundo.avancar()
    # Poucas rodadas bastam: só é preciso ver o que estava embaixo dos desenhos.
    assert mundo.alturas(mundo.avancar(3)) == [100]
    assert mundo.pedidos.count([80]) == 1


def test_rolagem_rapida_esconde_ate_diminuir(mundo):
    mundo.avancar(3)
    mundo.rolagem = 150
    assert mundo.avancar().areas() == []


def test_nunca_le_os_proprios_desenhos(mundo):
    mundo.avancar(3)
    for _ in range(20):
        mundo.rolagem += 30
        mundo.avancar()
    mundo.avancar(3)
    assert len(mundo.vistas) > 5
    for vista, limpa in mundo.vistas:
        assert np.array_equal(vista[43:], limpa[43:])


def test_fala_cortada_so_e_lida_inteira(mundo):
    mundo.rolagem = 325  # a segunda fala começa a 375 e termina fora da tela
    quadro = mundo.avancar(4)
    # Ainda não se sabe onde a página acaba, mas a borda da tela já basta.
    assert mundo.pedidos == [] and len(quadro.marcas) == 1
    for _ in range(4):
        mundo.rolagem += 30
        mundo.avancar()
    assert mundo.alturas(mundo.avancar(4)) == [700 - 445]
    assert mundo.pedidos == [[680 - 325]]  # a contagem começa onde a página estava


def test_fala_cortada_nao_fica_duplicada(mundo):
    mundo.rolagem = 340
    mundo.falas = [Fala(Caixa(202, 700, 218, 738), FALAS[1].balao)]  # texto mal localizado
    mundo.avancar(3)
    mundo.falas = list(FALAS)
    mundo.rolagem = 440
    mundo.avancar(2)
    mundo.rolagem = 460
    quadro = mundo.avancar(4)
    assert mundo.alturas(quadro) == [700 - 460] and not quadro.marcas


def test_ignora_o_que_esta_sob_o_painel(mundo):
    mundo.tampadas = [Caixa(150, 130, 400, 180)]
    assert mundo.avancar(4).areas() == [] and mundo.pedidos == []


def test_nao_desenha_sobre_a_barra_do_navegador(mundo):
    mundo.avancar(3)
    for _ in range(4):
        mundo.rolagem += 20
        quadro = mundo.avancar()
    assert quadro.limite.y1 >= 39
    assert all(c.y1 >= 39 for c in quadro.areas())


def test_menu_por_cima_esconde_a_traducao(mundo):
    mundo.avancar(3)
    mundo.menu = Caixa(60, 60, 260, 200)
    assert mundo.avancar().remendos == []


def test_troca_de_pagina_recomeca(mundo):
    mundo.avancar(3)
    mundo.pagina = textura(2000, 400)
    mundo.falas = [FALAS[0].mover(0, 100)]
    assert mundo.avancar().areas() == []
    assert mundo.alturas(mundo.avancar(8)) == [200]


def test_falha_na_traducao_tenta_de_novo_depois(mundo):
    mundo.falha = ErroDeTraducao("sem conexão")
    mundo.avancar(6)
    assert mundo.controle.erro == "sem conexão"
    assert not mundo.controle.pausado
    assert len(mundo.pedidos) == 1
    mundo.falha = None
    mundo.tempo += ENTRE_TENTATIVAS
    assert mundo.alturas(mundo.avancar(3)) == [100]


def test_erro_definitivo_pausa_e_continuar_tenta_de_novo(mundo):
    mundo.falha = ErroDeTraducao("falta o modelo", definitivo=True)
    mundo.avancar(6)
    assert mundo.controle.pausado
    assert mundo.controle.erro == "falta o modelo"
    mundo.falha = None
    mundo.controle.continuar()
    assert mundo.alturas(mundo.avancar(5)) == [100]


def test_pausar_esconde(mundo):
    mundo.avancar(3)
    mundo.controle.pausar()
    assert mundo.avancar(3).areas() == []


@pytest.mark.parametrize("passo", [-300, -37, 0, 1, 120])
def test_medir_rolagem(passo):
    antes, agora = PAGINA[600:1000], PAGINA[600 + passo : 1000 + passo].copy()
    tampado = np.zeros((400, 400), bool)
    tampado[150:200, 50:300] = True
    agora[tampado] = 255
    assert medir_rolagem(antes, agora, tampado) == -passo


def test_medir_rolagem_sem_relacao():
    assert medir_rolagem(PAGINA[:400], textura(400, 400)) is None


def balao(traducao, caixa_texto, caixa=None, texto="x"):
    b = Balao([Linha(caixa_texto, texto, 1.0)], caixa or caixa_texto, caixa is not None)
    b.texto, b.traducao = texto, traducao
    return b


def medir(texto, tamanho, largura):
    """Medidor simples: letras quadradas, quebrando em qualquer ponto."""
    por_linha = max(1, largura // tamanho)
    linhas = -(-len(texto) // por_linha)
    return min(len(texto), por_linha) * tamanho, linhas * tamanho


@pytest.fixture
def imagem():
    imagem = np.full((400, 400, 3), 255, np.uint8)
    imagem[200:] = (60, 20, 10)  # BGR
    return imagem


def test_remendo_fica_dentro_do_balao_com_cores_da_pagina(imagem):
    caixa = Caixa(50, 220, 350, 380)
    alvo = (balao("ola mundo", Caixa(150, 280, 250, 310), caixa))
    remendo = criar_remendo(imagem, alvo, medir)
    assert remendo.fundo == (10, 20, 60)
    assert remendo.cor == (255, 255, 255)
    e = remendo.escrever
    assert caixa.x1 < e.x1 and caixa.y1 < e.y1 and e.x2 < caixa.x2 and e.y2 < caixa.y2


def test_texto_longo_diminui_a_letra_e_nao_sai_da_imagem(imagem):
    alvo = (balao("palavra " * 12, Caixa(0, 0, 60, 60)))
    remendo = criar_remendo(imagem, alvo, medir)
    assert remendo.tamanho_letra == LETRA_MINIMA
    assert remendo.escrever.x1 >= 0 and remendo.escrever.y1 >= 0
    assert remendo.escrever.x2 <= 400 and remendo.escrever.y2 <= 400


def test_sem_traducao_nao_cobre_o_original(imagem):
    caixa = Caixa(10, 10, 60, 30)
    assert criar_remendo(imagem, balao(None, caixa), medir) is None
    assert criar_remendo(imagem, balao("NO", caixa, texto="NO"), medir) is None


REMENDO = Remendo(
    "OI", 20, (255, 255, 255), (0, 0, 0), Caixa(100, 100, 200, 150), Caixa(90, 90, 210, 160)
)


def test_janela_recorta_so_os_remendos():
    from PySide6.QtCore import QPoint, QRect
    from PySide6.QtWidgets import QApplication

    from tradutor_cartoon.sobreposicao.janela import Traducoes, desenhar_na_imagem

    QApplication.instance() or QApplication([])
    janela = Traducoes(QRect(0, 0, 200, 200))
    janela.mostrar(Quadro([REMENDO], [Caixa(300, 300, 380, 380)]), 400)  # a captura tem o dobro da resolução da janela
    assert janela.isVisible()
    assert janela.mask().contains(QPoint(75, 62))
    assert not janela.mask().contains(QPoint(20, 20))
    assert janela.mask().contains(QPoint(151, 170))  # a marca é só um contorno
    assert not janela.mask().contains(QPoint(170, 170))
    janela.mostrar(Quadro(), 400)
    assert not janela.isVisible()
    janela.close()

    antes = np.full((400, 400, 3), 90, np.uint8)
    depois = desenhar_na_imagem(antes, [REMENDO])
    assert (depois[95, 95] == 255).all()
    assert (depois[300, 300] == 90).all()
    assert (antes == 90).all()
