# tradutor-cartoon

Ferramenta que lê os balões de gibis, mangás, manhwas e webtoons direto da tela
para traduzi-los automaticamente.

**Situação atual: etapa 3.** O programa captura a tela, encontra os balões sozinho,
acompanha a rolagem, lê o texto, identifica o idioma, traduz as falas e escreve a tradução por cima do balão.

| Etapa | O que faz | Situação |
| --- | --- | --- |
| 1 | Captura, leitura dos balões e identificação do idioma | pronta no computador |
| 2 | Tradução com LLM, usando a página inteira como contexto | pronta no computador |
| 3 | Mostrar a tradução por cima do balão | pronta no computador |
| 4 | Aplicativo Android | a fazer |

## Instalação

Precisa de [Python](https://www.python.org/downloads/) 3.10 ou mais novo (testado com o
3.13) e do [Git](https://git-scm.com/downloads).

### Windows

No PowerShell, um comando por vez:

```powershell
git clone https://github.com/JonasCaressato/tradutor-cartoon.git
cd tradutor-cartoon
py -m venv .venv
.venv\Scripts\python -m pip install -e .
```

Nos exemplos abaixo, troque `tradutor-cartoon` por `.venv\Scripts\tradutor-cartoon`.
Assim não é preciso ativar o ambiente, o que o PowerShell costuma bloquear.

### Linux e macOS

```bash
git clone https://github.com/JonasCaressato/tradutor-cartoon.git
cd tradutor-cartoon
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

## Uso

Para ler quadrinhos em qualquer site ou programa, com a tradução por cima dos balões
(antes, instale o modelo gratuito, como explica a seção [Tradução](#tradução)):

```bash
tradutor-cartoon sobrepor
```

Depois, abra o site com os quadrinhos e leia normalmente. Não é preciso marcar nada:

- Os balões e textos dos quadrinhos são encontrados sozinhos em toda a tela, inclusive
  durante a rolagem. Barras do navegador, menus e anúncios são ignorados.
- Um contorno azul marca o balão encontrado que ainda está sem tradução.
- As traduções acompanham a página ao rolar. Em rolagem rápida, somem até ela diminuir.
  Ao voltar a um trecho já lido, reaparecem sem nova tradução.
- Os cliques passam direto para o site.

O painel no canto mostra o andamento e tem botões para pausar (e ver o original), escolher
uma área à mão e sair. Ele pode ser arrastado. Com `--monitor 2`, usa o segundo monitor.

Se a busca automática falhar em algum site, use o botão "Área" ou `--selecionar` e arraste
o mouse sobre os quadrinhos: tudo que estiver ali é tratado como quadrinho.

### Só no terminal

Ler o que está na tela:

```bash
tradutor-cartoon tela
```

Ler só uma parte dela (X, Y, largura e altura) e reler sempre que ela mudar:

```bash
tradutor-cartoon tela --regiao 100,80,900,1000 --continuo
```

Ler uma imagem e salvar uma cópia com os balões marcados, para conferir:

```bash
tradutor-cartoon imagem tests/paginas/ja.png --marcar saida/ja.png
```

Saída:

```text
Idioma da página: japonês (ja)
  1. [ja] 今日は本当にありがとう
  2. [ja] どこへ行くの？
  ...
```

Com `--json`, a saída traz também a posição de cada balão e do seu texto.

## Tradução

A tradução é **gratuita**: usa o Gemma 4, um modelo aberto do Google, rodando na sua
própria máquina pelo [Ollama](https://ollama.com/download). Não precisa de conta nem
de chave.

1. Instale o [Ollama](https://ollama.com/download) e deixe-o aberto.
2. Baixe o modelo, uma única vez (cerca de 7 GB):

```bash
ollama pull gemma4:e4b
```

3. Use `tradutor-cartoon sobrepor`, ou acrescente `--traduzir` aos comandos `tela` e
   `imagem`.

| Modelo | Download | Quando usar |
| --- | --- | --- |
| `gemma4:e2b` | 4,6 GB | computador mais fraco; frases um pouco menos naturais |
| `gemma4:e4b` | 6,6 GB | padrão; recomendado ter 16 GB de memória |
| `gemma4:12b` ou maior | maior | placa de vídeo com bastante memória; não testado aqui |

Para trocar, baixe o modelo com `ollama pull` e use `--modelo gemma4:e2b`. O idioma da
tradução é `pt-BR`; mude com `--para en`, `--para es` etc.

Sem placa de vídeo, em um processador de 4 núcleos, cada página de teste levou de 13 a
23 segundos. Com placa de vídeo deve ser bem mais rápido. Falas que já apareceram na
mesma execução não são traduzidas de novo.

### Claude (opcional, pago)

Quem quiser pode usar o Claude, pago por uso, no lugar do modelo gratuito. Ele nunca é
usado sem `--provedor claude`.

```bash
pip install -e ".[claude]"
```

```bash
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
```

```bash
tradutor-cartoon sobrepor --provedor claude
```

## Idiomas

- **Japonês** (inclusive vertical), **coreano**, **chinês**, **inglês** e
  **espanhol**: leitura testada com as páginas de `tests/paginas`.
- O detector de balões (11 MB) é baixado de `huggingface.co` na primeira vez. É o
  [comic-text-and-bubble-detector](https://huggingface.co/ogkalu/comic-text-and-bubble-detector),
  de ogkalu, com licença Apache 2.0.
- O coreano usa um modelo extra, baixado sozinho de `modelscope.cn` na primeira vez
  que aparece um texto que o modelo principal não lê bem. Use `--sem-coreano` para
  evitar isso.
- **Português, francês, italiano, alemão, indonésio, vietnamita, polonês e turco**:
  reconhecidos, mas sem página de teste.

## Privacidade

A leitura e a tradução rodam na sua máquina: nem a imagem nem o texto são enviados. A
internet só é usada para baixar os modelos.

A exceção é `--provedor claude`, que envia o texto lido, nunca a imagem, para a API da
Anthropic; o modelo padrão dela exige retenção de 30 dias.

## Limitações

- O modelo gratuito erra mais em gírias, piadas e falas ambíguas.
- O provedor `claude` foi testado só com uma API simulada.
- Nenhum detector acerta sempre: um balão pode passar despercebido, e um texto do site
  colado aos quadrinhos, como o título do capítulo ou um comentário, pode ser traduzido.
- Fotos e vídeos com texto também podem ser confundidos com quadrinhos. Use "Pausar"
  quando não estiver lendo.
- As páginas de teste do repositório são sintéticas, com letra de imprensa. Letra
  desenhada, principalmente em imagem pequena, e onomatopeias têm mais erros.
- Enquanto a página se move, a tradução pode ficar um instante atrás do balão ou deixar um
  rastro, que some quando ela para.
- Só a rolagem vertical é acompanhada. Ao trocar de página, os balões são procurados de
  novo.
- A ordem de leitura é uma aproximação: ainda não reconhece os quadros da página.
- A sobreposição foi testada no Windows e no Linux (X11), não no macOS. No Windows, falta
  testar monitores com escala diferente de 100%.
- Programas em tela cheia exclusiva podem ficar por cima das traduções.
- Falas cortadas pela borda da tela não são traduzidas até aparecerem inteiras.
- No macOS, é preciso permitir a "Gravação de Tela" para o terminal. No Linux, a
  captura pode não funcionar em sessões Wayland.

## Desenvolvimento

```bash
pip install -e ".[dev]"
```

```bash
pytest
```

O funcionamento interno e o plano para o celular estão em
[docs/arquitetura.md](docs/arquitetura.md).
