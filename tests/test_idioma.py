import pytest

from tradutor_cartoon.idioma import identificar, identificar_pagina


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("今日は本当にありがとう", "ja"),
        ("오늘 정말 고마웠어", "ko"),
        ("我们快走吧", "zh-Hans"),
        ("我們快走吧", "zh-Hant"),
        ("WHAT ARE YOU DOING HERE?", "en"),
        ("O QUE VOCÊ ESTÁ FAZENDO AQUI?", "pt"),
        ("¿QUÉ ESTÁS HACIENDO AQUÍ?", "es"),
        ("QU'EST-CE QUE TU FAIS ICI ?", "fr"),
        ("...!?", "und"),
    ],
)
def test_fala_isolada(texto, esperado):
    assert identificar(texto) == esperado
    assert identificar_pagina([texto]) == esperado


def test_ideogramas_seguem_a_pagina_japonesa():
    pagina = identificar_pagina(["どこへ行くの？", "絶対許可"])
    assert pagina == "ja"
    assert identificar("絶対許可", pagina) == "ja"


def test_fala_curta_segue_a_pagina():
    assert identificar("NO!", "es") == "es"
    assert identificar("NO!", "en") == "en"


def test_pagina_traduzida_com_onomatopeia_original():
    pagina = identificar_pagina(["WE HAVE TO GO RIGHT NOW!", "ドン", "I KNOW THAT"])
    assert pagina == "en"
    assert identificar("ドン", pagina) == "ja"


def test_pagina_vazia():
    assert identificar_pagina([]) == "und"
