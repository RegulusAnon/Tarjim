"""Backends de tradução (carregados sob demanda — imports pesados são lazy).

* ``CT2NllbBackend`` — principal. CTranslate2 + SentencePiece, sem PyTorch.
  CTranslate2 faz inferência em C++ com quantização int8, cache de KV e
  batching eficiente: tipicamente 3–4x mais rápido e ~4x menos memória que
  Transformers/PyTorch em float32 na CPU.
* ``MarianBackend`` — fallback. Transformers + PyTorch, modelos OPUS-MT
  bilíngues; direções sem modelo direto passam pelo inglês (pivot).

Todos implementam ``translate_batch(segments, src, tgt) -> list[str]``.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Protocol

from tarjim.config import (
    CT2_MODELS, LANGS, MARIAN_MODELS, MARIAN_TARGET_PREFIX,
    NLLB_TOKENIZER_FILE, NLLB_TOKENIZER_REPO, Settings,
)

log = logging.getLogger("tarjim")


class Backend(Protocol):
    name: str

    def translate_batch(self, segments: list[str], src: str, tgt: str) -> list[str]: ...


class BackendUnavailable(RuntimeError):
    """O backend não pode ser usado (dependência ou modelo ausente)."""


# --------------------------------------------------------------------------
# Download de modelos
# --------------------------------------------------------------------------
def download_model(settings: Settings, model: str | None = None) -> Path:
    """Baixa (uma vez) o modelo CTranslate2 e o tokenizer para ``models_dir``.

    Após o download tudo funciona offline. Use TARJIM_HOME para mudar o local.
    """
    from huggingface_hub import hf_hub_download, snapshot_download

    key = model or settings.model
    if key not in CT2_MODELS:
        raise ValueError(f"Modelo desconhecido: {key}. Opções: {', '.join(CT2_MODELS)}")
    target = settings.models_dir / key
    target.mkdir(parents=True, exist_ok=True)
    snapshot_download(
        repo_id=CT2_MODELS[key]["repo"], local_dir=str(target),
        allow_patterns=["*.bin", "*.json", "*.txt", "*.model"],
    )
    if not (target / NLLB_TOKENIZER_FILE).exists():
        hf_hub_download(NLLB_TOKENIZER_REPO, NLLB_TOKENIZER_FILE, local_dir=str(target))
    return target


def model_path(settings: Settings, model: str | None = None) -> Path:
    return settings.models_dir / (model or settings.model)


def is_downloaded(settings: Settings, model: str | None = None) -> bool:
    p = model_path(settings, model)
    return (p / "model.bin").exists() and (p / NLLB_TOKENIZER_FILE).exists()


# --------------------------------------------------------------------------
# Principal: NLLB-200 via CTranslate2
# --------------------------------------------------------------------------
class CT2NllbBackend:
    def __init__(self, settings: Settings, auto_download: bool = True):
        try:
            import ctranslate2
            import sentencepiece as spm
        except ImportError as e:  # pragma: no cover - depende do ambiente
            raise BackendUnavailable(f"Instale ctranslate2 e sentencepiece: {e}") from e

        path = model_path(settings)
        if not is_downloaded(settings):
            if not auto_download:
                raise BackendUnavailable(f"Modelo não encontrado em {path}. Rode: tarjim download")
            log.warning("Baixando modelo %s (%s) — só na primeira vez...",
                        settings.model, CT2_MODELS[settings.model]["size"])
            try:
                download_model(settings)
            except Exception as e:  # sem internet, proxy, disco cheio...
                raise BackendUnavailable(
                    f"Não foi possível baixar o modelo ({type(e).__name__}). Conecte-se à "
                    f"internet uma vez e rode: tarjim download"
                ) from e

        device = settings.device
        if device == "auto":
            device = "cuda" if ctranslate2.get_cuda_device_count() > 0 else "cpu"
        compute = settings.compute_type
        if device == "cuda" and compute == "int8":
            compute = "int8_float16"  # melhor combinação em GPU

        self.translator = ctranslate2.Translator(
            str(path), device=device, compute_type=compute,
            intra_threads=settings.threads, inter_threads=1,
        )
        self.sp = spm.SentencePieceProcessor(model_file=str(path / NLLB_TOKENIZER_FILE))
        self.beam_size = settings.beam_size
        self.batch_size = settings.batch_size
        self.name = f"ct2:{settings.model}"

    def translate_batch(self, segments: list[str], src: str, tgt: str) -> list[str]:
        if not segments:
            return []
        src_code, tgt_code = LANGS[src]["nllb"], LANGS[tgt]["nllb"]
        # Formato NLLB: [idioma_origem] tokens... </s>; saída começa com [idioma_destino].
        tokens = [[src_code, *self.sp.encode(s, out_type=str), "</s>"] for s in segments]
        results = self.translator.translate_batch(
            tokens,
            target_prefix=[[tgt_code]] * len(tokens),
            beam_size=self.beam_size,
            max_batch_size=self.batch_size,
            batch_type="examples",
            # Limite proporcional à entrada evita "loops" de geração.
            max_decoding_length=256,
            repetition_penalty=1.1,
            no_repeat_ngram_size=4,
        )
        out = []
        for r in results:
            hyp = r.hypotheses[0]
            if hyp and hyp[0] == tgt_code:
                hyp = hyp[1:]
            out.append(self.sp.decode(hyp))
        return out


# --------------------------------------------------------------------------
# Fallback: MarianMT via Transformers
# --------------------------------------------------------------------------
class MarianBackend:
    name = "marian"

    def __init__(self, settings: Settings):
        try:
            import torch  # noqa: F401
            import transformers  # noqa: F401
        except ImportError as e:
            raise BackendUnavailable("Fallback requer: pip install 'tarjim[fallback]'") from e
        self.settings = settings
        self._models: dict[str, tuple] = {}

    def _load(self, repo: str):
        if repo not in self._models:
            from transformers import MarianMTModel, MarianTokenizer
            cache = str(self.settings.models_dir / "hf")
            tok = MarianTokenizer.from_pretrained(repo, cache_dir=cache)
            model = MarianMTModel.from_pretrained(repo, cache_dir=cache).eval()
            self._models[repo] = (tok, model)
        return self._models[repo]

    def _direct(self, segments: list[str], src: str, tgt: str) -> list[str]:
        import torch
        repo = MARIAN_MODELS[(src, tgt)]
        tok, model = self._load(repo)
        prefix = MARIAN_TARGET_PREFIX.get(repo, "")
        out: list[str] = []
        bs = self.settings.batch_size
        for i in range(0, len(segments), bs):
            batch = [prefix + s for s in segments[i : i + bs]]
            enc = tok(batch, return_tensors="pt", padding=True, truncation=True, max_length=512)
            with torch.inference_mode():
                gen = model.generate(**enc, num_beams=self.settings.beam_size, max_new_tokens=256)
            out.extend(tok.batch_decode(gen, skip_special_tokens=True))
        return out

    def translate_batch(self, segments: list[str], src: str, tgt: str) -> list[str]:
        if (src, tgt) in MARIAN_MODELS:
            return self._direct(segments, src, tgt)
        # ar <-> pt: pivot pelo inglês (perde um pouco de nuance, mas funciona).
        return self._direct(self._direct(segments, src, "en"), "en", tgt)
