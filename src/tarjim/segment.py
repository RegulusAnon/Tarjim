"""Segmentação de texto em frases e blocos.

Modelos NMT são treinados em frases. Traduzir um parágrafo inteiro de uma
vez aumenta a chance de omissões/alucinações e o custo (atenção é O(n²)).
Por isso: parágrafos -> frases -> lotes. A estrutura de parágrafos é
preservada na saída.
"""

from __future__ import annotations

import re

# Fim de frase: . ! ? … e equivalentes árabes (؟ ۔), seguidos de espaço.
# Evita quebrar em abreviações comuns ("Sr.", "Dr.", "e.g.", "etc.").
_ABBREV = {
    "sr", "sra", "dr", "dra", "prof", "profa", "etc", "ex", "vs", "mr", "mrs", "ms",
    "st", "jr", "e.g", "i.e", "p.ex", "av", "nº", "pág",
}
_SENT_END_RE = re.compile(r"(?<=[.!?…؟۔])[\"'”»)]*\s+")


def split_sentences(paragraph: str) -> list[str]:
    """Divide um parágrafo em frases, respeitando abreviações simples."""
    paragraph = paragraph.strip()
    if not paragraph:
        return []
    parts: list[str] = []
    start = 0
    for m in _SENT_END_RE.finditer(paragraph):
        candidate = paragraph[start : m.start()].strip()
        last_word = candidate.rsplit(" ", 1)[-1].rstrip(".").lower()
        if last_word in _ABBREV or (len(last_word) == 1 and last_word.isalpha()):
            continue  # provavelmente abreviação/inicial
        if candidate:
            parts.append(candidate)
        start = m.end()
    tail = paragraph[start:].strip()
    if tail:
        parts.append(tail)
    return parts


def split_long(sentence: str, max_chars: int) -> list[str]:
    """Quebra frases muito longas em vírgulas/ponto-e-vírgula, depois por espaço."""
    if len(sentence) <= max_chars:
        return [sentence]
    pieces = re.split(r"(?<=[,;:،؛])\s+", sentence)
    out: list[str] = []
    buf = ""
    for p in pieces:
        if len(p) > max_chars:  # sem pontuação útil: corta por palavras
            if buf:
                out.append(buf)
                buf = ""
            words, cur = p.split(), ""
            for w in words:
                if cur and len(cur) + 1 + len(w) > max_chars:
                    out.append(cur)
                    cur = w
                else:
                    cur = f"{cur} {w}".strip()
            if cur:
                out.append(cur)
            continue
        if buf and len(buf) + 1 + len(p) > max_chars:
            out.append(buf)
            buf = p
        else:
            buf = f"{buf} {p}".strip()
    if buf:
        out.append(buf)
    return out


def segment(text: str, max_chars: int = 400) -> list[list[str]]:
    """Texto -> lista de parágrafos, cada um uma lista de segmentos traduzíveis."""
    # Cada linha vira um "parágrafo"; linhas vazias são mantidas como [] para
    # que a saída preserve exatamente a mesma quebra de linhas da entrada.
    paragraphs = text.split("\n")
    result: list[list[str]] = []
    for para in paragraphs:
        segs: list[str] = []
        for sent in split_sentences(para):
            segs.extend(split_long(sent, max_chars))
        result.append(segs)
    return result
