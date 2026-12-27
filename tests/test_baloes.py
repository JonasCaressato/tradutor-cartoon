from tradutor_cartoon.baloes import ordenar_baloes, ordenar_linhas
from tradutor_cartoon.leitor import juntar_texto
from tradutor_cartoon.modelos import Balao, Caixa, Linha


def linha(texto, x1, y1, x2, y2):
    return Linha(Caixa(x1, y1, x2, y2), texto, 1.0)


def test_colunas_verticais_vao_da_direita_para_a_esquerda():
    esquerda, direita = linha("なにを", 100, 100, 130, 200), linha("どこへ", 140, 100, 170, 200)
    assert ordenar_linhas([esquerda, direita], vertical=True) == [direita, esquerda]


def test_linhas_horizontais_vao_de_cima_para_baixo():
    a, b, c = linha("UM", 10, 10, 50, 30), linha("DOIS", 60, 12, 99, 32), linha("TRES", 5, 40, 90, 60)
    assert ordenar_linhas([c, b, a], vertical=False) == [a, b, c]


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
