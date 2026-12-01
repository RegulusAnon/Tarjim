# ترجم tarjim

**Tradutor offline, rápido e leve entre Árabe (MSA) ↔ Inglês ↔ Português (BR).**
CLI com detecção automática de idioma, interface web opcional, cache, histórico,
modo conciso e suporte a legendas `.srt`.

🇬🇧 [English version below](#english)

---

## ✨ Recursos

| | |
|---|---|
| 🔁 6 direções | ar↔en, ar↔pt, en↔pt — **diretas**, sem passar pelo inglês |
| 📴 Offline | após baixar o modelo uma vez, nada sai da sua máquina |
| ⚡ Rápido | CTranslate2 + quantização int8, sem PyTorch no caminho principal |
| 🔍 Detecção automática | ar / en / pt, sem dependências extras |
| 🧹 Saída limpa | remove `<unk>` e repetições, corrige pontuação (، ؟ em árabe), ajusta PT-PT → PT-BR |
| ✂️ Modo conciso | remove frases duplicadas e expressões de enchimento; enxuga textos longos |
| 💾 Cache + histórico | SQLite local; frases já traduzidas não voltam ao modelo |
| 🎬 Legendas | `.srt` com tempos preservados, tags `<i>` mantidas, quebra em 2 linhas de 42 caracteres |
| 📋 Clipboard | `--copy` (pyperclip ou ferramenta nativa do sistema) |
| 🛟 Fallback | se o NLLB falhar, usa MarianMT (OPUS-MT) automaticamente |

## 🚀 Instalação (≈ 3 minutos)

Requer **Python 3.10+**.

```bash
# 1. instalar (núcleo: ~60 MB de dependências, sem PyTorch)
pip install .                 # dentro da pasta do projeto
# ou, com interface web e clipboard:
pip install ".[web,clipboard]"

# 2. baixar o modelo (~600 MB, só uma vez — depois funciona offline)
tarjim download

# 3. usar
tarjim "Bom dia, tudo bem?"
```

> O download também acontece sozinho na primeira tradução, se você pular o passo 2.
> Modelos ficam em `~/.local/share/tarjim/models` (mude com `TARJIM_HOME=/outra/pasta`).

Extras opcionais:

| Extra | O que adiciona | Tamanho aprox. |
|---|---|---|
| `web` | interface Gradio local | ~150 MB |
| `clipboard` | `pyperclip` (multiplataforma) | < 1 MB |
| `fallback` | MarianMT via Transformers + PyTorch | ~800 MB (CPU) |
| `all` | tudo acima | |

## 📖 Uso

### Frases curtas

```bash
tarjim "Onde fica a estação de trem?"             # pt detectado → en (padrão)
tarjim "Where is the train station?" --to ar      # en → ar
tarjim "أين محطة القطار؟"                          # ar detectado → pt (padrão)
tarjim "أين محطة القطار؟" --to en --copy           # e copia o resultado
```

Destinos padrão quando `--to` é omitido: **ar → pt**, **pt → en**, **en → pt**.

### Textos médios e arquivos `.txt`

```bash
tarjim -f examples/frases.txt --to ar -o frases.ar.txt
tarjim -f examples/exemplo_ar.txt --to pt -v      # -v mostra idioma, backend, tempo, cache
cat relatorio.txt | tarjim --to en --concise      # stdin + modo conciso
```

### Legendas `.srt`

```bash
tarjim -f examples/exemplo.srt --to pt             # gera examples/exemplo.pt.srt
tarjim -f filme.srt --to ar -o filme.ar.srt
```

Entrada (`examples/exemplo.srt`, trecho):
```
2
00:00:04,000 --> 00:00:07,200
<i>We have a long night ahead of us,
so let's get started.</i>
```
O bloco é traduzido como **uma frase só** (as linhas são unidas antes e
rebalanceadas depois), tempos e numeração ficam intactos e a tag `<i>` é
preservada. Linhas repetidas (ex.: "Thank you for coming.") são traduzidas uma
única vez.

### Modo interativo

```bash
tarjim
[auto] › Hello, how are you?
[auto] › :to ar          # fixa o destino
[ar] › :concise          # liga/desliga modo conciso
[ar] › :copy             # copia a última tradução
[ar] › :sair
```

### Interface web

```bash
pip install ".[web]"
tarjim web               # abre em http://127.0.0.1:7860
```
Abas: Texto (com botão de copiar), Arquivo (.txt/.srt) e Histórico.

### Histórico e cache

```bash
tarjim history -n 10            # últimas 10 traduções
tarjim history -q contrato      # buscar
tarjim history --export h.json  # exportar para JSON
tarjim history --clear
tarjim cache                    # tamanho do cache
tarjim cache --clear
```

### Como biblioteca Python

```python
from tarjim import Translator, Settings

tr = Translator(Settings(beam_size=4))
r = tr.translate("The meeting was moved to Thursday.", target="ar")
print(r.text, r.backend, r.seconds)

# Lote — muito mais rápido que um loop:
tr.translate_many(["Good morning", "Thank you", "See you"], target="pt")
```

Veja `examples/api_exemplo.py` para mais exemplos (incluindo legendas).

### Todas as opções

```
tarjim [texto] [-t ar|en|pt] [-s auto|ar|en|pt] [-f arquivo] [-o saída]
       [-c/--concise] [--copy] [--model nllb-600m|nllb-1.3b] [--device auto|cpu|cuda]
       [--beam N] [--threads N] [--no-cache] [--no-history] [--no-fallback] [--pt-pt] [-v]
tarjim download [--model ...] [--fallback]
tarjim web [--port 7860] [--share]
tarjim history [-n N] [-q termo] [--export arquivo.json] [--clear]
tarjim cache [--clear]
tarjim langs
```

## 🧠 Comparação de modelos

| Modelo | Disco / RAM | Velocidade (CPU) | Qualidade ar | Qualidade en↔pt | ar↔pt | Licença |
|---|---|---|---|---|---|---|
| **NLLB-200 600M int8** (padrão) | ~600 MB / ~1 GB | ⚡⚡⚡ | boa | muito boa | direto | CC-BY-NC 4.0 |
| **NLLB-200 1.3B int8** (`--model nllb-1.3b`) | ~1,4 GB / ~2 GB | ⚡⚡ | muito boa | muito boa | direto | CC-BY-NC 4.0 |
| **MarianMT / OPUS-MT** (fallback) | ~300 MB por par | ⚡⚡ (PyTorch) | razoável | boa | via inglês (pivot) | CC-BY 4.0 |

**Por que NLLB + CTranslate2?**
- Um único modelo multilíngue cobre as 6 direções **diretamente**. Pares
  bilíngues (Marian) não têm ar↔pt e precisam traduzir duas vezes pelo inglês,
  acumulando erros e dobrando o tempo.
- CTranslate2 é um motor de inferência em C++ com quantização int8: na CPU,
  costuma ser várias vezes mais rápido e usar bem menos memória que
  Transformers/PyTorch em float32, sem perda perceptível de qualidade.
- O caminho principal não precisa de PyTorch: instalação pequena e rápida.

**Por que não bitsandbytes?** Funciona só em GPU NVIDIA; o int8 do CTranslate2
funciona em qualquer CPU (x86 e ARM/Apple Silicon) e também em GPU.

> ⚠️ **Licença dos modelos:** o código do tarjim é MIT, mas os pesos do NLLB-200
> são **CC-BY-NC 4.0 (uso não comercial)**. Para uso comercial, use apenas o
> backend MarianMT (CC-BY 4.0) — veja `MARIAN_MODELS` em `src/tarjim/config.py`.

## ⚡ Dicas de performance

1. **Traduza em lote.** `translate_many` e arquivos enviam todas as frases ao
   modelo de uma vez — bem mais eficiente que chamar uma frase por vez.
2. **`--beam 1`** (busca gulosa) é ~2x mais rápido com pequena perda de
   qualidade — bom para rascunhos e legendas longas. O padrão `4` é o melhor
   equilíbrio.
3. **GPU:** com CUDA disponível, `--device auto` usa a GPU com `int8_float16`.
4. **Threads:** `--threads` = número de núcleos *físicos* costuma ser o ideal.
5. **Cache:** retraduzir um arquivo com poucas mudanças só processa as frases
   novas. Use `--no-cache` apenas para medir desempenho.
6. **Modo conciso** reduz os tokens enviados ao modelo → também acelera.
7. Em máquinas com pouca RAM (< 4 GB), fique com o `nllb-600m`.

## 🛠️ Como funciona

```
texto → detectar idioma → limpar (NFC, harakat, tatweel) → [modo conciso]
      → segmentar em frases (≤ 400 caracteres) → consultar cache
      → traduzir só o que falta, em lote, deduplicado → [fallback se falhar]
      → pós-processar (repetições, pontuação, PT-BR) → remontar linhas
      → salvar cache + histórico
```

Detalhes e justificativas estão nos comentários de cada módulo:

```
src/tarjim/
├── config.py      # idiomas, registro de modelos, preferências
├── detect.py      # detecção ar/en/pt (escrita + stopwords + diacríticos)
├── cleaning.py    # limpeza de entrada/saída, PT-PT → PT-BR
├── segment.py     # divisão em frases (inclui pontuação árabe)
├── concise.py     # modo conciso extrativo (nunca inventa conteúdo)
├── backends.py    # CTranslate2/NLLB (principal) e MarianMT (fallback)
├── engine.py      # orquestração: cache, lote, fallback, histórico
├── storage.py     # SQLite (cache + histórico)
├── subtitles.py   # .srt
├── clipboard.py   # cópia sem dependência obrigatória
├── cli.py         # linha de comando + modo interativo
└── web.py         # interface Gradio
```

## ✅ Testes

```bash
pip install ".[dev]"
pytest
```
Os testes usam backends falsos — rodam em < 1 s e não precisam do modelo.

## ❓ Problemas comuns

- **Árabe aparece quebrado no terminal do Windows:** use o Windows Terminal (o
  `cmd` antigo não renderiza árabe da direita para a esquerda). A saída em
  arquivo (`-o`) sempre fica correta.
- **"Nenhum backend conseguiu traduzir":** o modelo não foi baixado. Rode
  `tarjim download` com internet uma vez.
- **Saída em português europeu:** o tarjim corrige os casos mais comuns
  (ecrã → tela, estou a fazer → estou fazendo). Para desligar: `--pt-pt`.

## 📄 Licença

MIT — veja [LICENSE](LICENSE). Pesos dos modelos seguem as licenças dos autores.

---

<a name="english"></a>
# 🇬🇧 English

**Fast, lightweight, offline translator between Arabic (MSA) ↔ English ↔ Portuguese (Brazilian).**
CLI with automatic language detection, optional web UI, caching, history,
concise mode and `.srt` subtitle support.

## Features

- **All 6 directions** (ar↔en, ar↔pt, en↔pt), translated **directly** by a single multilingual model.
- **Offline** after a one-time model download.
- **Fast:** NLLB-200 converted to CTranslate2 with int8 quantization; no PyTorch on the main path.
- **Auto language detection** for ar/en/pt with zero extra dependencies.
- **Clean output:** removes `<unk>` and repetition loops, fixes punctuation (Arabic ، ؟), nudges PT-PT → PT-BR.
- **Concise mode:** extractive — drops duplicate sentences and filler phrases, trims long text. Never invents content.
- **SQLite cache + history:** already-translated sentences never hit the model again.
- **Subtitles:** `.srt` timings preserved, `<i>` tags kept, re-wrapped to 2 lines × 42 chars.
- **Clipboard** (`--copy`) and **automatic fallback** to MarianMT if NLLB fails.

## Install (~3 minutes)

```bash
pip install .                       # core (~60 MB deps, no PyTorch)
pip install ".[web,clipboard]"      # + web UI and clipboard
tarjim download                     # ~600 MB, once; then fully offline
tarjim "Good morning, how are you?" # en detected → pt
```

Models are stored in `~/.local/share/tarjim/models` (override with `TARJIM_HOME`).

## Usage

```bash
# short phrases
tarjim "Where is the train station?" --to ar
tarjim "أين محطة القطار؟" --to en --copy

# text files / stdin
tarjim -f examples/frases.txt --to ar -o frases.ar.txt
cat report.txt | tarjim --to pt --concise -v

# subtitles
tarjim -f examples/exemplo.srt --to pt     # → examples/exemplo.pt.srt

# interactive, web UI, history
tarjim
tarjim web
tarjim history -n 10 | tarjim history --export h.json
```

Default targets when `--to` is omitted: **ar → pt**, **pt → en**, **en → pt**.

Python API:

```python
from tarjim import Translator
tr = Translator()
print(tr.translate("Onde fica a farmácia?", target="ar").text)
tr.translate_many(["Good morning", "Thank you"], target="pt")   # batched
```

## Model comparison

| Model | Disk / RAM | CPU speed | Arabic quality | ar↔pt | License |
|---|---|---|---|---|---|
| **NLLB-200 600M int8** (default) | ~600 MB / ~1 GB | fastest | good | direct | CC-BY-NC 4.0 |
| **NLLB-200 1.3B int8** | ~1.4 GB / ~2 GB | ~2× slower | very good | direct | CC-BY-NC 4.0 |
| **MarianMT / OPUS-MT** (fallback) | ~300 MB per pair | medium (PyTorch) | fair | pivot via English | CC-BY 4.0 |

> ⚠️ tarjim's code is MIT, but **NLLB-200 weights are CC-BY-NC 4.0 (non-commercial)**.
> For commercial use, rely on the MarianMT backend (CC-BY 4.0).

Why CTranslate2 over bitsandbytes? bitsandbytes targets NVIDIA GPUs; CTranslate2 int8 runs on any CPU (x86, ARM, Apple Silicon) as well as GPUs.

## Performance tips

1. Batch: `translate_many` and file mode send all sentences at once.
2. `--beam 1` is roughly 2× faster with a small quality loss; default `4` is the sweet spot.
3. With CUDA, `--device auto` picks the GPU with `int8_float16`.
4. Set `--threads` to the number of physical cores.
5. The cache makes re-translating lightly edited files nearly free.
6. Concise mode sends fewer tokens to the model, so it is also faster.

## Tests

```bash
pip install ".[dev]" && pytest     # fake backends, runs in < 1 s, no model needed
```

## License

MIT — see [LICENSE](LICENSE). Model weights follow their authors' licenses.
