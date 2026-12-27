"""Identifica o idioma pelo alfabeto e, no alfabeto latino, por estatística.

Falas de quadrinho são curtas ("NO!", "絶対") e muitas vezes ambíguas sozinhas;
nesses casos vale o idioma do restante da página.
"""

from __future__ import annotations

from functools import lru_cache

from .ocr import tem_hangul

INDEFINIDO = "und"

NOMES = {
    "ja": "japonês",
    "ko": "coreano",
    "zh": "chinês",
    "zh-Hans": "chinês simplificado",
    "zh-Hant": "chinês tradicional",
    "en": "inglês",
    "pt": "português",
    "es": "espanhol",
    "fr": "francês",
    "it": "italiano",
    "de": "alemão",
    "id": "indonésio",
    "vi": "vietnamita",
    "pl": "polonês",
    "tr": "turco",
    INDEFINIDO: "indefinido",
}
LATINOS = ["en", "pt", "es", "fr", "it", "de", "id", "vi", "pl", "tr"]

# Caracteres frequentes que só existem em uma das duas escritas chinesas.
SIMPLIFICADOS = set("这们说为什么个没时间过还进远边让给谁请谢对开关见现觉认识话语问题样从来会国学长东车马鸟鱼飞杀战斗伤爱欢乐儿头发吗呢")
TRADICIONAIS = set("這們說為什麼個沒時間過還進遠邊讓給誰請謝對開關見現覺認識話語問題樣從來會國學長東車馬鳥魚飛殺戰鬥傷愛歡樂兒頭發嗎呢")
_COMUNS = SIMPLIFICADOS & TRADICIONAIS
SIMPLIFICADOS -= _COMUNS
TRADICIONAIS -= _COMUNS

LETRAS_SUFICIENTES = 12
CERTEZA_SUFICIENTE = 0.8


def _eh_kana(letra: str) -> bool:
    return "ぁ" <= letra <= "ゖ" or "ァ" <= letra <= "ヺ"


def _eh_han(letra: str) -> bool:
    return "\u3400" <= letra <= "\u4dbf" or "\u4e00" <= letra <= "\u9fff"


@lru_cache(maxsize=1)
def _identificador():
    from py3langid.langid import MODEL_FILE, LanguageIdentifier

    identificador = LanguageIdentifier.from_model_file(MODEL_FILE, norm_probs=True)
    identificador.set_languages(LATINOS)
    return identificador


def _latino(texto: str) -> tuple[str, float]:
    idioma, certeza = _identificador().classify(texto.lower())
    return idioma, float(certeza)


def _chines(texto: str) -> str:
    simplificados = sum(letra in SIMPLIFICADOS for letra in texto)
    tradicionais = sum(letra in TRADICIONAIS for letra in texto)
    if simplificados == tradicionais:
        return "zh"
    return "zh-Hans" if simplificados > tradicionais else "zh-Hant"


def identificar_pagina(textos: list[str]) -> str:
    """Idioma predominante no conjunto de falas."""
    tudo = " ".join(textos)
    kana = sum(map(_eh_kana, tudo))
    han = sum(map(_eh_han, tudo))
    hangul = sum(map(tem_hangul, tudo))
    latinas = sum(letra.isalpha() for letra in tudo) - kana - han - hangul
    if kana + han + hangul + latinas == 0:
        return INDEFINIDO
    # Uma palavra latina gasta várias letras; um ideograma já é quase uma palavra.
    if latinas > 3 * (kana + han + hangul):
        return _latino(tudo)[0]
    if hangul >= kana + han:
        return "ko"
    # Todo texto japonês mistura kana; chinês não tem nenhum.
    return "ja" if kana >= 0.1 * (kana + han) else _chines(tudo)


def identificar(texto: str, idioma_pagina: str = INDEFINIDO) -> str:
    """Idioma de uma fala, usando o da página para desempatar."""
    letras = [letra for letra in texto if letra.isalpha()]
    if not letras:
        return idioma_pagina
    if any(map(tem_hangul, letras)):
        return "ko"
    if any(map(_eh_kana, letras)):
        return "ja"
    if any(map(_eh_han, letras)):
        if idioma_pagina == "ja" or idioma_pagina.startswith("zh"):
            return idioma_pagina
        return _chines(texto)
    idioma, certeza = _latino(texto)
    if idioma_pagina in LATINOS and (
        len(letras) < LETRAS_SUFICIENTES or certeza < CERTEZA_SUFICIENTE
    ):
        return idioma_pagina
    return idioma
