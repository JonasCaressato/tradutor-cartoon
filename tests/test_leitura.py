"""Leitura de ponta a ponta, com o OCR de verdade."""

from pathlib import Path

import numpy as np
import pytest

from tradutor_cartoon.captura import ErroDeCaptura, ler_arquivo, mudou
from tradutor_cartoon.leitor import Leitor
from tradutor_cartoon.ocr import MotorRapidOCR

PAGINAS = Path(__file__).parent / "paginas"


@pytest.fixture(scope="module")
def leitor():
    return Leitor(MotorRapidOCR(coreano=False))


@pytest.mark.parametrize(
    ("arquivo", "idioma", "falas"),
    [
        ("ja", "ja", ["今日は本当にありがとう", "どこへ行くの？", "待ってくれまだ話が終わっていない", "絶対許可", "助けて！"]),
        ("zh", "zh-Hans", ["我们快走吧！", "你到底是谁？为什么在这里", None, "这个世界已经没有希望了", "等等我！"]),
        ("en", "en", ["WE HAVE TO GO RIGHT NOW!", "WHAT ARE YOU DOING HERE?", "NO!", "I NEVER THOUGHT IT WOULD END LIKE THIS", "THANK YOU"]),
        ("es", "es", [None, "¿QUÉ ESTÁS HACIENDO AQUÍ?", None, "NUNCA PENSÉ QUE TERMINARÍA ASÍ", "GRACIAS, AMIGO"]),
    ],
)
def test_pagina(leitor, arquivo, idioma, falas):
    """None marca falas em que o OCR erra só a pontuação ("¡", "…")."""
    pagina = leitor.ler(ler_arquivo(PAGINAS / f"{arquivo}.png"))
    assert pagina.idioma == idioma
    assert {balao.idioma for balao in pagina.baloes} == {idioma}
    assert all(balao.tem_contorno for balao in pagina.baloes)
    assert len(pagina.baloes) == len(falas)
    for balao, fala in zip(pagina.baloes, falas):
        assert fala is None or balao.texto == fala


def test_pagina_coreana():
    motor = MotorRapidOCR()
    if not motor._carregar_coreano():
        pytest.skip("modelo coreano não pôde ser baixado")
    pagina = Leitor(motor).ler(ler_arquivo(PAGINAS / "ko.png"))
    assert pagina.idioma == "ko"
    assert [balao.texto.replace(" ", "") for balao in pagina.baloes] == [
        "어디가는거야?",
        "오늘정말고마웠어",
        "안돼!",
        "잠깐만기다려아직안끝났어",
        "도와줘!",
    ]


def test_imagem_sem_texto(leitor):
    pagina = leitor.ler(np.full((300, 300, 3), 255, np.uint8))
    assert pagina.baloes == []
    assert pagina.idioma == "und"


def test_arquivo_invalido(tmp_path):
    (tmp_path / "vazio.png").write_bytes(b"")
    with pytest.raises(ErroDeCaptura):
        ler_arquivo(tmp_path / "vazio.png")
    with pytest.raises(ErroDeCaptura):
        ler_arquivo(tmp_path / "nao_existe.png")


def test_mudou():
    a = np.zeros((100, 100, 3), np.uint8)
    b = a.copy()
    b[:20, :20] = 255
    assert mudou(None, a)
    assert not mudou(a, a.copy())
    assert mudou(a, b)
