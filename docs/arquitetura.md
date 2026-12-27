# Arquitetura

```text
captura.py ──> detector.py ──> ocr.py ──> idioma.py ──> tradutor.py ──> Pagina
  tela ou       balões e       linhas      idioma da      tradução de     (JSON)
  arquivo       textos         de cada     página e de    cada fala
                               fala        cada fala      (opcional)
```

`baloes.py` define a ordem de leitura. `sobreposicao/` usa essas etapas para mostrar a
tradução na tela: `rolagem.py` mede quanto a página andou; `controle.py` acompanha os
balões e decide o que buscar, ler e mostrar; `remendos.py`, a posição, a cor e o tamanho da
letra; `janela.py` tem as janelas, em Qt.

`leitor.py` liga as etapas de leitura e `cli.py` é a linha de comando.

## Decisões

**OCR local, LLM só na tradução.** Ler a imagem sem LLM é rápido e dá a
posição exata de cada texto, necessária para desenhar a tradução por cima. A LLM recebe apenas o texto. `MotorOCR` é um contrato: dá
para trocar o motor sem mexer no resto.

**Dois modelos de leitura.** O PP-OCRv6, que já vem com o `rapidocr`, não tem
letras coreanas. As linhas lidas com pouca confiança são relidas pelo PP-OCRv5
coreano, e fica a leitura com a maior nota.

**Detector treinado em quadrinhos.** Um RT-DETR-v2 pequeno (11 MB) encontra balões, textos
em balões e textos soltos. Roda na tela inteira e, de novo, em pedaços da região com
desenho, onde enxerga letras menores. O OCR lê só dentro de cada texto encontrado.

**Na tela, só vale o que está no desenho.** O detector também marca textos do navegador.
`localizar_arte` procura as regiões cheias de traços, ignorando os textos, e descarta o que
está fora delas. Texto em fundo liso perto do desenho só vale se estiver na parte da tela
que rola, o que se aprende na primeira rolagem.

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

**Balões têm posição na página, não na tela.** A cada captura, mede-se o deslocamento
vertical em relação à anterior, e tudo anda junto. Por isso a tradução que fica pronta
depois da rolagem ainda aparece no lugar certo. Antes de desenhar, confere-se se a imagem
naquele ponto é a mesma de quando o balão foi achado; um menu por cima, por exemplo,
esconde a tradução. Balões são buscados durante a rolagem, mas a LLM só é chamada quando a
página para, primeiro para o que está visível.

**A sobreposição não pode ler a si mesma.** O que ela desenha também sai na captura. Em vez
de escondê-la a cada captura, o que faria a tela piscar, esses pixels são trocados pelos da
captura anterior, já limpa, na posição para onde a página rolou. Onde isso ainda não foi
visto, o desenho sai até a página aparecer. `controle.py` não depende de interface, e por
isso é testado com uma tela simulada.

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
  `MediaProjection` e desenha por cima com a permissão de sobreposição. O detector e
  os modelos de OCR são ONNX e rodam no Android com o ONNX Runtime; as regras de `baloes.py`
  e `idioma.py` seriam reescritas em Kotlin, com as mesmas páginas de teste.
- **iPhone**: o iOS não deixa um aplicativo desenhar sobre os outros. A alternativa
  é compartilhar uma captura de tela com o aplicativo e ver a tradução dentro dele.
