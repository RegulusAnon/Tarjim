"""Limpeza de entrada e pós-processamento da saída.

Modelos NMT ocasionalmente produzem artefatos: tokens ``<unk>``, frases
repetidas em loop (comum no NLLB com entradas curtas), espaços antes de
pontuação, aspas/pontuação do idioma errado. Este módulo corrige isso de
forma conservadora — nunca reescreve o conteúdo, só a forma.
"""

from __future__ import annotations

import re
import unicodedata

# --- entrada ----------------------------------------------------------------

_CTRL_RE = re.compile(r"[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F​‎‏﻿]")
_TATWEEL_RE = re.compile("ـ+")  # alongamento decorativo árabe (ـ)
_ARABIC_DIACRITICS_RE = re.compile(r"[ً-ٰٟ]")  # harakat


def clean_input(text: str, lang: str | None = None) -> str:
    """Normaliza texto de entrada antes da tradução."""
    text = unicodedata.normalize("NFC", text)
    text = _CTRL_RE.sub("", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if lang == "ar":
        # Tatweel e harakat raramente mudam o sentido e confundem o tokenizer.
        text = _TATWEEL_RE.sub("", text)
        text = _ARABIC_DIACRITICS_RE.sub("", text)
    text = re.sub(r"[ \t]+", " ", text)
    return text.strip()


# --- saída ------------------------------------------------------------------

_SPACE_BEFORE_PUNCT = re.compile(r"\s+([,.;:!?%)\]}…،؛؟])")
_SPACE_AFTER_OPEN = re.compile(r"([(\[{])\s+")
_MULTI_PUNCT = re.compile(r"([!?.,;:،؛؟])\1{2,}")
_UNK_RE = re.compile(r"<unk>|⁇|�")

# Ajustes léxicos PT-PT -> PT-BR. O NLLB foi treinado com dados mistos de
# português e às vezes escolhe a variante europeia. Lista curta, segura,
# sempre com fronteira de palavra para não alterar substrings.
PT_BR_LEXICON: dict[str, str] = {
    "autocarro": "ônibus", "autocarros": "ônibus",
    "comboio": "trem", "comboios": "trens",
    "telemóvel": "celular", "telemóveis": "celulares",
    "ecrã": "tela", "ecrãs": "telas",
    "equipa": "equipe", "equipas": "equipes",
    "utilizador": "usuário", "utilizadores": "usuários",
    "utilizar": "usar", "ficheiro": "arquivo", "ficheiros": "arquivos",
    "registo": "registro", "registos": "registros",
    "facto": "fato", "factos": "fatos", "contacto": "contato", "contactos": "contatos",
    "projecto": "projeto", "projectos": "projetos", "objectivo": "objetivo",
    "objectivos": "objetivos", "actual": "atual", "actualmente": "atualmente",
    "pequeno-almoço": "café da manhã", "casa de banho": "banheiro",
    "rapariga": "garota", "raparigas": "garotas", "frigorífico": "geladeira",
    "económico": "econômico", "económica": "econômica", "génio": "gênio",
    "electrónico": "eletrônico", "electrónica": "eletrônica",
    "secção": "seção", "acção": "ação", "acções": "ações", "direcção": "direção",
}
_PT_BR_RE = re.compile(
    r"\b(" + "|".join(sorted(map(re.escape, PT_BR_LEXICON), key=len, reverse=True)) + r")\b",
    re.IGNORECASE,
)
# Construção progressiva europeia: "estou a fazer" -> "estou fazendo".
_PT_PROGRESSIVE = re.compile(
    r"\b(estou|está|estás|estamos|estão|estava|estavam|estive|esteve)\s+a\s+([a-zç]+?)(ar|er|ir)\b",
    re.IGNORECASE,
)
_GERUND = {"ar": "ando", "er": "endo", "ir": "indo"}


def _match_case(src: str, repl: str) -> str:
    if src.isupper():
        return repl.upper()
    if src[:1].isupper():
        return repl[:1].upper() + repl[1:]
    return repl


def to_pt_br(text: str) -> str:
    """Aplica ajustes leves e seguros de PT-PT para PT-BR."""
    text = _PT_BR_RE.sub(lambda m: _match_case(m.group(0), PT_BR_LEXICON[m.group(0).lower()]), text)
    text = _PT_PROGRESSIVE.sub(lambda m: f"{m.group(1)} {m.group(2)}{_GERUND[m.group(3).lower()]}", text)
    return text


def remove_repetitions(text: str, max_ngram: int = 6) -> str:
    """Remove repetições em loop ("o gato o gato o gato" -> "o gato").

    Procura n-gramas de palavras repetidos consecutivamente 3+ vezes,
    ou frases inteiras duplicadas em sequência.
    """
    words = text.split(" ")
    changed = True
    while changed:
        changed = False
        for n in range(1, max_ngram + 1):
            i = 0
            out: list[str] = []
            while i < len(words):
                chunk = words[i : i + n]
                reps = 1
                while words[i + reps * n : i + (reps + 1) * n] == chunk and len(chunk) == n:
                    reps += 1
                # 1 palavra: só colapsa se repetida 3+ vezes ("muito muito" é legítimo).
                threshold = 3 if n == 1 else 2
                if reps >= threshold:
                    out.extend(chunk)
                    i += reps * n
                    changed = True
                else:
                    out.append(words[i])
                    i += 1
            words = out
    return " ".join(words)


def clean_output(text: str, lang: str, pt_br: bool = True) -> str:
    """Pós-processa a tradução para o idioma ``lang``."""
    text = unicodedata.normalize("NFC", text)
    text = _UNK_RE.sub("", text)
    text = remove_repetitions(text)
    text = re.sub(r"[ \t]+", " ", text)
    text = _SPACE_BEFORE_PUNCT.sub(r"\1", text)
    text = _SPACE_AFTER_OPEN.sub(r"\1", text)
    text = _MULTI_PUNCT.sub(r"\1", text)

    if lang == "ar":
        # Pontuação árabe correta: vírgula ، ponto-e-vírgula ؛ interrogação ؟
        text = re.sub(r"(?<=[؀-ۿ\s]),", "،", text)
        text = re.sub(r"(?<=[؀-ۿ\s]);", "؛", text)
        text = re.sub(r"(?<=[؀-ۿ\s])\?", "؟", text)
    else:
        # Pontuação árabe em texto latino -> equivalentes latinos.
        text = text.replace("،", ",").replace("؛", ";").replace("؟", "?")
        # Garante espaço após pontuação quando seguida de letra ("Olá,tudo").
        text = re.sub(r"([,;:!?])(?=[A-Za-zÀ-ÿ])", r"\1 ", text)
        text = re.sub(r"(?<=[a-zà-ÿ])\.(?=[A-ZÀ-Ý])", ". ", text)
        if lang == "pt" and pt_br:
            text = to_pt_br(text)

    # Capitaliza o início se a fonte não for árabe e a frase começar minúscula.
    if lang != "ar" and text[:1].islower():
        text = text[:1].upper() + text[1:]
    return text.strip()


def match_terminal_punctuation(source: str, translated: str, lang: str) -> str:
    """Se a fonte termina sem ponto final, evita que a tradução invente um
    (comum em títulos/legendas); se termina com '?', garante a interrogação."""
    s = source.rstrip()
    t = translated.rstrip()
    if not s or not t:
        return translated
    q = "؟" if lang == "ar" else "?"
    if s[-1] in "?؟" and t[-1] not in "?؟":
        return t.rstrip(".") + q
    if s[-1] not in ".!?؟…:;\"')»" and t[-1] == "." and not t.endswith("..."):
        return t[:-1]
    return translated
