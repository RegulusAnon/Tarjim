"""Leitura, tradução e escrita de legendas .srt.

Preserva numeração e tempos; traduz o texto de cada bloco como uma unidade
(as linhas de um bloco são unidas antes da tradução — quebrar a frase no meio
destrói a qualidade) e depois rebalanceia em até 2 linhas de ~42 caracteres,
o padrão de legibilidade usado por Netflix/BBC. Tags simples (<i>, <b>,
{\\an8}) são preservadas quando envolvem o bloco inteiro.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_TIME_RE = re.compile(r"\d{1,2}:\d{2}:\d{2}[,.]\d{1,3}\s*-->\s*\d{1,2}:\d{2}:\d{2}[,.]\d{1,3}.*")
_WRAP_TAG_RE = re.compile(r"^((?:\{\\[^}]*\})*)(<([ibu])>)?(.*?)(</\3>)?$", re.DOTALL)


@dataclass
class Cue:
    index: int
    timing: str
    lines: list[str]

    @property
    def text(self) -> str:
        return " ".join(line.strip() for line in self.lines if line.strip())


def parse_srt(content: str) -> list[Cue]:
    content = content.lstrip("﻿").replace("\r\n", "\n").replace("\r", "\n")
    cues: list[Cue] = []
    for block in re.split(r"\n\s*\n", content.strip()):
        lines = block.split("\n")
        if len(lines) >= 2 and _TIME_RE.match(lines[1].strip()):
            idx = int(lines[0].strip()) if lines[0].strip().isdigit() else len(cues) + 1
            cues.append(Cue(idx, lines[1].strip(), lines[2:]))
        elif lines and _TIME_RE.match(lines[0].strip()):  # bloco sem número
            cues.append(Cue(len(cues) + 1, lines[0].strip(), lines[1:]))
    return cues


def write_srt(cues: list[Cue]) -> str:
    return "\n\n".join(f"{c.index}\n{c.timing}\n" + "\n".join(c.lines) for c in cues) + "\n"


def wrap_subtitle(text: str, width: int = 42) -> list[str]:
    """Divide em no máximo 2 linhas, o mais equilibradas possível."""
    if len(text) <= width:
        return [text]
    words = text.split()
    best, best_cost = [text], float("inf")
    for i in range(1, len(words)):
        a, b = " ".join(words[:i]), " ".join(words[i:])
        cost = abs(len(a) - len(b)) + (1000 if max(len(a), len(b)) > width else 0)
        # Prefere quebrar após pontuação.
        if a[-1] in ",.;:!?،؛؟":
            cost -= 5
        if cost < best_cost:
            best, best_cost = [a, b], cost
    return best


def _split_tags(text: str) -> tuple[str, str, str]:
    m = _WRAP_TAG_RE.match(text)
    if not m or (m.group(2) and not m.group(5)):
        return "", text, ""
    pre = (m.group(1) or "") + (m.group(2) or "")
    return pre, m.group(4), m.group(5) or ""


def translate_srt(content: str, translator, target: str | None = None, source: str | None = None,
                  width: int = 42) -> tuple[str, str, str]:
    """Traduz um .srt inteiro em lote. Retorna (srt_traduzido, origem, destino)."""
    cues = parse_srt(content)
    if not cues:
        raise ValueError("Nenhuma legenda válida encontrada no arquivo.")
    sample = " ".join(c.text for c in cues[:50])
    src, tgt, _, _ = translator.resolve_langs(sample, source, target)

    parts = [_split_tags(c.text) for c in cues]
    # Remove tags internas restantes para não confundir o modelo.
    bodies = [re.sub(r"<[^>]+>|\{\\[^}]*\}", "", body).strip() for _, body, _ in parts]
    results = translator.translate_many(bodies, target=tgt, source=src)
    for cue, (pre, _, post), res in zip(cues, parts, results):
        lines = wrap_subtitle(res.text, width) if res.text else [""]
        if pre or post:
            lines[0] = pre + lines[0]
            lines[-1] = lines[-1] + post
        cue.lines = lines
    return write_srt(cues), src, tgt
