"""Mede quanto a página rolou entre duas capturas."""

from __future__ import annotations

import cv2
import numpy as np

_COLUNAS = 64
_REDUCAO = 4  # da busca grosseira, na vertical
_ALCANCE = 0.8  # da altura; rolagem maior que isso entre capturas não é reconhecida
_IGUAL = 12  # diferença de cinza ainda considerada igual
SEMELHANCA_MINIMA = 0.6


def _reduzir(imagem: np.ndarray, tampado: np.ndarray | None):
    altura = len(imagem)
    cinza = cv2.cvtColor(imagem, cv2.COLOR_BGR2GRAY)
    cinza = cv2.resize(cinza, (_COLUNAS, altura), interpolation=cv2.INTER_AREA).astype(np.float32)
    if tampado is None:
        return cinza, np.ones_like(cinza)
    # Nearest perderia remendos estreitos; a média acusa qualquer pixel tampado.
    coberto = cv2.resize(tampado.astype(np.float32), (_COLUNAS, altura), interpolation=cv2.INTER_AREA)
    return cinza, (coberto == 0).astype(np.float32)


def _com_textura(cinza: np.ndarray) -> np.ndarray:
    """Onde há variação vertical: área lisa combina com qualquer deslocamento."""
    return np.abs(np.gradient(cinza, axis=0)) > 1.5


def _semelhanca(a, b, textura_a, textura_b, valido, d: int) -> tuple[float, float]:
    """Fração da página que coincide se ela andou `d` linhas, e a diferença que resta."""
    n = len(a) - abs(d)
    de, para = max(0, -d), max(0, d)
    pesos = (textura_a[de : de + n] | textura_b[para : para + n]) * valido[para : para + n]
    total = float(pesos.sum())
    if total < 0.01 * pesos.size:
        return 0.0, float(_IGUAL)
    diferenca = np.minimum(np.abs(a[de : de + n] - b[para : para + n]), _IGUAL)
    iguais = float(((diferenca < _IGUAL) * pesos).sum()) / total
    return iguais, float((diferenca * pesos).sum()) / total


def medir_rolagem(
    antes: np.ndarray, agora: np.ndarray, tampado: np.ndarray | None = None
) -> int | None:
    """Deslocamento vertical do conteúdo, em pixels (negativo ao descer a página).

    `tampado` marca os pixels de `agora` que não são da página. Devolve None quando as
    imagens não têm relação, como em uma troca de página.
    """
    if antes.shape != agora.shape:
        return None
    a, _ = _reduzir(antes, None)
    b, valido = _reduzir(agora, tampado)
    if float((np.abs(a - b) * valido).max()) < 4:
        return 0

    altura = len(a)
    linhas = altura // _REDUCAO
    a2, b2, v2 = (
        cv2.resize(x, (_COLUNAS, linhas), interpolation=cv2.INTER_AREA) for x in (a, b, valido)
    )
    texturas = _com_textura(a2), _com_textura(b2)
    alcance = int(_ALCANCE * linhas)
    notas = {
        d: _semelhanca(a2, b2, *texturas, v2, d)[0] for d in range(-alcance, alcance + 1)
    }
    candidatos = {0}
    for d in sorted(notas, key=notas.get, reverse=True)[:4]:
        centro = round(d * altura / linhas)
        candidatos.update(range(centro - _REDUCAO, centro + _REDUCAO + 1))
    texturas = _com_textura(a), _com_textura(b)
    finas = {d: _semelhanca(a, b, *texturas, valido, d) for d in candidatos}
    maior = max(iguais for iguais, _ in finas.values())
    if maior < SEMELHANCA_MINIMA:
        return None
    # Linhas vizinhas de um desenho suave quase coincidem: decide a menor diferença. Em
    # empate, o menor movimento, porque padrões repetidos combinam em vários lugares.
    empatados = [d for d, (iguais, _) in finas.items() if iguais >= maior - 0.03]
    return min(empatados, key=lambda d: (round(finas[d][1], 1), abs(d)))
