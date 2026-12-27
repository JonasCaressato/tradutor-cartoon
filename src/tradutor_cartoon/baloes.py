"""Define a ordem de leitura das linhas e dos balões."""

from __future__ import annotations

from collections.abc import Callable

from .modelos import Balao, Caixa, Linha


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


def ordenar_baloes(
    baloes: list[Balao],
    direita_para_esquerda: bool,
    caixa: Callable[[Balao], Caixa] = lambda balao: balao.caixa,
) -> list[Balao]:
    """Ordem aproximada: faixas de cima para baixo e, em cada uma, no sentido dado."""
    faixas = _em_faixas(baloes, lambda b: caixa(b).y1, lambda b: caixa(b).y2)
    return [
        balao
        for faixa in faixas
        for balao in sorted(
            faixa, key=lambda b: caixa(b).centro[0], reverse=direita_para_esquerda
        )
    ]
