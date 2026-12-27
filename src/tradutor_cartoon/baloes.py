"""Agrupa as linhas de texto em balões e define a ordem de leitura."""

from __future__ import annotations

from collections import Counter

import cv2
import numpy as np

from .modelos import Balao, Caixa, Linha

AREA_MAXIMA_BALAO = 0.35  # fração da imagem; acima disso é fundo de página


class _Regioes:
    """Áreas lisas da imagem, separadas por traços: o interior de cada balão é uma."""

    def __init__(self, imagem: np.ndarray):
        cinza = cv2.cvtColor(imagem, cv2.COLOR_BGR2GRAY)
        bordas = cv2.dilate(cv2.Canny(cinza, 60, 160), np.ones((3, 3), np.uint8))
        _, self._rotulos, self._dados, _ = cv2.connectedComponentsWithStats(
            (bordas == 0).astype(np.uint8), connectivity=4
        )

    def em_volta_de(self, linha: Linha) -> int:
        """Rótulo da área que cerca a linha, ou 0 se não houver uma dominante."""
        altura, largura = self._rotulos.shape
        folga = max(2, linha.tamanho_letra // 8)
        c = linha.caixa
        x1, x2 = max(0, c.x1 - folga), min(largura - 1, c.x2 + folga)
        y1, y2 = max(0, c.y1 - folga), min(altura - 1, c.y2 + folga)
        r = self._rotulos
        contorno = np.concatenate(
            [r[y1, x1:x2], r[y2, x1:x2], r[y1:y2, x1], r[y1:y2, x2]]
        )
        if contorno.size == 0:
            return 0
        contagem = np.bincount(contorno)
        contagem[0] = 0
        rotulo = int(contagem.argmax())
        return rotulo if contagem[rotulo] >= 0.4 * contorno.size else 0

    def caixa_do_balao(self, rotulo: int) -> Caixa | None:
        """Caixa da área, se ela parecer um balão e não o fundo da página."""
        if rotulo == 0:
            return None
        x, y, largura, altura, area = (int(v) for v in self._dados[rotulo])
        if largura * altura > AREA_MAXIMA_BALAO * self._rotulos.size:
            # Grande demais, a não ser que a captura seja só do balão: aí ele
            # aparece fechado, sem tocar a borda, e quase todo liso.
            altura_total, largura_total = self._rotulos.shape
            toca_borda = (
                x == 0 or y == 0 or x + largura == largura_total or y + altura == altura_total
            )
            if toca_borda or area < 0.6 * largura * altura:
                return None
        return Caixa(x, y, x + largura, y + altura)


def _mesma_fala(a: Linha, b: Linha, area_a: int, area_b: int) -> bool:
    if area_a != area_b:
        return False
    menor, maior = sorted((a.tamanho_letra, b.tamanho_letra))
    if maior > 2 * menor:
        return False
    # Fora de uma área lisa (texto sobre arte), exige linhas mais próximas.
    limite = 1.2 if area_a else 0.6
    return a.caixa.distancia(b.caixa) <= limite * menor


def agrupar(imagem: np.ndarray, linhas: list[Linha]) -> list[Balao]:
    """Junta as linhas próximas que estão dentro do mesmo contorno."""
    if not linhas:
        return []
    regioes = _Regioes(imagem)
    areas = [regioes.em_volta_de(linha) for linha in linhas]

    pai = list(range(len(linhas)))

    def raiz(i: int) -> int:
        while pai[i] != i:
            i = pai[i]
        return i

    for i in range(len(linhas)):
        for j in range(i):
            if _mesma_fala(linhas[i], linhas[j], areas[i], areas[j]):
                pai[raiz(i)] = raiz(j)

    grupos: dict[int, list[int]] = {}
    for i in range(len(linhas)):
        grupos.setdefault(raiz(i), []).append(i)

    # Balões colados dividem a mesma área: aí o contorno não serve para nenhum.
    usos = Counter(areas[membros[0]] for membros in grupos.values())
    baloes = []
    for membros in grupos.values():
        area = areas[membros[0]]
        balao = Balao([linhas[i] for i in membros], linhas[membros[0]].caixa)
        balao.linhas = ordenar_linhas(balao.linhas, balao.vertical)
        contorno = regioes.caixa_do_balao(area) if usos[area] == 1 else None
        balao.tem_contorno = contorno is not None
        balao.caixa = balao.caixa_texto.unir(contorno) if contorno else balao.caixa_texto
        baloes.append(balao)
    return baloes


def _em_faixas(itens: list, inicio, fim) -> list[list]:
    """Separa itens em faixas: dois ficam juntos se um contém o centro do outro."""
    faixas: list[list] = []
    for item in sorted(itens, key=lambda i: inicio(i) + fim(i)):
        centro = (inicio(item) + fim(item)) / 2
        if faixas:
            ancora = faixas[-1][0]
            centro_ancora = (inicio(ancora) + fim(ancora)) / 2
            if centro <= fim(ancora) or centro_ancora >= inicio(item):
                faixas[-1].append(item)
                continue
        faixas.append([item])
    return faixas


def ordenar_linhas(linhas: list[Linha], vertical: bool) -> list[Linha]:
    if vertical:  # colunas da direita para a esquerda, cada uma de cima para baixo
        colunas = _em_faixas(linhas, lambda i: i.caixa.x1, lambda i: i.caixa.x2)
        return [i for col in reversed(colunas) for i in sorted(col, key=lambda i: i.caixa.y1)]
    faixas = _em_faixas(linhas, lambda i: i.caixa.y1, lambda i: i.caixa.y2)
    return [i for faixa in faixas for i in sorted(faixa, key=lambda i: i.caixa.x1)]


def ordenar_baloes(baloes: list[Balao], direita_para_esquerda: bool) -> list[Balao]:
    """Ordem aproximada: faixas de cima para baixo e, em cada uma, no sentido dado."""
    faixas = _em_faixas(baloes, lambda b: b.caixa.y1, lambda b: b.caixa.y2)
    return [
        balao
        for faixa in faixas
        for balao in sorted(
            faixa, key=lambda b: b.caixa.centro[0], reverse=direita_para_esquerda
        )
    ]
