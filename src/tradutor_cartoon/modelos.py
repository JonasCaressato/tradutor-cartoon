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

    def mover(self, x: int, y: int) -> Caixa:
        return Caixa(self.x1 + x, self.y1 + y, self.x2 + x, self.y2 + y)

    def cortar(self, outra: Caixa) -> Caixa:
        """Parte da caixa que está em `outra`; vazia (0 x 0) se não houver."""
        x1, y1 = max(self.x1, outra.x1), max(self.y1, outra.y1)
        x2, y2 = min(self.x2, outra.x2), min(self.y2, outra.y2)
        return Caixa(x1, y1, max(x1, x2), max(y1, y2))

    def ampliar(self, folga: int, limite: Caixa) -> Caixa:
        """Aumenta a caixa para todos os lados, sem sair do limite."""
        return Caixa(
            self.x1 - folga, self.y1 - folga, self.x2 + folga, self.y2 + folga
        ).cortar(limite)

    def fracao_em(self, outra: Caixa) -> float:
        """Quanto da área desta caixa está em `outra`, de 0 a 1."""
        comum = self.cortar(outra)
        return comum.largura * comum.altura / max(1, self.largura * self.altura)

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


@dataclass(frozen=True)
class Fala:
    """Um texto de quadrinho encontrado, ainda não lido."""

    texto: Caixa
    balao: Caixa | None = None  # None quando o texto está solto na arte

    @property
    def caixa(self) -> Caixa:
        return self.texto.unir(self.balao) if self.balao else self.texto

    def mover(self, x: int, y: int) -> Fala:
        return Fala(self.texto.mover(x, y), self.balao and self.balao.mover(x, y))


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
