# models/

Os modelos **não** ficam no repositório (centenas de MB). Eles são baixados
automaticamente na primeira tradução, ou manualmente com:

    tarjim download                 # NLLB-200 600M int8 (~600 MB)
    tarjim download --model nllb-1.3b
    tarjim download --fallback      # + MarianMT (requer tarjim[fallback])

Local padrão: `~/.local/share/tarjim/models` (mude com `TARJIM_HOME`).
Para usar esta pasta: `export TARJIM_HOME=$(pwd)` na raiz do projeto.

## Conversão manual (opcional)

Se preferir converter você mesmo a partir do modelo original:

    pip install ctranslate2 transformers torch
    ct2-transformers-converter --model facebook/nllb-200-distilled-600M \
        --quantization int8 --output_dir models/nllb-600m
    # copie o tokenizer:
    python -c "from huggingface_hub import hf_hub_download as d; d('facebook/nllb-200-distilled-600M','sentencepiece.bpe.model',local_dir='models/nllb-600m')"
