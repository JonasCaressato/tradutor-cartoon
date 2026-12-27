import cv2
import numpy as np

from tradutor_cartoon.baloes import agrupar, ordenar_baloes
from tradutor_cartoon.leitor import juntar_texto
from tradutor_cartoon.modelos import Balao, Caixa, Linha


def linha(texto, x1, y1, x2, y2):
    return Linha(Caixa(x1, y1, x2, y2), texto, 1.0)


def pagina_com_baloes(*caixas):
    imagem = np.full((600, 800, 3), 180, np.uint8)
    for x1, y1, x2, y2 in caixas:
        cv2.rectangle(imagem, (x1, y1), (x2, y2), (255, 255, 255), -1)
        cv2.rectangle(imagem, (x1, y1), (x2, y2), (0, 0, 0), 3)
    return imagem


def test_contorno_separa_textos_proximos():
    imagem = pagina_com_baloes((50, 50, 250, 150), (256, 50, 450, 150))
    baloes = agrupar(imagem, [linha("A", 90, 80, 238, 110), linha("B", 268, 80, 400, 110)])
    assert len(baloes) == 2
    assert all(balao.tem_contorno for balao in baloes)


def test_linhas_do_mesmo_balao_ficam_juntas_e_em_ordem():
    imagem = pagina_com_baloes((50, 50, 350, 250))
    baloes = agrupar(imagem, [linha("SEGUNDA", 100, 140, 300, 170), linha("PRIMEIRA", 100, 100, 300, 130)])
    assert len(baloes) == 1
    assert [item.texto for item in baloes[0].linhas] == ["PRIMEIRA", "SEGUNDA"]
    assert baloes[0].caixa.largura > 280


def test_colunas_verticais_vao_da_direita_para_a_esquerda():
    imagem = pagina_com_baloes((50, 50, 350, 350))
    baloes = agrupar(imagem, [linha("ありがとう", 150, 100, 180, 250), linha("今日は本当に", 190, 100, 220, 280)])
    assert baloes[0].vertical
    assert juntar_texto(baloes[0].linhas) == "今日は本当にありがとう"


def test_texto_sem_balao_nao_tem_contorno():
    imagem = np.full((600, 800, 3), 255, np.uint8)
    baloes = agrupar(imagem, [linha("SOLTO", 100, 100, 200, 130)])
    assert not baloes[0].tem_contorno
    assert baloes[0].caixa == baloes[0].caixa_texto


def test_captura_de_um_unico_balao_ainda_tem_contorno():
    imagem = pagina_com_baloes((20, 20, 780, 580))
    baloes = agrupar(imagem, [linha("OI", 300, 250, 500, 300)])
    assert baloes[0].tem_contorno


def test_texto_encostado_na_borda_da_imagem():
    imagem = np.full((100, 100, 3), 255, np.uint8)
    assert len(agrupar(imagem, [linha("X", 0, 0, 100, 100)])) == 1


def test_ordem_dos_baloes_segue_o_sentido():
    esquerda = Balao([linha("E", 0, 0, 50, 50)], Caixa(0, 0, 50, 50))
    direita = Balao([linha("D", 100, 10, 150, 60)], Caixa(100, 10, 150, 60))
    baixo = Balao([linha("B", 100, 200, 150, 250)], Caixa(100, 200, 150, 250))
    todos = [baixo, esquerda, direita]
    assert ordenar_baloes(todos, True) == [direita, esquerda, baixo]
    assert ordenar_baloes(todos, False) == [esquerda, direita, baixo]


def test_juntar_texto():
    a, b = (0, 0, 10, 10), (0, 20, 10, 30)
    assert juntar_texto([linha("RIGHT", *a), linha("NOW!", *b)]) == "RIGHT NOW!"
    assert juntar_texto([linha("SOME-", *a), linha("THING", *b)]) == "SOMETHING"
    assert juntar_texto([linha("어디", *a), linha("가?", *b)]) == "어디 가?"
