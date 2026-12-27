"""Encontra balões e textos de quadrinhos em qualquer parte da tela.

Usa o RT-DETR-v2 treinado em mangá, webtoon, manhua e quadrinhos ocidentais por
ogkalu (Apache 2.0): https://huggingface.co/ogkalu/comic-text-and-bubble-detector

O modelo também marca textos do navegador e do site. Para descartá-los, procura-se
primeiro onde está a arte: interface é feita de áreas lisas; desenho, não.
"""

from __future__ import annotations

import hashlib
import os
import sys
import urllib.request
from pathlib import Path

import cv2
import numpy as np

from .modelos import Caixa, Fala

_ARQUIVO = "detector-v4-s_int8.onnx"
_SHA256 = "5fe9e4f576e49d4e7e8b0e029d6d3cdc252abd4694113e1cae120e62c931ea79"
_URL = (
    "https://huggingface.co/ogkalu/comic-text-and-bubble-detector/resolve/"
    f"16e8a622f91fabc6b5b65c96d32d1183f8843546/{_ARQUIVO}"
)
_LADO = 640  # entrada do modelo
_BALAO = 0  # as outras classes são texto em balão e texto solto

NOTA_MINIMA = 0.35
BLOCO = 16  # pixels; granularidade da busca pela arte
ARTE_MINIMA = 160  # pixels; menor lado de um desenho que interessa
PERTO_DA_ARTE = 0.25  # da altura da tela


class ErroDeDeteccao(Exception):
    pass


def _pasta_de_modelos() -> Path:
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local"
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Caches"
    else:
        base = os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache"
    return Path(base) / "tradutor-cartoon"


def obter_modelo() -> bytes:
    """Lê o modelo do disco; na primeira vez, baixa (11 MB) e confere o conteúdo."""
    caminho = _pasta_de_modelos() / _ARQUIVO
    if caminho.exists():
        dados = caminho.read_bytes()
        if hashlib.sha256(dados).hexdigest() == _SHA256:
            return dados
    try:
        with urllib.request.urlopen(_URL, timeout=60) as resposta:
            dados = resposta.read()
    except OSError as erro:
        raise ErroDeDeteccao(f"não consegui baixar o detector de balões: {erro}") from erro
    if hashlib.sha256(dados).hexdigest() != _SHA256:
        raise ErroDeDeteccao("o detector de balões baixado está corrompido")
    caminho.parent.mkdir(parents=True, exist_ok=True)
    provisorio = caminho.with_suffix(f".{os.getpid()}")
    provisorio.write_bytes(dados)
    provisorio.replace(caminho)
    return dados


def _sem_repetidas(achados: list[tuple[Caixa, float]]) -> list[tuple[Caixa, float]]:
    """Fica com a melhor de cada grupo de caixas sobrepostas."""
    unicas: list[tuple[Caixa, float]] = []
    for caixa, nota in sorted(achados, key=lambda item: -item[1]):
        if all(max(caixa.fracao_em(o), o.fracao_em(caixa)) < 0.6 for o, _ in unicas):
            unicas.append((caixa, nota))
    return unicas


def _ladrilhos(area: Caixa) -> list[Caixa]:
    """Divide a área em pedaços quase quadrados, com sobreposição."""

    def cortes(inicio: int, fim: int, lado: int) -> list[tuple[int, int]]:
        total = fim - inicio
        if total <= 1.35 * lado:
            return [(inicio, fim)]
        quantos = int(np.ceil((total - 0.25 * lado) / (0.75 * lado)))
        passos = np.linspace(inicio, fim - lado, quantos)
        return [(int(p), int(p) + lado) for p in passos]

    lado = max(_LADO, min(area.largura, area.altura))
    return [
        Caixa(x1, y1, x2, y2)
        for y1, y2 in cortes(area.y1, area.y2, lado)
        for x1, x2 in cortes(area.x1, area.x2, lado)
    ]


def _aparar(mapa: np.ndarray) -> tuple[int, int, int, int]:
    """Tira das pontas as linhas e colunas quase vazias (x1, y1, x2, y2)."""
    colunas = np.flatnonzero(mapa.mean(axis=0) > 0.25)
    linhas = np.flatnonzero(mapa.mean(axis=1) > 0.25)
    if not len(colunas) or not len(linhas):
        return 0, 0, 0, 0
    return colunas[0], linhas[0], colunas[-1] + 1, linhas[-1] + 1


def _completar(regioes: list[Caixa], baloes: list[Caixa]) -> list[Caixa]:
    """Junta às regiões os balões encostados nelas, e une as que passarem a se tocar.

    Só valem balões na mesma coluna: ao lado dela ficam os quadros de menu e anúncio.
    """
    x1, x2 = min(r.x1 for r in regioes), max(r.x2 for r in regioes)
    soltos = [b for b in baloes if b.x1 >= x1 - BLOCO and b.x2 <= x2 + BLOCO]
    mudou = True
    while mudou:
        mudou = False
        for balao in list(soltos):
            for i, regiao in enumerate(regioes):
                if balao.distancia(regiao) <= 2 * BLOCO:
                    regioes[i] = regiao.unir(balao)
                    soltos.remove(balao)
                    mudou = True
                    break
        for i, regiao in enumerate(regioes):
            outra = next((o for o in regioes[i + 1 :] if o.distancia(regiao) <= BLOCO), None)
            if outra:
                regioes.remove(outra)
                regioes[i] = regiao.unir(outra)
                mudou = True
                break
    return regioes


def localizar_arte(
    imagem: np.ndarray, baloes: list[Caixa], textos: list[Caixa]
) -> list[Caixa]:
    """Regiões com desenho. Os textos são ignorados: letras também têm traços."""
    altura, largura = imagem.shape[:2]
    tela = Caixa(0, 0, largura, altura)
    cinza = cv2.cvtColor(imagem, cv2.COLOR_BGR2GRAY)
    tracos = (cv2.Canny(cinza, 40, 120) > 0).astype(np.float32)
    for escrito in baloes + textos:
        c = escrito.ampliar(6, tela)
        tracos[c.y1 : c.y2, c.x1 : c.x2] = 0
    linhas, colunas = max(1, altura // BLOCO), max(1, largura // BLOCO)
    densidade = cv2.resize(tracos, (colunas, linhas), interpolation=cv2.INTER_AREA)
    mapa = (densidade > 0.06).astype(np.uint8)
    # Tira ícones e linhas finas da interface; depois une as partes do desenho.
    vizinhos = cv2.filter2D(mapa, cv2.CV_16S, np.ones((3, 3), np.uint8), borderType=0)
    mapa = ((mapa > 0) & (vizinhos >= 5)).astype(np.uint8)
    unido = cv2.morphologyEx(mapa, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8), borderValue=0)
    quantos, rotulos, dados, _ = cv2.connectedComponentsWithStats(unido, connectivity=4)
    ex, ey = largura / colunas, altura / linhas
    regioes = []
    for rotulo in range(1, quantos):
        x, y, w, h, _ = dados[rotulo]
        x1, y1, x2, y2 = _aparar(rotulos[y : y + h, x : x + w] == rotulo)
        # Um bloco de folga: o desenho não começa exatamente na divisa dos blocos.
        caixa = Caixa(
            int((x + x1) * ex), int((y + y1) * ey), int((x + x2) * ex), int((y + y2) * ey)
        ).ampliar(BLOCO, tela)
        if min(caixa.largura, caixa.altura) >= ARTE_MINIMA:
            regioes.append(caixa)
    if not regioes:
        return []
    # Anúncios e miniaturas são bem mais estreitos que a página.
    principal = max(regioes, key=lambda c: c.largura * c.altura)
    return _completar([c for c in regioes if c.largura >= 0.25 * principal.largura], baloes)


class Detector:
    def __init__(self):
        import onnxruntime

        opcoes = onnxruntime.SessionOptions()
        opcoes.log_severity_level = 3
        # Roda durante a rolagem: deixa processador livre para o navegador.
        opcoes.intra_op_num_threads = max(1, (os.cpu_count() or 2) // 2)
        self._sessao = onnxruntime.InferenceSession(
            obter_modelo(), opcoes, providers=["CPUExecutionProvider"]
        )

    def _inferir(self, imagem: np.ndarray, area: Caixa) -> tuple[list, list]:
        recorte = imagem[area.y1 : area.y2, area.x1 : area.x2]
        entrada = cv2.resize(recorte, (_LADO, _LADO), interpolation=cv2.INTER_AREA)
        entrada = entrada[:, :, ::-1].astype(np.float32).transpose(2, 0, 1)[None] / 255
        tamanho = np.array([[area.largura, area.altura]], np.int64)
        classes, caixas, notas = self._sessao.run(
            ["labels", "boxes", "scores"], {"images": entrada, "orig_target_sizes": tamanho}
        )
        baloes, textos = [], []
        for classe, pontos, nota in zip(classes[0], caixas[0], notas[0]):
            if nota < NOTA_MINIMA:
                continue
            x1, y1, x2, y2 = (int(round(float(v))) for v in pontos)
            caixa = Caixa(
                max(0, x1) + area.x1,
                max(0, y1) + area.y1,
                min(area.largura, x2) + area.x1,
                min(area.altura, y2) + area.y1,
            )
            if caixa.largura >= 8 and caixa.altura >= 8:
                (baloes if classe == _BALAO else textos).append((caixa, float(nota)))
        return baloes, textos

    def detectar(self, imagem: np.ndarray) -> list[Fala]:
        """Falas de uma imagem que só tem quadrinhos."""
        tudo = Caixa(0, 0, imagem.shape[1], imagem.shape[0])
        return self._detectar(imagem, [tudo], *self._inferir(imagem, tudo))

    def detectar_na_tela(
        self, imagem: np.ndarray, rolavel: Caixa | None = None
    ) -> tuple[list[Fala], list[Caixa]]:
        """Falas dos quadrinhos que estão na tela e as regiões com desenho.

        `rolavel` é a parte da tela que se move com a rolagem, se já for conhecida.
        """
        baloes, textos = self._inferir(imagem, Caixa(0, 0, imagem.shape[1], imagem.shape[0]))
        arte = localizar_arte(imagem, [c for c, _ in baloes], [c for c, _ in textos])
        if not arte:
            return [], []
        falas = self._detectar(imagem, arte, baloes, textos)
        limite = PERTO_DA_ARTE * len(imagem)
        return [f for f in falas if _faz_parte(f, arte, rolavel, limite)], arte

    def _detectar(self, imagem, regioes, baloes, textos) -> list[Fala]:
        # De perto, o modelo enxerga letras que somem na imagem reduzida.
        for regiao in regioes:
            for ladrilho in _ladrilhos(regiao):
                if (ladrilho.largura, ladrilho.altura) != imagem.shape[1::-1]:
                    mais_baloes, mais_textos = self._inferir(imagem, ladrilho)
                    baloes = baloes + mais_baloes
                    textos = textos + mais_textos
        contornos = [caixa for caixa, _ in _sem_repetidas(baloes)]
        falas = []
        for texto, _ in _sem_repetidas(textos):
            balao = max(contornos, key=texto.fracao_em, default=None)
            if balao is not None and texto.fracao_em(balao) < 0.7:
                balao = None
            falas.append(Fala(texto, balao))
        return falas


def _faz_parte(fala: Fala, arte: list[Caixa], rolavel: Caixa | None, limite: float) -> bool:
    c = fala.texto
    if any(c.fracao_em(regiao) > 0.8 for regiao in arte):
        return True
    # Em webtoon é comum a fala ficar no fundo liso, acima ou abaixo do desenho. Só se
    # distingue das barras do navegador porque rola junto com a página.
    if rolavel is None or c.fracao_em(rolavel) < 0.8:
        return False
    return any(
        c.x1 >= r.x1 and c.x2 <= r.x2 and c.distancia(r) <= limite for r in arte
    )
