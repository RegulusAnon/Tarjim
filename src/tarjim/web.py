"""Interface web local e leve (Gradio). Instale com: pip install 'tarjim[web]'.

Roda em http://127.0.0.1:7860 — nada sai da sua máquina (a menos que use --share).
"""

from __future__ import annotations

import tempfile
from datetime import datetime
from pathlib import Path

from tarjim.config import Settings
from tarjim.engine import Translator

_LANG_CHOICES = [("Detectar", "auto"), ("Árabe", "ar"), ("Inglês", "en"), ("Português (BR)", "pt")]
_TARGET_CHOICES = [c for c in _LANG_CHOICES if c[1] != "auto"]


def build_app(translator: Translator):
    try:
        import gradio as gr
    except ImportError as e:
        raise SystemExit("Interface web requer: pip install 'tarjim[web]'") from e

    def do_translate(text, src, tgt, concise):
        if not text or not text.strip():
            return "", ""
        res = translator.translate(text, tgt, src, concise=concise)
        info = (f"{res.source_lang} → {res.target_lang} · {res.backend} · {res.seconds:.2f}s"
                + (f" · detectado ({res.confidence:.0%})" if res.detected else ""))
        if res.warnings:
            info += " · ⚠ " + " ".join(res.warnings)
        return res.text, info

    def do_file(file, src, tgt, concise):
        if file is None:
            return None, ""
        path = Path(file if isinstance(file, str) else file.name)
        content = path.read_text(encoding="utf-8-sig")
        if path.suffix.lower() == ".srt":
            from tarjim.subtitles import translate_srt
            out, s, t = translate_srt(content, translator, tgt, src)
            suffix = f".{t}.srt"
        else:
            res = translator.translate(content, tgt, src, concise=concise)
            out, s, t, suffix = res.text, res.source_lang, res.target_lang, f".{res.target_lang}.txt"
        dest = Path(tempfile.mkdtemp()) / (path.stem + suffix)
        dest.write_text(out, encoding="utf-8")
        return str(dest), f"{s} → {t} · {path.name}"

    def load_history():
        if not translator.store:
            return []
        return [[datetime.fromtimestamp(r["created"]).strftime("%d/%m %H:%M"),
                 f"{r['source_lang']}→{r['target_lang']}", r["source"][:200], r["result"][:200]]
                for r in translator.store.history(50)]

    with gr.Blocks(title="tarjim — tradutor offline") as app:
        gr.Markdown("## ترجم **tarjim** — Árabe ↔ Inglês ↔ Português (offline)")
        with gr.Row():
            src = gr.Dropdown(_LANG_CHOICES, value="auto", label="De")
            tgt = gr.Dropdown(_TARGET_CHOICES, value="en", label="Para")
            concise = gr.Checkbox(label="Modo conciso", value=False)
        with gr.Tab("Texto"):
            with gr.Row():
                inp = gr.Textbox(lines=8, label="Texto original", rtl=False)
                out = gr.Textbox(lines=8, label="Tradução", show_copy_button=True)
            info = gr.Markdown()
            btn = gr.Button("Traduzir", variant="primary")
            btn.click(do_translate, [inp, src, tgt, concise], [out, info])
            inp.submit(do_translate, [inp, src, tgt, concise], [out, info])
        with gr.Tab("Arquivo (.txt / .srt)"):
            f_in = gr.File(file_types=[".txt", ".srt"], label="Arquivo")
            f_btn = gr.Button("Traduzir arquivo", variant="primary")
            f_out = gr.File(label="Resultado")
            f_info = gr.Markdown()
            f_btn.click(do_file, [f_in, src, tgt, concise], [f_out, f_info])
        with gr.Tab("Histórico"):
            table = gr.Dataframe(headers=["Quando", "Direção", "Original", "Tradução"], wrap=True)
            gr.Button("Atualizar").click(load_history, None, table)
            app.load(load_history, None, table)
    return app


def launch(settings: Settings | None = None, port: int = 7860, share: bool = False) -> None:
    translator = Translator(settings or Settings())
    build_app(translator).queue().launch(server_name="127.0.0.1", server_port=port, share=share)
