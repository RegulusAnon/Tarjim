"""tarjim (ترجم) — tradutor offline Árabe ↔ Inglês ↔ Português (BR).

Uso rápido em Python::

    from tarjim import Translator
    tr = Translator()
    print(tr.translate("Bom dia, tudo bem?", target="ar").text)
"""

from tarjim.config import LANGS, Settings
from tarjim.detect import detect_language
from tarjim.engine import TranslationResult, Translator

__all__ = ["Translator", "TranslationResult", "Settings", "LANGS", "detect_language"]
__version__ = "1.0.0"
