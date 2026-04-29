from __future__ import annotations

import sqlite3
import time
from pathlib import Path
from typing import Any

from .narrative import is_similar_theme


class NarrativeStore:
    def __init__(self, db_file: Path) -> None:
        self.db_file = db_file
        self.db_file.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.db_file)
        self.conn.row_factory = sqlite3.Row
        self.init_db()

    def close(self) -> None:
        self.conn.close()

    def init_db(self) -> None:
        cursor = self.conn.cursor()
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS narratives (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                theme TEXT NOT NULL,
                first_token_name TEXT,
                first_token_address TEXT,
                first_chain TEXT,
                first_seen_at INTEGER,
                token_count INTEGER DEFAULT 1,
                last_seen_at INTEGER
            )
            """
        )
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS tokens_seen (
                address TEXT PRIMARY KEY,
                chain TEXT,
                name TEXT,
                symbol TEXT,
                narrative_theme TEXT,
                category TEXT,
                first_seen_at INTEGER,
                market_cap REAL,
                pushed INTEGER DEFAULT 0,
                seen_count INTEGER DEFAULT 1
            )
            """
        )
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_theme ON narratives(theme)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_addr ON tokens_seen(address)")
        self.conn.commit()

    def is_token_seen(self, address: str) -> bool:
        cursor = self.conn.cursor()
        cursor.execute("SELECT address FROM tokens_seen WHERE address = ?", (address,))
        return cursor.fetchone() is not None

    def touch_token(self, address: str, market_cap: float, theme: str | None = None) -> None:
        now = int(time.time())
        cursor = self.conn.cursor()
        cursor.execute(
            "UPDATE tokens_seen SET seen_count = seen_count + 1, market_cap = ? WHERE address = ?",
            (market_cap, address),
        )
        if theme:
            cursor.execute(
                "UPDATE narratives SET token_count = token_count + 1, last_seen_at = ? WHERE theme = ?",
                (now, theme),
            )
        self.conn.commit()

    def record_token(
        self,
        address: str,
        chain: str,
        name: str,
        symbol: str,
        theme: str,
        category: str,
        market_cap: float,
        pushed: bool = False,
    ) -> None:
        now = int(time.time())
        cursor = self.conn.cursor()
        cursor.execute("SELECT seen_count FROM tokens_seen WHERE address = ?", (address,))
        existing = cursor.fetchone()
        if existing:
            cursor.execute(
                """
                UPDATE tokens_seen
                SET seen_count = ?, market_cap = ?, category = ?
                WHERE address = ?
                """,
                (int(existing["seen_count"]) + 1, market_cap, category, address),
            )
        else:
            cursor.execute(
                """
                INSERT INTO tokens_seen
                    (address, chain, name, symbol, narrative_theme, category, first_seen_at, market_cap, pushed, seen_count)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
                """,
                (address, chain, name, symbol, theme, category, now, market_cap, 1 if pushed else 0),
            )
        self.conn.commit()

    def check_narrative_novelty(
        self,
        theme: str,
        name: str,
        symbol: str,
        address: str,
        chain: str,
        *,
        heat_window: int = 1800,
        heat_threshold: int = 2,
    ) -> tuple[str, dict[str, Any] | None]:
        del symbol
        now = int(time.time())
        cursor = self.conn.cursor()
        cursor.execute(
            """
            SELECT id, theme, first_token_name, first_token_address, first_chain, first_seen_at, token_count, last_seen_at
            FROM narratives
            WHERE theme = ?
            """,
            (theme,),
        )
        exact = cursor.fetchone()
        if exact:
            new_count = int(exact["token_count"]) + 1
            cursor.execute(
                "UPDATE narratives SET token_count = ?, last_seen_at = ? WHERE theme = ?",
                (new_count, now, theme),
            )
            self.conn.commit()
            if now - int(exact["first_seen_at"]) < heat_window and new_count >= heat_threshold:
                return "heating", dict(exact)
            if now - int(exact["last_seen_at"]) < heat_window and new_count >= heat_threshold:
                return "heating", dict(exact)
            return "existing", dict(exact)

        cursor.execute(
            """
            SELECT id, theme, first_token_name, first_token_address, first_chain, first_seen_at, token_count, last_seen_at
            FROM narratives
            ORDER BY last_seen_at DESC
            LIMIT 1000
            """
        )
        for row in cursor.fetchall():
            if is_similar_theme(theme, row["theme"]):
                new_count = int(row["token_count"]) + 1
                cursor.execute(
                    "UPDATE narratives SET token_count = ?, last_seen_at = ? WHERE id = ?",
                    (new_count, now, row["id"]),
                )
                self.conn.commit()
                if now - int(row["last_seen_at"]) < heat_window and new_count >= heat_threshold:
                    return "heating", dict(row)
                return "existing", dict(row)

        cursor.execute(
            """
            INSERT INTO narratives (theme, first_token_name, first_token_address, first_chain, first_seen_at, last_seen_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (theme, name, address, chain, now, now),
        )
        self.conn.commit()
        return "novel", None
