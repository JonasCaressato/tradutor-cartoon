from pathlib import Path

import cv2
import numpy as np
import pytest

from tradutor_cartoon.captura import ler_arquivo
from tradutor_cartoon.detector import Detector, _ladrilhos
from tradutor_cartoon.modelos import Caixa

PAGINAS = Path(__file__).parent / "paginas"


@pytest.fixture(scope="module")
def detector():
    return Detector()


def site(arquivo):
    """Uma página de quadrinhos no meio de um site, com menu e anúncio."""
    pagina = ler_arquivo(PAGINAS / arquivo)
    altura, largura = pagina.shape[:2]
    tela = np.full((altura + 160, largura + 800, 3), 245, np.uint8)
    tela[160:, 400 : 400 + largura] = pagina

    def escrever(texto, x, y):
        cv2.putText(tela, texto, (x, y), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (30, 30, 30), 2)

    escrever("Home   Popular   New releases   Login", 20, 40)
    for x in (30, largura + 440):
        cv2.rectangle(tela, (x, 220), (x + 320, 340), (255, 255, 255), -1)
        cv2.rectangle(tela, (x, 220), (x + 320, 340), (190, 190, 190), 1)
        escrever("Subscribe today and", x + 20, 260)
        escrever("read without ads!", x + 20, 300)
    return tela, Caixa(400, 160, 400 + largura, altura + 160)


@pytest.mark.parametrize("arquivo", ["ja.png", "ko.png", "en.png"])
def test_na_tela_acha_so_os_quadrinhos(detector, arquivo):
    sozinha = detector.detectar(ler_arquivo(PAGINAS / arquivo))
    tela, lugar = site(arquivo)
    falas, arte = detector.detectar_na_tela(tela)
    assert len(falas) == len(sozinha) == 5
    assert all(fala.balao for fala in falas)
    assert all(fala.texto.fracao_em(lugar) == 1 for fala in falas)
    assert arte


def test_tela_sem_quadrinhos(detector):
    tela, lugar = site("ja.png")
    tela[lugar.y1 :, lugar.x1 : lugar.x2] = 245
    assert detector.detectar_na_tela(tela) == ([], [])


@pytest.mark.parametrize("tamanho", [(500, 300), (800, 12000), (3000, 900)])
def test_ladrilhos_cobrem_tudo(tamanho):
    area = Caixa(10, 20, 10 + tamanho[0], 20 + tamanho[1])
    coberto = np.zeros((area.y2, area.x2), bool)
    for c in _ladrilhos(area):
        coberto[c.y1 : c.y2, c.x1 : c.x2] = True
    assert coberto[area.y1 :, area.x1 :].all() and coberto.sum() == tamanho[0] * tamanho[1]
