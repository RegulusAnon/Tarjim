"""Interface de linha de comando.

Exemplos::

    tarjim "Bom dia, tudo bem?"                 # detecta pt -> traduz para en
    tarjim "مرحبا بكم" --to pt                  # árabe -> português
    tarjim -f artigo.txt --to ar -o artigo.ar.txt
    tarjim -f filme.srt --to pt                 # gera filme.pt.srt
    echo "Hello world" | tarjim --to ar --copy
    tarjim                                      # modo interativo
    tarjim history -n 10 | tarjim download | tarjim web | tarjim cache --clear
"""

from __future__ import annotations

import argparse
import logging
import sys
from datetime import datetime
from pathlib import Path

from tarjim import __version__
from tarjim.config import CT2_MODELS, LANGS, Settings

SUBCOMMANDS = {"history", "download", "web", "cache", "langs"}


def _settings(args) -> Settings:
    s = Settings()
    if getattr(args, "model", None):
        s.model = args.model
    if getattr(args, "device", None):
        s.device = args.device
    if getattr(args, "beam", None):
        s.beam_size = args.beam
    if getattr(args, "threads", None) is not None:
        s.threads = args.threads
    if getattr(args, "no_cache", False):
        s.use_cache = False
    if getattr(args, "no_history", False):
        s.save_history = False
    if getattr(args, "no_fallback", False):
        s.fallback = False
    if getattr(args, "pt_pt", False):
        s.pt_br = False
    return s


def _add_common(p: argparse.ArgumentParser) -> None:
    p.add_argument("--model", choices=list(CT2_MODELS), help="modelo NLLB (padrão: nllb-600m)")
    p.add_argument("--device", choices=["auto", "cpu", "cuda"], help="dispositivo (padrão: auto)")


def build_translate_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="tarjim",
        description="Tradutor offline Árabe ↔ Inglês ↔ Português (BR). "
                    "Subcomandos: history, download, web, cache, langs.",
    )
    p.add_argument("text", nargs="*", help="texto a traduzir (ou use -f / stdin)")
    p.add_argument("-t", "--to", dest="target", help="idioma de destino: ar, en, pt")
    p.add_argument("-s", "--from", dest="source", default="auto", help="idioma de origem (padrão: auto)")
    p.add_argument("-f", "--file", type=Path, help="arquivo .txt ou .srt")
    p.add_argument("-o", "--output", type=Path, help="arquivo de saída")
    p.add_argument("-c", "--concise", action="store_true", help="modo conciso (enxuga texto longo/redundante)")
    p.add_argument("--copy", action="store_true", help="copiar resultado para a área de transferência")
    p.add_argument("--beam", type=int, help="beam size (1 = mais rápido, 4 = padrão)")
    p.add_argument("--threads", type=int, help="threads de CPU (0 = automático)")
    p.add_argument("--no-cache", action="store_true", help="não usar cache")
    p.add_argument("--no-history", action="store_true", help="não salvar no histórico")
    p.add_argument("--no-fallback", action="store_true", help="desativar fallback MarianMT")
    p.add_argument("--pt-pt", action="store_true", help="não converter PT-PT -> PT-BR")
    p.add_argument("-v", "--verbose", action="store_true", help="mostrar detalhes (idioma, tempo, backend)")
    p.add_argument("--version", action="version", version=f"tarjim {__version__}")
    _add_common(p)
    return p


def _info(res) -> str:
    return (f"[{res.source_lang}→{res.target_lang} | {res.backend} | {res.seconds:.2f}s | "
            f"cache {res.cached_segments}/{res.total_segments}"
            + (f" | detectado {res.confidence:.0%}" if res.detected else "") + "]")


def _emit(text: str, args) -> None:
    if args.output:
        args.output.write_text(text, encoding="utf-8")
        print(f"✔ Salvo em {args.output}", file=sys.stderr)
    else:
        print(text)
    if args.copy:
        from tarjim.clipboard import copy
        ok = copy(text)
        print("✔ Copiado." if ok else "✘ Não foi possível copiar (instale pyperclip ou xclip).",
              file=sys.stderr)


def run_translate(argv: list[str]) -> int:
    args = build_translate_parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING,
                        format="%(levelname)s: %(message)s")
    from tarjim.engine import Translator
    tr = Translator(_settings(args))

    # Arquivo .srt / .txt
    if args.file:
        if not args.file.exists():
            print(f"Arquivo não encontrado: {args.file}", file=sys.stderr)
            return 2
        content = args.file.read_text(encoding="utf-8-sig")
        if args.file.suffix.lower() == ".srt":
            from tarjim.subtitles import translate_srt
            out, src, tgt = translate_srt(content, tr, args.target, args.source)
            if not args.output:
                args.output = args.file.with_suffix(f".{tgt}.srt")
            _emit(out, args)
            return 0
        res = tr.translate(content, args.target, args.source, concise=args.concise)
        if args.verbose:
            print(_info(res), file=sys.stderr)
        _emit(res.text, args)
        return 0

    text = " ".join(args.text)
    if not text and not sys.stdin.isatty():
        text = sys.stdin.read()
    if text.strip():
        res = tr.translate(text, args.target, args.source, concise=args.concise)
        for w in res.warnings:
            print(f"⚠ {w}", file=sys.stderr)
        if args.verbose:
            print(_info(res), file=sys.stderr)
        _emit(res.text, args)
        return 0

    return interactive(tr, args)


def interactive(tr, args) -> int:
    """REPL: digite texto; comandos começam com ':'."""
    target = args.target
    concise = args.concise
    print(f"tarjim {__version__} — modo interativo. Idiomas: ar, en, pt.")
    print("Comandos: :to <ar|en|pt|auto>  :concise  :copy  :sair\n")
    last = ""
    while True:
        try:
            line = input(f"[{target or 'auto'}{' · conciso' if concise else ''}] › ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if not line:
            continue
        if line in (":q", ":quit", ":sair", ":exit"):
            return 0
        if line.startswith(":to"):
            val = line[3:].strip() or "auto"
            target = None if val == "auto" else val
            continue
        if line == ":concise":
            concise = not concise
            continue
        if line == ":copy":
            from tarjim.clipboard import copy
            print("✔ Copiado." if last and copy(last) else "✘ Nada para copiar.")
            continue
        try:
            res = tr.translate(line, target, None, concise=concise)
        except Exception as e:  # noqa: BLE001
            print(f"✘ {e}")
            continue
        last = res.text
        print(f"{res.text}\n  {_info(res)}")


def run_subcommand(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="tarjim")
    sub = p.add_subparsers(dest="cmd", required=True)

    h = sub.add_parser("history", help="mostrar/limpar/exportar histórico")
    h.add_argument("-n", type=int, default=20)
    h.add_argument("-q", "--search")
    h.add_argument("--clear", action="store_true")
    h.add_argument("--export", type=Path, help="exportar para JSON")

    d = sub.add_parser("download", help="baixar o modelo para uso offline")
    _add_common(d)
    d.add_argument("--fallback", action="store_true", help="também baixar os modelos MarianMT")

    w = sub.add_parser("web", help="abrir interface web local (Gradio)")
    _add_common(w)
    w.add_argument("--port", type=int, default=7860)
    w.add_argument("--share", action="store_true", help="link público temporário do Gradio")

    c = sub.add_parser("cache", help="informações / limpar cache")
    c.add_argument("--clear", action="store_true")

    sub.add_parser("langs", help="listar idiomas e modelos")
    args = p.parse_args(argv)
    s = _settings(args)

    if args.cmd == "langs":
        for k, v in LANGS.items():
            print(f"  {k}  {v['name']:<16} ({v['nllb']})")
        print("\nModelos:")
        for k, v in CT2_MODELS.items():
            print(f"  {k:<10} {v['size']:<9} {v['source']}")
        return 0

    if args.cmd == "download":
        from tarjim.backends import download_model
        path = download_model(s)
        print(f"✔ Modelo {s.model} pronto em {path}")
        if args.fallback:
            from tarjim.backends import MarianBackend
            from tarjim.config import MARIAN_MODELS
            mb = MarianBackend(s)
            for repo in MARIAN_MODELS.values():
                mb._load(repo)
                print(f"✔ {repo}")
        return 0

    if args.cmd == "web":
        from tarjim.web import launch
        launch(s, port=args.port, share=args.share)
        return 0

    from tarjim.storage import Store
    store = Store(s.db_path)
    if args.cmd == "cache":
        if args.clear:
            print(f"✔ {store.cache_clear()} entradas removidas.")
        else:
            print(f"Cache: {store.cache_size()} segmentos em {s.db_path}")
        return 0

    if args.cmd == "history":
        if args.clear:
            print(f"✔ {store.clear_history()} registros removidos.")
            return 0
        if args.export:
            print(f"✔ {store.export_history_json(args.export)} registros exportados para {args.export}")
            return 0
        for row in reversed(store.history(args.n, args.search)):
            when = datetime.fromtimestamp(row["created"]).strftime("%d/%m %H:%M")
            src = row["source"].replace("\n", " ")[:70]
            out = row["result"].replace("\n", " ")[:70]
            print(f"#{row['id']} {when} {row['source_lang']}→{row['target_lang']}\n  {src}\n  ⮑ {out}")
        return 0
    return 1


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    # Garante UTF-8 no terminal (Windows usa cp1252 por padrão e quebra o árabe).
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    if argv and argv[0] in SUBCOMMANDS:
        return run_subcommand(argv)
    try:
        return run_translate(argv)
    except RuntimeError as e:
        print(f"✘ {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
