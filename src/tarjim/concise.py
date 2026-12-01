"""Modo conciso: enxuga levemente textos longos ou redundantes.

Abordagem **extrativa** e determinística (sem LLM, sem dependências):

1. Remove frases duplicadas ou quase duplicadas (similaridade de Jaccard).
2. Remove expressões de enchimento ("basicamente", "as you know", "في الواقع"...).
3. Se o texto ainda for longo, mantém as frases mais informativas (pontuação
   por frequência de termos, estilo Luhn) até ``ratio`` do original, sempre
   preservando a primeira frase e a ordem original.

É aplicado no texto-fonte, **antes** de traduzir: além de encurtar o
resultado, reduz o número de tokens processados pelo modelo (mais rápido).
Abstração generativa foi evitada de propósito — ela pode inventar fatos,
o que é inaceitável num tradutor.
"""

from __future__ import annotations

import re
from collections import Counter

from tarjim.segment import split_sentences

_FILLERS = {
    "pt": [
        r"\bbasicamente,?\s*", r"\bna verdade,?\s*", r"\bde certa forma,?\s*",
        r"\bpor assim dizer,?\s*", r"\bcomo (?:você )?(?:já )?sabe,?\s*",
        r"\bé importante (?:notar|ressaltar|destacar) que\s+", r"\bvale (?:a pena )?(?:lembrar|ressaltar) que\s+",
        r"\bou seja,?\s*", r"\btipo,\s*", r"\bmeio que\s+",
    ],
    "en": [
        r"\bbasically,?\s*", r"\bactually,?\s*", r"\bin fact,?\s*", r"\bas you (?:may )?know,?\s*",
        r"\bit is (?:important|worth) (?:to note|noting) that\s+", r"\bneedless to say,?\s*",
        r"\bkind of\s+", r"\bsort of\s+", r"\bto be honest,?\s*", r"\bat the end of the day,?\s*",
    ],
    "ar": [
        r"في الواقع[،,]?\s*", r"في الحقيقة[،,]?\s*", r"كما تعلم[،,]?\s*", r"كما هو معروف[،,]?\s*",
        r"من الجدير بالذكر أن\s*", r"بطبيعة الحال[،,]?\s*",
    ],
}
_STOP = {
    "pt": set("o a os as e é de do da dos das em no na um uma que para por com não se mais mas como foi ser está são ao".split()),
    "en": set("the a an and is are was were to of in that it for on with as at by this be have has not but or".split()),
    "ar": set("في من على إلى عن أن إن هذا هذه ذلك التي الذي و ما لا هو هي كان مع".split()),
}
_TOKEN_RE = re.compile(r"\w+", re.UNICODE)


def _tokens(sentence: str, lang: str) -> list[str]:
    stop = _STOP.get(lang, set())
    return [t for t in _TOKEN_RE.findall(sentence.lower()) if t not in stop and len(t) > 1]


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def strip_fillers(text: str, lang: str) -> str:
    for pat in _FILLERS.get(lang, []):
        text = re.sub(pat, "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s{2,}", " ", text).strip()
    return text[:1].upper() + text[1:] if text and lang != "ar" else text


def concise(text: str, lang: str, ratio: float = 0.7, min_sentences: int = 4,
            dup_threshold: float = 0.8) -> str:
    """Devolve uma versão mais enxuta de ``text`` (mesmo idioma)."""
    lines_out: list[str] = []
    for line in text.split("\n"):
        sents = [strip_fillers(s, lang) for s in split_sentences(line)]
        sents = [s for s in sents if s]

        # 1) deduplicação
        kept: list[str] = []
        kept_sets: list[set[str]] = []
        for s in sents:
            toks = set(_tokens(s, lang))
            if any(_jaccard(toks, k) >= dup_threshold for k in kept_sets):
                continue
            kept.append(s)
            kept_sets.append(toks)
        lines_out.append(" ".join(kept) if kept else "")

    # 2) seleção extrativa no texto inteiro (só se for longo)
    all_sents = [(li, s) for li, line in enumerate(lines_out) for s in split_sentences(line)]
    if len(all_sents) <= min_sentences:
        return "\n".join(lines_out).strip()

    freq = Counter(t for _, s in all_sents for t in _tokens(s, lang))
    top = max(freq.values()) if freq else 1

    def score(s: str) -> float:
        toks = _tokens(s, lang)
        if not toks:
            return 0.0
        return sum(freq[t] / top for t in toks) / (len(toks) ** 0.5)

    keep_n = max(min_sentences, round(len(all_sents) * ratio))
    ranked = sorted(range(len(all_sents)), key=lambda i: score(all_sents[i][1]), reverse=True)
    chosen = set(ranked[:keep_n]) | {0}  # sempre mantém a frase de abertura

    rebuilt: dict[int, list[str]] = {}
    for i, (li, s) in enumerate(all_sents):
        if i in chosen:
            rebuilt.setdefault(li, []).append(s)
    return "\n".join(" ".join(rebuilt[li]) for li in sorted(rebuilt)).strip()
