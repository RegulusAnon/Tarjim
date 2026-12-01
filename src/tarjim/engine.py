"""Motor de tradução: orquestra detecção, limpeza, segmentação, cache,
batching, fallback e histórico.

Fluxo de ``Translator.translate``::

    texto -> detectar idioma -> limpar -> [conciso] -> segmentar em frases
          -> consultar cache -> traduzir só o que falta (em lote)
          -> pós-processar -> remontar parágrafos -> salvar cache/histórico
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field

from tarjim.backends import Backend, BackendUnavailable, CT2NllbBackend, MarianBackend
from tarjim.cleaning import clean_input, clean_output, match_terminal_punctuation
from tarjim.concise import concise as make_concise
from tarjim.config import Settings, normalize_lang
from tarjim.detect import detect
from tarjim.segment import segment
from tarjim.storage import Store

log = logging.getLogger("tarjim")


@dataclass
class TranslationResult:
    text: str
    source_lang: str
    target_lang: str
    detected: bool = False
    confidence: float = 1.0
    backend: str = ""
    seconds: float = 0.0
    cached_segments: int = 0
    total_segments: int = 0
    warnings: list[str] = field(default_factory=list)

    def __str__(self) -> str:
        return self.text


class Translator:
    """Ponto de entrada principal.

    ``backends`` permite injetar backends próprios (usado nos testes). Por
    padrão: CTranslate2/NLLB e, se ``settings.fallback``, MarianMT.
    Backends são inicializados sob demanda, na primeira tradução.
    """

    def __init__(self, settings: Settings | None = None, backends: list[Backend] | None = None,
                 store: Store | None = None):
        self.settings = settings or Settings()
        self._backends = backends
        self._loaded: dict[str, Backend] = {}
        self._unavailable: set[str] = set()
        if store is not None:
            self.store = store
        elif self.settings.use_cache or self.settings.save_history:
            self.store = Store(self.settings.db_path)
        else:
            self.store = None

    # ------------------------------------------------------------ backends
    def _iter_backends(self):
        """Gera backends em ordem de preferência, instanciando sob demanda.

        O fallback (MarianMT + PyTorch) só é carregado se o principal falhar
        ou não estiver disponível — economiza RAM e tempo de inicialização.
        """
        if self._backends is not None:  # backends injetados
            yield from self._backends
            return
        factories = [("ct2", lambda: CT2NllbBackend(self.settings))]
        if self.settings.fallback:
            factories.append(("marian", lambda: MarianBackend(self.settings)))
        for key, factory in factories:
            if key in self._unavailable:
                continue
            if key not in self._loaded:
                try:
                    self._loaded[key] = factory()
                except BackendUnavailable as e:
                    log.warning("Backend %s indisponível: %s", key, e)
                    self._unavailable.add(key)
                    continue
            yield self._loaded[key]

    def _run(self, segments: list[str], src: str, tgt: str) -> tuple[list[str], str]:
        """Traduz com o primeiro backend que funcionar (fallback inteligente)."""
        errors = []
        for backend in self._iter_backends():
            try:
                out = backend.translate_batch(segments, src, tgt)
                if len(out) != len(segments):
                    raise RuntimeError("número de saídas difere da entrada")
                # Saída vazia para entrada não vazia é falha silenciosa: tenta o próximo.
                if any(s.strip() and not o.strip() for s, o in zip(segments, out)):
                    raise RuntimeError("tradução vazia")
                return out, backend.name
            except Exception as e:  # noqa: BLE001 - qualquer falha aciona o fallback
                log.warning("Falha em %s: %s — tentando fallback", backend.name, e)
                errors.append(f"{backend.name}: {e}")
        raise RuntimeError("Nenhum backend conseguiu traduzir. " + (" | ".join(errors) or
                           "Instale as dependências e rode: tarjim download"))

    # ------------------------------------------------------------ cache
    def _cache_prefix(self, src: str, tgt: str) -> tuple[str, ...]:
        s = self.settings
        return (s.model, src, tgt, str(s.beam_size), str(s.pt_br))

    def translate_segments(self, segments: list[str], src: str, tgt: str) -> tuple[list[str], str, int]:
        """Traduz uma lista de segmentos usando cache + lote. Retorna (saídas, backend, hits)."""
        if src == tgt:
            return list(segments), "identity", 0
        prefix = self._cache_prefix(src, tgt)
        keys = [Store.cache_key(*prefix, s) for s in segments]
        cached = self.store.cache_get_many(keys) if (self.store and self.settings.use_cache) else {}

        # Deduplica: frases repetidas (comuns em legendas) são traduzidas uma vez.
        todo: dict[str, str] = {}
        for k, s in zip(keys, segments):
            if k not in cached and s.strip():
                todo.setdefault(k, s)

        backend_name = "cache"
        new: dict[str, str] = {}
        if todo:
            raw, backend_name = self._run(list(todo.values()), src, tgt)
            for (k, s), r in zip(todo.items(), raw):
                new[k] = match_terminal_punctuation(s, clean_output(r, tgt, self.settings.pt_br), tgt)
            if self.store and self.settings.use_cache:
                self.store.cache_put_many(new)

        merged = {**cached, **new}
        outs = [merged.get(k, s) for k, s in zip(keys, segments)]
        hits = sum(1 for k in keys if k in cached)
        return outs, backend_name, hits

    # ------------------------------------------------------------ API
    def resolve_langs(self, text: str, source: str | None, target: str | None):
        """Decide origem/destino. Sem destino: ar->pt, pt->en, en->pt."""
        detected = source in (None, "", "auto")
        if detected:
            d = detect(text)
            src, conf = d.lang, d.confidence
        else:
            src, conf = normalize_lang(source), 1.0
        if target in (None, "", "auto"):
            tgt = {"ar": "pt", "pt": "en", "en": "pt"}[src]
        else:
            tgt = normalize_lang(target)
        return src, tgt, detected, conf

    def translate(self, text: str, target: str | None = None, source: str | None = None,
                  concise: bool = False, record: bool = True) -> TranslationResult:
        t0 = time.perf_counter()
        src, tgt, detected, conf = self.resolve_langs(text, source, target)
        warnings = []
        if detected and conf < 0.4:
            warnings.append(f"Detecção incerta ({conf:.0%}); use --from para forçar o idioma.")

        clean = clean_input(text, src)
        if concise:
            clean = make_concise(clean, src)

        paragraphs = segment(clean, self.settings.max_chars_per_segment)
        flat = [s for p in paragraphs for s in p]
        outs, backend, hits = self.translate_segments(flat, src, tgt)

        # Remonta preservando as quebras de linha originais.
        it = iter(outs)
        sep = " "
        lines = [sep.join(next(it) for _ in p) for p in paragraphs]
        result_text = "\n".join(lines).strip()

        if record and self.store and self.settings.save_history and text.strip():
            self.store.add_history(src, tgt, text, result_text, backend, concise)

        return TranslationResult(
            text=result_text, source_lang=src, target_lang=tgt, detected=detected,
            confidence=conf, backend=backend, seconds=round(time.perf_counter() - t0, 3),
            cached_segments=hits, total_segments=len(flat), warnings=warnings,
        )

    def translate_many(self, texts: list[str], target: str | None = None, source: str | None = None,
                       concise: bool = False) -> list[TranslationResult]:
        """Traduz vários textos de uma vez.

        Textos com a mesma direção têm seus segmentos enviados ao modelo num
        único lote — muito mais eficiente que chamar ``translate`` em loop.
        """
        t0 = time.perf_counter()
        plans = []
        for text in texts:
            src, tgt, detected, conf = self.resolve_langs(text, source, target)
            clean = clean_input(text, src)
            if concise:
                clean = make_concise(clean, src)
            plans.append((text, src, tgt, detected, conf,
                          segment(clean, self.settings.max_chars_per_segment)))

        by_dir: dict[tuple[str, str], list[str]] = {}
        for _, src, tgt, *_rest, paras in plans:
            by_dir.setdefault((src, tgt), []).extend(s for p in paras for s in p)
        translated: dict[tuple[str, str], tuple[list[str], str, int]] = {
            d: self.translate_segments(segs, *d) for d, segs in by_dir.items()
        }
        cursors = {d: iter(v[0]) for d, v in translated.items()}

        results = []
        for text, src, tgt, detected, conf, paras in plans:
            it = cursors[(src, tgt)]
            out = "\n".join(" ".join(next(it) for _ in p) for p in paras).strip()
            backend = translated[(src, tgt)][1]
            if self.store and self.settings.save_history and text.strip():
                self.store.add_history(src, tgt, text, out, backend, concise)
            results.append(TranslationResult(
                text=out, source_lang=src, target_lang=tgt, detected=detected, confidence=conf,
                backend=backend, seconds=round(time.perf_counter() - t0, 3),
                total_segments=sum(len(p) for p in paras)))
        return results
