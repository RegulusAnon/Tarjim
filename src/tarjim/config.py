"""Configuração central: idiomas, registro de modelos e preferências.

Escolhas de modelo (resumo — detalhes no README):

* **Principal: NLLB-200 distilled 600M via CTranslate2 int8.**
  Um único modelo multilíngue cobre as 6 direções (ar↔en, ar↔pt, en↔pt)
  diretamente, sem "pivot" pelo inglês. Convertido para CTranslate2 e
  quantizado em int8, ocupa ~600 MB em disco, ~1 GB de RAM e roda bem em CPU
  comum — sem PyTorch em tempo de execução. O tokenizer é só o SentencePiece.
* **Qualidade extra: NLLB-200 distilled 1.3B int8** (`--model nllb-1.3b`).
  Mais lento (~2x) e ~1,4 GB, mas visivelmente melhor em árabe.
* **Fallback: MarianMT (Helsinki-NLP / OPUS-MT) via Transformers.**
  Modelos bilíngues pequenos (~300 MB cada). Não há par direto ar↔pt, então
  essas direções passam pelo inglês (pivot). Licença CC-BY 4.0 — útil também
  para quem precisa de uso comercial (NLLB é CC-BY-NC 4.0).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

# Códigos curtos usados na CLI -> metadados de cada idioma.
LANGS: dict[str, dict[str, str]] = {
    "ar": {"name": "Árabe (MSA)", "nllb": "arb_Arab"},
    "en": {"name": "Inglês", "nllb": "eng_Latn"},
    "pt": {"name": "Português (BR)", "nllb": "por_Latn"},
}

ALIASES = {
    "arabic": "ar", "arabe": "ar", "árabe": "ar", "ara": "ar", "arb": "ar",
    "english": "en", "ingles": "en", "inglês": "en", "eng": "en",
    "portuguese": "pt", "portugues": "pt", "português": "pt", "por": "pt",
    "pt-br": "pt", "pt_br": "pt", "ptbr": "pt",
}


def normalize_lang(code: str) -> str:
    """Aceita 'pt', 'PT-BR', 'árabe', 'english'... e devolve 'ar' | 'en' | 'pt'."""
    c = code.strip().lower()
    c = ALIASES.get(c, c)
    if c not in LANGS:
        raise ValueError(f"Idioma não suportado: {code!r}. Use: {', '.join(LANGS)}")
    return c


# ---------------------------------------------------------------------------
# Registro de modelos
# ---------------------------------------------------------------------------
# Tokenizer do NLLB (idêntico para todos os tamanhos). Baixado à parte porque
# nem todo repositório convertido para CTranslate2 inclui o arquivo .model.
NLLB_TOKENIZER_REPO = "facebook/nllb-200-distilled-600M"
NLLB_TOKENIZER_FILE = "sentencepiece.bpe.model"

CT2_MODELS: dict[str, dict[str, str]] = {
    "nllb-600m": {
        "repo": "JustFrederik/nllb-200-distilled-600M-ct2-int8",
        "source": "facebook/nllb-200-distilled-600M",
        "size": "~600 MB",
    },
    "nllb-1.3b": {
        "repo": "OpenNMT/nllb-200-distilled-1.3B-ct2-int8",
        "source": "facebook/nllb-200-distilled-1.3B",
        "size": "~1.4 GB",
    },
}

# MarianMT (fallback). Direções ausentes são feitas via pivot pelo inglês.
MARIAN_MODELS: dict[tuple[str, str], str] = {
    ("ar", "en"): "Helsinki-NLP/opus-mt-ar-en",
    ("en", "ar"): "Helsinki-NLP/opus-mt-en-ar",
    ("en", "pt"): "Helsinki-NLP/opus-mt-tc-big-en-pt",
    ("pt", "en"): "Helsinki-NLP/opus-mt-ROMANCE-en",
}
# Alguns modelos multilíngues do OPUS exigem um token de idioma-alvo no início.
MARIAN_TARGET_PREFIX: dict[str, str] = {
    "Helsinki-NLP/opus-mt-tc-big-en-pt": ">>por<< ",
    "Helsinki-NLP/opus-mt-en-ar": ">>ara<< ",
}


def default_home() -> Path:
    """Diretório de dados (modelos, cache, histórico). Sobrescreva com TARJIM_HOME."""
    env = os.environ.get("TARJIM_HOME")
    if env:
        return Path(env).expanduser()
    xdg = os.environ.get("XDG_DATA_HOME")
    base = Path(xdg) if xdg else Path.home() / ".local" / "share"
    return base / "tarjim"


@dataclass
class Settings:
    """Preferências do tradutor. Todos os campos têm padrões sensatos."""

    model: str = "nllb-600m"           # chave de CT2_MODELS
    home: Path = field(default_factory=default_home)
    device: str = "auto"               # "cpu", "cuda" ou "auto"
    compute_type: str = "int8"         # int8 (CPU) | int8_float16 (GPU) | float16...
    threads: int = 0                   # 0 = CTranslate2 escolhe (núcleos físicos)
    beam_size: int = 4                 # 4 é o melhor equilíbrio qualidade/velocidade
    batch_size: int = 16               # frases por lote
    max_chars_per_segment: int = 400   # segmentos longos degradam NMT; quebramos antes
    use_cache: bool = True
    save_history: bool = True
    pt_br: bool = True                 # aplica ajustes leves PT-PT -> PT-BR na saída
    fallback: bool = True              # tenta MarianMT se o principal falhar

    @property
    def models_dir(self) -> Path:
        return self.home / "models"

    @property
    def db_path(self) -> Path:
        return self.home / "tarjim.sqlite3"
