# tradutor-cartoon

Ferramenta que lê os balões de gibis, mangás, manhwas e webtoons direto da tela
para traduzi-los automaticamente.

**Situação atual: etapa 1.** O programa captura a tela, encontra os balões, lê o
texto e identifica o idioma. A tradução ainda não foi feita.

| Etapa | O que faz | Situação |
| --- | --- | --- |
| 1 | Captura, leitura dos balões e identificação do idioma | pronta no computador |
| 2 | Tradução com LLM, usando a página inteira como contexto | a fazer |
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

## Idiomas

- **Japonês** (inclusive vertical), **coreano**, **chinês**, **inglês** e
  **espanhol**: leitura testada com as páginas de `tests/paginas`.
- O coreano usa um modelo extra, baixado sozinho de `modelscope.cn` na primeira vez
  que aparece um texto que o modelo principal não lê bem. Use `--sem-coreano` para
  evitar isso.
- **Português, francês, italiano, alemão, indonésio, vietnamita, polonês e turco**:
  reconhecidos, mas sem página de teste.

## Privacidade

A leitura roda toda na sua máquina; nenhuma imagem é enviada. A internet só é
usada para baixar o modelo coreano.

## Limitações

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
