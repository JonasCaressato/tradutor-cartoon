import os
import time

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from tradutor_cartoon.modelos import Balao, Caixa, Linha, Pagina
from tradutor_cartoon.sobreposicao.controle import ESPERA_MAXIMA, Controle
from tradutor_cartoon.sobreposicao.remendos import (
    LETRA_MINIMA,
    Remendo,
    criar_remendos,
    descartar_cortados,
)
from tradutor_cartoon.tradutor import ErroDeTraducao

RNG = np.random.default_rng(0)
PAGINA = RNG.integers(0, 255, (1200, 400, 3), dtype=np.uint8)
REMENDO = Remendo(
    "OI", 20, (255, 255, 255), (0, 0, 0),
    Caixa(100, 100, 200, 150), Caixa(90, 90, 210, 160), Caixa(70, 70, 230, 180),
)


class Mundo:
    """Tela simulada: a página, a posição da rolagem e os remendos por cima."""

    def __init__(self, processar=None):
        self.rolagem = 0
        self.tempo = 0.0
        self.lidas = []
        self.pagina = PAGINA.copy()
        self.resposta = processar or (lambda imagem, publicar: [REMENDO])
        self.controle = Controle(self.capturar, self.processar, lambda: self.tempo)

    def limpa(self):
        return self.pagina[self.rolagem : self.rolagem + 400].copy()

    def capturar(self):
        tela = self.limpa()
        for r in self.controle.visiveis:
            for c in (r.apagar, r.escrever):
                tela[c.y1 : c.y2, c.x1 : c.x2] = 7  # o que a sobreposição desenhou
        return tela

    def processar(self, imagem, publicar):
        self.lidas.append(imagem.copy())
        return self.resposta(imagem, publicar)

    def avancar(self, vezes=1):
        for _ in range(vezes):
            self.tempo += 0.4
            visiveis = self.controle.avancar()
            limite = time.time() + 2
            while self.controle.trabalhando and self.controle._prontos.empty():
                assert time.time() < limite
                time.sleep(0.001)
        return visiveis


def test_le_quando_a_tela_para_e_mostra():
    mundo = Mundo()
    assert mundo.avancar() == []
    assert mundo.lidas == []
    assert mundo.avancar(2) == [REMENDO]
    mundo.avancar(10)
    assert len(mundo.lidas) == 1  # parada, a tela não é relida


def test_rolar_esconde_e_le_de_novo():
    mundo = Mundo()
    mundo.avancar(3)
    mundo.rolagem = 200
    assert mundo.avancar() == []
    assert mundo.avancar(3) == [REMENDO]
    assert len(mundo.lidas) == 2


def test_nunca_le_a_propria_traducao():
    mundo = Mundo()
    mundo.avancar(3)
    mundo.pagina[300:400] = 0  # algo mudou longe da tradução
    assert mundo.avancar() == [REMENDO]  # continua visível durante a nova leitura
    mundo.avancar(3)
    assert len(mundo.lidas) == 2
    assert np.array_equal(mundo.lidas[1], mundo.limpa())


def test_resultado_atrasado_nao_aparece_fora_do_lugar():
    def rolar_durante(imagem, publicar):
        if len(mundo.lidas) == 1:
            mundo.rolagem = 300
        return [REMENDO]

    mundo = Mundo(rolar_durante)
    mundo.avancar(2)
    assert mundo.avancar() == []
    assert mundo.avancar(4) == [REMENDO]
    assert np.array_equal(mundo.lidas[-1], mundo.limpa())


def test_anuncio_animado_nao_impede_a_leitura():
    mundo = Mundo()
    for _ in range(int(ESPERA_MAXIMA / 0.4) + 3):
        mundo.pagina[300:400] = RNG.integers(0, 255)
        visiveis = mundo.avancar()
    assert visiveis == [REMENDO]


def test_falha_na_traducao_mantem_o_que_ja_estava_pronto():
    def falhar(imagem, publicar):
        publicar([REMENDO])
        raise ErroDeTraducao("sem conexão")

    mundo = Mundo(falhar)
    assert mundo.avancar(3) == [REMENDO]
    assert mundo.controle.erro == "sem conexão"
    assert not mundo.controle.pausado


def test_erro_definitivo_pausa_e_continuar_tenta_de_novo():
    def falhar(imagem, publicar):
        raise ErroDeTraducao("falta o modelo", definitivo=True)

    mundo = Mundo(falhar)
    mundo.avancar(6)
    assert mundo.controle.pausado
    assert mundo.controle.erro == "falta o modelo"
    assert len(mundo.lidas) == 1
    mundo.resposta = lambda imagem, publicar: [REMENDO]
    mundo.controle.continuar()
    assert mundo.avancar(3) == [REMENDO]


def test_pausar_esconde():
    mundo = Mundo()
    mundo.avancar(3)
    mundo.controle.pausar()
    assert mundo.avancar(3) == []
    assert len(mundo.lidas) == 1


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
    pagina = Pagina(400, 400, baloes=[balao("ola mundo", Caixa(150, 280, 250, 310), caixa)])
    [remendo] = criar_remendos(imagem, pagina, medir)
    assert remendo.fundo == (10, 20, 60)
    assert remendo.cor == (255, 255, 255)
    e = remendo.escrever
    assert caixa.x1 < e.x1 and caixa.y1 < e.y1 and e.x2 < caixa.x2 and e.y2 < caixa.y2


def test_texto_longo_diminui_a_letra_e_nao_sai_da_imagem(imagem):
    pagina = Pagina(400, 400, baloes=[balao("palavra " * 12, Caixa(0, 0, 60, 60))])
    [remendo] = criar_remendos(imagem, pagina, medir)
    assert remendo.tamanho_letra == LETRA_MINIMA
    assert remendo.escrever.x1 >= 0 and remendo.escrever.y1 >= 0
    assert remendo.escrever.x2 <= 400 and remendo.escrever.y2 <= 400


def test_sem_traducao_nao_cobre_o_original(imagem):
    caixa = Caixa(10, 10, 60, 30)
    pagina = Pagina(400, 400, baloes=[balao(None, caixa), balao("NO", caixa, texto="NO")])
    assert criar_remendos(imagem, pagina, medir) == []


def test_fala_cortada_pela_borda_e_ignorada():
    inteira = balao("a", Caixa(10, 10, 60, 30))
    pagina = Pagina(400, 400, baloes=[inteira, balao("b", Caixa(100, 0, 150, 20))])
    descartar_cortados(pagina)
    assert pagina.baloes == [inteira]


def test_janela_recorta_so_os_remendos():
    from PySide6.QtCore import QPoint, QRect
    from PySide6.QtWidgets import QApplication

    from tradutor_cartoon.sobreposicao.janela import Traducoes, desenhar_na_imagem

    QApplication.instance() or QApplication([])
    janela = Traducoes(QRect(0, 0, 200, 200))
    janela.mostrar([REMENDO], 400)  # a captura tem o dobro da resolução da janela
    assert janela.isVisible()
    assert janela.mask().contains(QPoint(75, 62))
    assert not janela.mask().contains(QPoint(20, 20))
    janela.mostrar([], 400)
    assert not janela.isVisible()
    janela.close()

    antes = np.full((400, 400, 3), 90, np.uint8)
    depois = desenhar_na_imagem(antes, [REMENDO])
    assert (depois[95, 95] == 255).all()
    assert (depois[300, 300] == 90).all()
    assert (antes == 90).all()
