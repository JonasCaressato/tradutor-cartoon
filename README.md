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

A tradução usa o Claude, pela API da Anthropic, que é paga por uso. Cada pessoa usa
a própria conta. Configure o acesso uma vez:

```bash
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
```

Nunca coloque a chave em um arquivo do repositório.

Depois, acrescente `--traduzir` a qualquer comando de leitura:

```bash
tradutor-cartoon tela --continuo --traduzir
```

| Opção | Para que serve | Padrão |
| --- | --- | --- |
| `--para IDIOMA` | idioma da tradução: `pt-BR`, `en`, `es`, `ja`... | `pt-BR` |
| `--modelo MODELO` | modelo do Claude | `claude-opus-5-6` |
| `--esforco NÍVEL` | `low`, `medium`, `high`, `xhigh` ou `max`; menos é mais rápido e barato | `medium` |

Para gastar menos, experimente `--modelo claude-haiku-5-5` ou `--esforco low` e
compare a qualidade. Falas que já apareceram na mesma execução não são cobradas de
novo, e no modo contínuo o programa espera a tela parar antes de traduzir.

## Idiomas

- **Japonês** (inclusive vertical), **coreano**, **chinês**, **inglês** e
  **espanhol**: leitura testada com as páginas de `tests/paginas`.
- O coreano usa um modelo extra, baixado sozinho de `modelscope.cn` na primeira vez
  que aparece um texto que o modelo principal não lê bem. Use `--sem-coreano` para
  evitar isso.
- **Português, francês, italiano, alemão, indonésio, vietnamita, polonês e turco**:
  reconhecidos, mas sem página de teste.

## Privacidade

A leitura roda toda na sua máquina, e nenhuma imagem é enviada. Sem `--traduzir`, a
internet só é usada para baixar o modelo coreano. Com `--traduzir`, o texto lido na
tela vai para a API da Anthropic; o modelo padrão exige retenção de 30 dias. Use
`--regiao` para não enviar textos de outras janelas.

## Limitações

- A tradução foi testada só com uma API simulada; a qualidade ainda não foi avaliada.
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
