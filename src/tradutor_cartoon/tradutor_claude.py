"""Tradução com o Claude, da Anthropic. Opcional e paga por uso."""

from __future__ import annotations

import json

from .tradutor import ErroDeTraducao, RespostaInvalida, TradutorLLM

MODELO_PADRAO = "claude-opus-5-6"
ESFORCO = "medium"
TEMPO_LIMITE = 120.0  # segundos por tentativa

# Modelos que podem recusar por segurança e aceitam reencaminhar a outro modelo.
_COM_RESERVA = ("claude-opus-5", "claude-sonnet-5-5", "claude-sonnet-5-6", "claude-fable-5")

_FORMATO = {
    "type": "json_schema",
    "schema": {
        "type": "object",
        "properties": {
            "falas": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "integer"},
                        "traducao": {"type": "string"},
                    },
                    "required": ["id", "traducao"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["falas"],
        "additionalProperties": False,
    },
}


class TradutorClaude(TradutorLLM):
    def __init__(self, cliente=None, modelo: str = MODELO_PADRAO):
        super().__init__()
        if cliente is None:
            try:
                import anthropic
            except ImportError as erro:
                raise ErroDeTraducao(
                    'falta instalar o suporte ao Claude: pip install -e ".[claude]"',
                    definitivo=True,
                ) from erro
            try:
                cliente = anthropic.Anthropic(timeout=TEMPO_LIMITE)
            except anthropic.AnthropicError as erro:
                raise ErroDeTraducao(f"credencial inválida: {erro}", definitivo=True) from erro
            if not (cliente.api_key or cliente.auth_token or cliente.credentials):
                raise ErroDeTraducao(
                    "falta a chave da API; defina ANTHROPIC_API_KEY (veja o README)",
                    definitivo=True,
                )
        self._cliente = cliente
        self._modelo = modelo

    def _chamar(self, instrucoes: str, pedido: str, ids: list[int]) -> dict[int, str]:
        import anthropic

        reserva = {}
        if self._modelo.startswith(_COM_RESERVA):
            reserva = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
        try:
            resposta = self._cliente.beta.messages.create(
                model=self._modelo,
                max_tokens=16000,
                system=instrucoes,
                messages=[{"role": "user", "content": pedido}],
                output_config={"effort": ESFORCO, "format": _FORMATO},
                **reserva,
            )
        except anthropic.AuthenticationError as erro:
            raise ErroDeTraducao("a chave da API foi recusada", definitivo=True) from erro
        except anthropic.PermissionDeniedError as erro:
            raise ErroDeTraducao("a chave não tem acesso a este modelo", definitivo=True) from erro
        except anthropic.NotFoundError as erro:
            raise ErroDeTraducao(f"o modelo {self._modelo} não existe", definitivo=True) from erro
        except anthropic.BadRequestError as erro:
            raise ErroDeTraducao(f"a API recusou o pedido: {erro.message}", definitivo=True) from erro
        except anthropic.RateLimitError as erro:
            raise ErroDeTraducao("limite de uso atingido; aguarde um pouco") from erro
        except anthropic.APIStatusError as erro:
            raise ErroDeTraducao(f"falha na API ({erro.status_code})") from erro
        except anthropic.APITimeoutError as erro:
            raise ErroDeTraducao("a API demorou demais para responder") from erro
        except anthropic.APIConnectionError as erro:
            raise ErroDeTraducao("sem conexão com a API") from erro
        return _interpretar(resposta)


def _interpretar(resposta) -> dict[int, str]:
    if resposta.stop_reason == "refusal":
        raise ErroDeTraducao("o modelo se recusou a traduzir esta página")
    if resposta.stop_reason != "end_turn":
        raise RespostaInvalida(resposta.stop_reason)
    textos = [bloco.text for bloco in resposta.content if bloco.type == "text"]
    try:
        return {fala["id"]: fala["traducao"] for fala in json.loads(textos[-1])["falas"]}
    except (IndexError, KeyError, TypeError, ValueError) as erro:
        raise RespostaInvalida("JSON inesperado") from erro
