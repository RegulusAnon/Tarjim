"""Detecção automática de idioma (ar / en / pt) sem dependências.

Por que não usar langdetect/fastText? Só precisamos distinguir 3 idiomas, e
dois sinais resolvem isso com precisão alta e custo ~0:

1. **Escrita**: a proporção de letras no bloco Unicode árabe decide "ar".
2. **Inglês x português**: pontuação por palavras funcionais frequentes
   (stopwords) + diacríticos típicos do português (ã, õ, ç, á, ê...).

Para textos muito curtos e ambíguos (ex.: "OK", "Netflix"), devolvemos o
idioma com melhor pontuação e uma confiança baixa — a CLI avisa o usuário.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_ARABIC_RE = re.compile(r"[؀-ۿݐ-ݿࢠ-ࣿﭐ-﷿ﹰ-﻿]")
_LATIN_RE = re.compile(r"[A-Za-zÀ-ÿ]")
_WORD_RE = re.compile(r"[a-zà-ÿ']+")
_PT_CHARS = set("ãõçáéíóúâêôà")

_EN_WORDS = frozenset(
    """the and is are was were be been to of in that it for on with as at by
    this have has had not but or from they you he she we i what which there
    their will would can could an if do does did your my me so about just
    than then them these those who how when where why""".split()
)
_PT_WORDS = frozenset(
    """o a os as e é de do da dos das em no na nos nas um uma uns umas que
    para por com não se mais mas como foi ser está são eu você ele ela nós
    eles elas isso isto esse essa este esta meu minha seu sua ao aos pelo
    pela tem muito também já quando onde porque obrigado obrigada olá oi
    tudo bem bom boa dia noite tchau sim""".split()
)


@dataclass(frozen=True)
class Detection:
    lang: str          # "ar" | "en" | "pt"
    confidence: float  # 0..1


def detect(text: str) -> Detection:
    """Detecta o idioma de ``text`` e devolve idioma + confiança."""
    if not text or not text.strip():
        return Detection("en", 0.0)

    arabic = len(_ARABIC_RE.findall(text))
    latin = len(_LATIN_RE.findall(text))
    letters = arabic + latin
    if letters == 0:
        return Detection("en", 0.0)
    if arabic / letters >= 0.5:
        return Detection("ar", round(min(1.0, 0.6 + 0.4 * arabic / letters), 3))

    lower = text.lower()
    words = _WORD_RE.findall(lower)
    en = sum(1 for w in words if w in _EN_WORDS)
    pt = sum(1 for w in words if w in _PT_WORDS)
    # Diacríticos portugueses são um sinal forte (inglês quase nunca os usa).
    pt += 1.5 * sum(1 for ch in lower if ch in _PT_CHARS)
    # Sufixos característicos.
    pt += 0.5 * sum(1 for w in words if w.endswith(("ção", "ções", "mente", "ão", "inho", "inha")))
    en += 0.5 * sum(1 for w in words if w.endswith(("ing", "tion", "ly", "'s", "n't")))

    total = en + pt
    if total == 0:
        return Detection("en", 0.2)
    lang = "pt" if pt > en else "en"
    margin = abs(pt - en) / total
    # Confiança cresce com a margem e com a quantidade de evidência.
    confidence = min(1.0, 0.5 + 0.5 * margin) * min(1.0, total / 3)
    return Detection(lang, round(confidence, 3))


def detect_language(text: str) -> str:
    """Atalho: devolve apenas o código do idioma."""
    return detect(text).lang
