"""Estruturas de dados trocadas entre as etapas."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Caixa:
    """Retângulo em pixels, na coordenada da imagem analisada."""

    x1: int
    y1: int
    x2: int
    y2: int

    @property
    def largura(self) -> int:
        return self.x2 - self.x1

    @property
    def altura(self) -> int:
        return self.y2 - self.y1

    @property
    def centro(self) -> tuple[float, float]:
        return (self.x1 + self.x2) / 2, (self.y1 + self.y2) / 2

    def unir(self, outra: Caixa) -> Caixa:
        return Caixa(
            min(self.x1, outra.x1),
            min(self.y1, outra.y1),
            max(self.x2, outra.x2),
            max(self.y2, outra.y2),
        )

    def distancia(self, outra: Caixa) -> int:
        """Maior vão (horizontal ou vertical) entre as caixas; 0 se se tocam."""
        vao_x = max(self.x1, outra.x1) - min(self.x2, outra.x2)
        vao_y = max(self.y1, outra.y1) - min(self.y2, outra.y2)
        return max(vao_x, vao_y, 0)

    def para_lista(self) -> list[int]:
        return [self.x1, self.y1, self.x2, self.y2]


@dataclass(frozen=True)
class Linha:
    """Uma linha (ou coluna, se vertical) de texto lida pelo OCR."""

    caixa: Caixa
    texto: str
    confianca: float

    @property
    def vertical(self) -> bool:
        return len(self.texto) > 1 and self.caixa.altura > 1.5 * self.caixa.largura

    @property
    def tamanho_letra(self) -> int:
        return max(1, min(self.caixa.largura, self.caixa.altura))


@dataclass
class Balao:
    """Linhas que formam uma mesma fala."""

    linhas: list[Linha]
    caixa: Caixa
    """Área do balão; igual à do texto quando não há contorno em volta."""
    tem_contorno: bool = False
    idioma: str = "und"
    texto: str = ""
    traducao: str | None = None

    @property
    def caixa_texto(self) -> Caixa:
        caixa = self.linhas[0].caixa
        for linha in self.linhas[1:]:
            caixa = caixa.unir(linha.caixa)
        return caixa

    @property
    def vertical(self) -> bool:
        return 2 * sum(linha.vertical for linha in self.linhas) > len(self.linhas)

    @property
    def confianca(self) -> float:
        return sum(linha.confianca for linha in self.linhas) / len(self.linhas)

    def para_dict(self) -> dict:
        return {
            "texto": self.texto,
            "linhas": [linha.texto for linha in self.linhas],
            "idioma": self.idioma,
            "traducao": self.traducao,
            "confianca": round(self.confianca, 3),
            "vertical": self.vertical,
            "tem_contorno": self.tem_contorno,
            "caixa": self.caixa.para_lista(),
            "caixa_texto": self.caixa_texto.para_lista(),
        }


@dataclass
class Pagina:
    """Resultado da leitura de uma imagem, com os balões em ordem de leitura."""

    largura: int
    altura: int
    idioma: str = "und"
    baloes: list[Balao] = field(default_factory=list)
    idioma_destino: str | None = None

    def para_dict(self) -> dict:
        return {
            "largura": self.largura,
            "altura": self.altura,
            "idioma": self.idioma,
            "idioma_destino": self.idioma_destino,
            "baloes": [balao.para_dict() for balao in self.baloes],
        }
