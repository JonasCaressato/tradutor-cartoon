# tradutor-cartoon

Ferramenta que lê os balões de gibis, mangás, manhwas e webtoons direto da tela
para traduzi-los automaticamente.

**Situação atual: etapa 2.** O programa captura a tela, encontra os balões, lê o
texto, identifica o idioma e traduz as falas. O resultado aparece no terminal.

| Etapa | O que faz | Situação |
| --- | --- | --- |
| 1 | Captura, leitura dos balões e identificação do idioma | pronta no computador |
| 2 | Tradução com LLM, usando a página inteira como contexto | pronta no computador |
| 3 | Mostrar a tradução por cima do balão | a fazer |
| 4 | Aplicativo Android | a fazer |

## Instalação

Precisa de [Python](https://www.python.org/downloads/) 3.10 ou mais novo.

```bash
git clone https://github.com/JonasCaressato/tradutor-cartoon.git
cd tradutor-cartoon
python -m venv .venv
```

Ative o ambiente no Linux ou macOS:

```bash
source .venv/bin/activate
```

Ou no Windows (PowerShell):

```powershell
.venv\Scripts\Activate.ps1
```

E instale:

```bash
pip install -e .
```

## Uso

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

3. Acrescente `--traduzir` a qualquer comando de leitura:

```bash
tradutor-cartoon tela --continuo --traduzir
```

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
tradutor-cartoon tela --traduzir --provedor claude
```

## Idiomas

- **Japonês** (inclusive vertical), **coreano**, **chinês**, **inglês** e
  **espanhol**: leitura testada com as páginas de `tests/paginas`.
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
- As páginas de teste são sintéticas, com letra de imprensa. Letras desenhadas,
  onomatopeias e texto sobre arte carregada terão mais erros.
- A ordem de leitura é uma aproximação: ainda não reconhece os quadros da página.
- Tiras de webtoon muito compridas em arquivo único são reduzidas e perdem
  qualidade. Na tela isso não acontece.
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
