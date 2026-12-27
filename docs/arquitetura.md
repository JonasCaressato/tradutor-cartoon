# Arquitetura

```text
captura.py ──> ocr.py ──> baloes.py ──> idioma.py ──> tradutor.py ──> Pagina
  tela ou      linhas      linhas        idioma da      tradução de     (JSON)
  arquivo      de texto    agrupadas     página e de    cada fala
                           em balões     cada fala      (opcional)
```

`sobreposicao/` usa essas etapas para mostrar a tradução na tela: `remendos.py` decide
posição, cor e tamanho da letra; `controle.py`, quando ler, mostrar e esconder;
`janela.py` tem as janelas, em Qt.

`leitor.py` liga as etapas de leitura e `cli.py` é a linha de comando.

## Decisões

**OCR local, LLM só na tradução.** Ler a imagem sem LLM é rápido e dá a
posição exata de cada texto, necessária para desenhar a tradução por cima. A LLM recebe apenas o texto. `MotorOCR` é um contrato: dá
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

**Uma chamada por página.** O modelo recebe todas as falas em ordem de leitura e
devolve um JSON com a tradução de cada `id`. Vê também até 30 falas anteriores, para
manter nomes e tom. As traduções ficam em memória enquanto o programa roda; não são
gravadas em disco.

**Modelo local como padrão.** `tradutor_ollama.py` usa um modelo aberto pelo Ollama:
sem custo, sem conta e sem enviar o texto. O formato da resposta tem um campo
obrigatório por fala, porque modelos pequenos esquecem itens de listas.
`tradutor_claude.py` é a alternativa paga. A parte comum fica em `TradutorLLM`, em
`tradutor.py`; para usar outra LLM, basta implementar `_chamar`.

**Falhas não escondem a leitura.** Se a tradução falhar, o texto original é mostrado
mesmo assim. Uma resposta malformada é pedida mais uma vez.

**A sobreposição não pode ler a si mesma.** As traduções também saem na captura da tela.
Em vez de escondê-las a cada captura, o que faria a tela piscar, a área coberta é trocada
pela imagem original guardada. Se algo em volta de uma tradução muda, todas somem, porque
a página rolou. Só `controle.py` decide isso, sem depender de interface, e por isso é
testado com uma tela simulada.

## Formato de saída

```json
{
  "largura": 900,
  "altura": 1200,
  "idioma": "en",
  "idioma_destino": "pt-BR",
  "baloes": [
    {
      "texto": "WHAT ARE YOU DOING HERE?",
      "linhas": ["WHAT ARE YOU", "DOING HERE?"],
      "idioma": "en",
      "traducao": "O que você está fazendo aqui?",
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
ordem de leitura; `und` significa idioma indefinido. Sem
`--traduzir`, `idioma_destino` e `traducao` são `null`.

## Celular

O programa em Python é para computador. No celular, cada sistema impõe regras
próprias para ler a tela:

- **Android**: possível. Um aplicativo em Kotlin captura a tela com
  `MediaProjection` e desenha por cima com a permissão de sobreposição. Os modelos
  de OCR são ONNX e rodam no Android com o ONNX Runtime; as regras de `baloes.py`
  e `idioma.py` seriam reescritas em Kotlin, com as mesmas páginas de teste.
- **iPhone**: o iOS não deixa um aplicativo desenhar sobre os outros. A alternativa
  é compartilhar uma captura de tela com o aplicativo e ver a tradução dentro dele.
