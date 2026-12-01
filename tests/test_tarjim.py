"""Testes unitários. Não exigem modelos baixados: usam backends falsos."""

from __future__ import annotations

import pytest

from tarjim.cleaning import clean_input, clean_output, match_terminal_punctuation, remove_repetitions, to_pt_br
from tarjim.concise import concise
from tarjim.config import Settings, normalize_lang
from tarjim.detect import detect
from tarjim.engine import Translator
from tarjim.segment import segment, split_long, split_sentences
from tarjim.storage import Store
from tarjim.subtitles import parse_srt, translate_srt, wrap_subtitle, write_srt


# ---------------------------------------------------------------- fakes
class FakeBackend:
    """Traduz de forma previsível: '[tgt] texto'. Conta as chamadas."""

    def __init__(self, name="fake"):
        self.name = name
        self.calls = 0
        self.segments_seen = 0

    def translate_batch(self, segments, src, tgt):
        self.calls += 1
        self.segments_seen += len(segments)
        return [f"[{tgt}] {s}" for s in segments]


class BrokenBackend:
    name = "broken"

    def translate_batch(self, segments, src, tgt):
        raise RuntimeError("boom")


@pytest.fixture
def translator(tmp_path):
    fake = FakeBackend()
    tr = Translator(Settings(home=tmp_path), backends=[fake], store=Store(":memory:"))
    tr.fake = fake
    return tr


# ---------------------------------------------------------------- detecção
@pytest.mark.parametrize("text,lang", [
    ("مرحبا، كيف حالك اليوم؟", "ar"),
    ("The weather is nice and we are going to the park.", "en"),
    ("O tempo está bom e nós vamos ao parque.", "pt"),
    ("Não sei", "pt"),
    ("Informação e educação", "pt"),
    ("I don't know what you're talking about", "en"),
    ("Hello Ahmed, مرحبا بك في البرازيل يا صديقي", "ar"),
])
def test_detect(text, lang):
    assert detect(text).lang == lang


def test_detect_empty_low_confidence():
    assert detect("   ").confidence == 0.0
    assert detect("12345").confidence == 0.0


def test_normalize_lang():
    assert normalize_lang("PT-BR") == "pt"
    assert normalize_lang("árabe") == "ar"
    with pytest.raises(ValueError):
        normalize_lang("fr")


# ---------------------------------------------------------------- limpeza
def test_clean_input_arabic_diacritics_and_tatweel():
    assert clean_input("مَرْحَبـــا", "ar") == "مرحبا"


def test_clean_input_whitespace_and_controls():
    assert clean_input("  olá​   mundo \r\n", "pt") == "olá mundo"


def test_remove_repetitions():
    assert remove_repetitions("o gato o gato o gato dorme") == "o gato dorme"
    assert remove_repetitions("muito muito bom") == "muito muito bom"  # ênfase legítima
    assert remove_repetitions("não não não não") == "não"


def test_clean_output_punctuation_latin():
    assert clean_output("olá , tudo bem ?", "pt") == "Olá, tudo bem?"
    assert clean_output("Hello،how are you؟", "en") == "Hello, how are you?"


def test_clean_output_arabic_punctuation():
    assert clean_output("مرحبا, كيف حالك?", "ar") == "مرحبا، كيف حالك؟"


def test_clean_output_unk():
    assert clean_output("Olá <unk> mundo", "pt") == "Olá mundo"


def test_pt_br():
    assert to_pt_br("Apanhei o autocarro com a equipa.") == "Apanhei o ônibus com a equipe."
    assert to_pt_br("Estou a trabalhar no projecto.") == "Estou trabalhando no projeto."
    assert to_pt_br("Ecrã") == "Tela"
    assert to_pt_br("equipamento") == "equipamento"  # sem alterar substrings


def test_terminal_punctuation():
    assert match_terminal_punctuation("Capítulo um", "Chapter one.", "en") == "Chapter one"
    assert match_terminal_punctuation("Where?", "أين", "ar") == "أين؟"
    assert match_terminal_punctuation("Olá.", "Hello.", "en") == "Hello."


# ---------------------------------------------------------------- segmentação
def test_split_sentences():
    assert split_sentences("Olá. Tudo bem? Sim!") == ["Olá.", "Tudo bem?", "Sim!"]
    assert split_sentences("Falei com o Dr. Silva ontem. Ele está bem.") == [
        "Falei com o Dr. Silva ontem.", "Ele está bem."]
    assert split_sentences("كيف حالك؟ أنا بخير.") == ["كيف حالك؟", "أنا بخير."]


def test_split_long():
    s = "palavra " * 100
    parts = split_long(s.strip(), 50)
    assert all(len(p) <= 50 for p in parts)
    assert " ".join(parts) == s.strip()


def test_segment_preserves_lines():
    segs = segment("Um. Dois.\n\nTrês.")
    assert segs == [["Um.", "Dois."], [], ["Três."]]


# ---------------------------------------------------------------- conciso
def test_concise_removes_duplicates_and_fillers():
    text = "Basicamente, o projeto atrasou. O projeto atrasou. Precisamos de mais tempo."
    out = concise(text, "pt")
    assert out.count("atrasou") == 1
    assert "Basicamente" not in out
    assert "Precisamos de mais tempo." in out


def test_concise_shortens_long_text():
    sents = [f"A frase número {i} fala sobre o tema {i % 3} com detalhes variados {i}." for i in range(20)]
    text = " ".join(sents)
    out = concise(text, "pt", ratio=0.5)
    assert len(out) < len(text)
    assert out.startswith(sents[0])  # mantém a abertura


def test_concise_short_text_unchanged():
    assert concise("Olá. Tudo bem?", "pt") == "Olá. Tudo bem?"


# ---------------------------------------------------------------- motor
def test_translate_basic(translator):
    r = translator.translate("Hello world.", target="pt")
    assert r.source_lang == "en" and r.target_lang == "pt"
    assert r.text == "[pt] Hello world."
    assert r.detected


def test_default_target(translator):
    assert translator.translate("مرحبا بك").target_lang == "pt"
    assert translator.translate("Olá, tudo bem com você?").target_lang == "en"
    assert translator.translate("Good morning to you").target_lang == "pt"


def test_same_language_is_identity(translator):
    r = translator.translate("Olá", target="pt", source="pt")
    assert r.text == "Olá" and translator.fake.calls == 0


def test_cache_avoids_retranslation(translator):
    translator.translate("First sentence. Second sentence.", target="pt")
    seen = translator.fake.segments_seen
    r = translator.translate("First sentence. Third sentence.", target="pt")
    assert translator.fake.segments_seen == seen + 1  # só a frase nova
    assert r.cached_segments == 1


def test_dedup_within_batch(translator):
    translator.translate("Yes. Yes. Yes.", target="pt")
    assert translator.fake.segments_seen == 1


def test_multiline_preserved(translator):
    r = translator.translate("Line one.\n\nLine two.", target="pt")
    assert r.text == "[pt] Line one.\n\n[pt] Line two."


def test_fallback(tmp_path):
    good = FakeBackend("good")
    tr = Translator(Settings(home=tmp_path), backends=[BrokenBackend(), good], store=Store(":memory:"))
    r = tr.translate("Hello there.", target="ar")
    assert r.backend == "good"


def test_all_backends_fail(tmp_path):
    tr = Translator(Settings(home=tmp_path), backends=[BrokenBackend()], store=Store(":memory:"))
    with pytest.raises(RuntimeError):
        tr.translate("Hello.", target="pt")


def test_history_recorded(translator):
    translator.translate("Good night.", target="ar")
    h = translator.store.history()
    assert len(h) == 1 and h[0]["target_lang"] == "ar"


def test_translate_many_batches_by_direction(translator):
    res = translator.translate_many(["Good morning.", "Thank you.", "See you."], target="pt")
    assert [r.text for r in res] == ["[pt] Good morning.", "[pt] Thank you.", "[pt] See you."]
    assert translator.fake.calls == 1


# ---------------------------------------------------------------- storage
def test_store_export(tmp_path):
    st = Store(tmp_path / "db.sqlite3")
    st.add_history("en", "pt", "Hi", "Oi")
    assert st.export_history_json(tmp_path / "h.json") == 1
    assert "Oi" in (tmp_path / "h.json").read_text(encoding="utf-8")
    assert st.clear_history() == 1


# ---------------------------------------------------------------- legendas
SRT = """1
00:00:01,000 --> 00:00:03,000
Hello there.
How are you?

2
00:00:04,000 --> 00:00:06,000
<i>I'm fine.</i>
"""


def test_parse_write_roundtrip():
    cues = parse_srt(SRT)
    assert len(cues) == 2
    assert cues[0].text == "Hello there. How are you?"
    assert "00:00:04,000 --> 00:00:06,000" in write_srt(cues)


def test_wrap_subtitle():
    lines = wrap_subtitle("Esta é uma legenda bastante longa que precisa ser dividida em duas linhas.")
    assert len(lines) == 2 and all(len(line) <= 42 for line in lines)


def test_translate_srt(translator):
    out, src, tgt = translate_srt(SRT, translator, target="pt")
    assert (src, tgt) == ("en", "pt")
    assert "00:00:01,000 --> 00:00:03,000" in out
    assert "<i>[pt] I'm fine.</i>" in out
