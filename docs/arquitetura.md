# Arquitetura

```text
captura.py ──> ocr.py ──> baloes.py ──> idioma.py ──> Pagina (JSON)
  tela ou      linhas      linhas        idioma da       entrada da
  arquivo      de texto    agrupadas     página e de     etapa de tradução
                           em balões     cada fala
```

`leitor.py` liga as etapas e `cli.py` é a linha de comando.

## Decisões

**OCR local, LLM só na tradução.** Ler a imagem na própria máquina é rápido, não
tem custo por página e dá a posição exata de cada texto, necessária para desenhar
a tradução por cima. A LLM receberá apenas o texto. `MotorOCR` é um contrato: dá
para trocar o motor sem mexer no resto.

**Dois modelos de leitura.** O PP-OCRv6, que já vem com o `rapidocr`, não tem
letras coreanas. As linhas lidas com pouca confiança são relidas pelo PP-OCRv5
coreano, e fica a leitura com a maior nota.

**Balão = área lisa cercada por traço.** Os traços dividem a imagem em áreas. Duas
linhas são da mesma fala se estão na mesma área e próximas. Funciona com balão de
qualquer cor. Texto fora de balão sai com `tem_contorno: false`.

**Idioma por alfabeto, com a página como desempate.** Kana indica japonês; hangul,
coreano; só ideogramas, chinês, a não ser que o resto da página seja japonês. No
alfabeto latino, a decisão é estatística, e falas curtas seguem a página.

## Formato de saída

```json
{
  "largura": 900,
  "altura": 1200,
  "idioma": "en",
  "baloes": [
    {
      "texto": "WHAT ARE YOU DOING HERE?",
      "linhas": ["WHAT ARE YOU", "DOING HERE?"],
      "idioma": "en",
      "confianca": 0.996,
      "vertical": false,
      "tem_contorno": true,
      "caixa": [464, 44, 857, 337],
      "caixa_texto": [530, 149, 791, 234]
    }
  ]
}
```

Caixas são `[x1, y1, x2, y2]` em pixels da imagem analisada. Os balões vêm em
ordem de leitura; `und` significa idioma indefinido.

## Celular

O programa em Python é para computador. No celular, cada sistema impõe regras
próprias para ler a tela:

- **Android**: possível. Um aplicativo em Kotlin captura a tela com
  `MediaProjection` e desenha por cima com a permissão de sobreposição. Os modelos
  de OCR são ONNX e rodam no Android com o ONNX Runtime; as regras de `baloes.py`
  e `idioma.py` seriam reescritas em Kotlin, com as mesmas páginas de teste.
- **iPhone**: o iOS não deixa um aplicativo desenhar sobre os outros. A alternativa
  é compartilhar uma captura de tela com o aplicativo e ver a tradução dentro dele.
