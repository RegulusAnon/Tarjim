"""Cópia para a área de transferência sem dependência obrigatória.

Usa ``pyperclip`` se instalado; senão, chama a ferramenta nativa do sistema
(pbcopy no macOS, clip no Windows, wl-copy / xclip / xsel no Linux).
"""

from __future__ import annotations

import shutil
import subprocess
import sys


def copy(text: str) -> bool:
    """Copia ``text``. Retorna True se conseguiu."""
    try:
        import pyperclip
        pyperclip.copy(text)
        return True
    except Exception:  # noqa: BLE001 - ausente ou sem backend
        pass

    if sys.platform == "darwin":
        cmds = [["pbcopy"]]
    elif sys.platform.startswith("win"):
        cmds = [["clip"]]
    else:
        cmds = [["wl-copy"], ["xclip", "-selection", "clipboard"], ["xsel", "--clipboard", "--input"]]

    for cmd in cmds:
        if shutil.which(cmd[0]):
            try:
                # Windows 'clip' espera UTF-16 para acentos/árabe saírem corretos.
                data = text.encode("utf-16le" if cmd[0] == "clip" else "utf-8")
                subprocess.run(cmd, input=data, check=True, timeout=5)
                return True
            except (subprocess.SubprocessError, OSError):
                continue
    return False
