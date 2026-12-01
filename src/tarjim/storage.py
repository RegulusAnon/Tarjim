"""Cache de traduções + histórico, num único arquivo SQLite.

* **Cache** (tabela ``cache``): chave = hash(modelo, origem, destino, opções,
  segmento). Opera em nível de *segmento*, não de documento: ao retraduzir uma
  legenda com uma linha alterada, só essa linha vai ao modelo.
* **Histórico** (tabela ``history``): uma linha por tradução pedida pelo
  usuário, com texto original, resultado, idiomas e data.

SQLite vem com o Python, é transacional e aguenta milhões de linhas — melhor
que JSON para isso. Exportação para JSON está disponível via CLI.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time
from pathlib import Path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS cache (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created REAL NOT NULL,
    source_lang TEXT NOT NULL,
    target_lang TEXT NOT NULL,
    source TEXT NOT NULL,
    result TEXT NOT NULL,
    backend TEXT,
    concise INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_history_created ON history(created DESC);
"""


class Store:
    """Acesso thread-safe ao SQLite (Gradio usa múltiplas threads)."""

    def __init__(self, path: Path | str):
        self.path = Path(path)
        if str(path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(path), check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL")      # leituras não bloqueiam escritas
        self._conn.execute("PRAGMA synchronous=NORMAL")    # bem mais rápido, ainda seguro
        self._conn.executescript(_SCHEMA)

    # ------------------------------------------------------------- cache
    @staticmethod
    def cache_key(*parts: str) -> str:
        return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()

    def cache_get_many(self, keys: list[str]) -> dict[str, str]:
        if not keys:
            return {}
        out: dict[str, str] = {}
        with self._lock:
            for i in range(0, len(keys), 500):  # limite de variáveis do SQLite
                chunk = keys[i : i + 500]
                q = f"SELECT key, value FROM cache WHERE key IN ({','.join('?' * len(chunk))})"
                out.update(self._conn.execute(q, chunk).fetchall())
        return out

    def cache_put_many(self, items: dict[str, str]) -> None:
        if not items:
            return
        now = time.time()
        with self._lock, self._conn:
            self._conn.executemany(
                "INSERT OR REPLACE INTO cache(key, value, created) VALUES (?, ?, ?)",
                [(k, v, now) for k, v in items.items()],
            )

    def cache_clear(self) -> int:
        with self._lock, self._conn:
            return self._conn.execute("DELETE FROM cache").rowcount

    def cache_size(self) -> int:
        with self._lock:
            return self._conn.execute("SELECT COUNT(*) FROM cache").fetchone()[0]

    # ----------------------------------------------------------- history
    def add_history(self, source_lang: str, target_lang: str, source: str, result: str,
                    backend: str = "", concise: bool = False) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO history(created, source_lang, target_lang, source, result, backend, concise)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (time.time(), source_lang, target_lang, source, result, backend, int(concise)),
            )

    def history(self, limit: int = 20, search: str | None = None) -> list[dict]:
        q = "SELECT id, created, source_lang, target_lang, source, result, backend, concise FROM history"
        args: list = []
        if search:
            q += " WHERE source LIKE ? OR result LIKE ?"
            args += [f"%{search}%", f"%{search}%"]
        q += " ORDER BY id DESC LIMIT ?"
        args.append(limit)
        with self._lock:
            rows = self._conn.execute(q, args).fetchall()
        keys = ("id", "created", "source_lang", "target_lang", "source", "result", "backend", "concise")
        return [dict(zip(keys, r)) for r in rows]

    def clear_history(self) -> int:
        with self._lock, self._conn:
            return self._conn.execute("DELETE FROM history").rowcount

    def export_history_json(self, path: Path | str, limit: int = 1_000_000) -> int:
        rows = self.history(limit=limit)
        Path(path).write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
        return len(rows)

    def close(self) -> None:
        with self._lock:
            self._conn.close()
