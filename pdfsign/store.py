"""저장된 서명 목록 (SQLite, Windows 사용자 계정별 데이터 폴더)."""
from __future__ import annotations

import os
import sqlite3
import time
from dataclasses import dataclass


@dataclass
class SavedSignature:
    id: int
    name: str
    png: bytes
    width_pt: float
    height_pt: float
    created: float
    last_used: float


class SignatureStore:
    def __init__(self, path: str):
        folder = os.path.dirname(path)
        if folder:
            os.makedirs(folder, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.execute(
            """CREATE TABLE IF NOT EXISTS signatures(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                png BLOB NOT NULL,
                width_pt REAL NOT NULL,
                height_pt REAL NOT NULL,
                created REAL NOT NULL,
                last_used REAL NOT NULL)"""
        )
        self.db.commit()

    def add(self, name: str, png: bytes, width_pt: float, height_pt: float) -> int:
        now = time.time()
        cur = self.db.execute(
            "INSERT INTO signatures(name, png, width_pt, height_pt, created, last_used)"
            " VALUES(?,?,?,?,?,?)",
            (name, png, width_pt, height_pt, now, now),
        )
        self.db.commit()
        return cur.lastrowid

    def restore(self, s: SavedSignature) -> int:
        cur = self.db.execute(
            "INSERT INTO signatures(name, png, width_pt, height_pt, created, last_used)"
            " VALUES(?,?,?,?,?,?)",
            (s.name, s.png, s.width_pt, s.height_pt, s.created, s.last_used),
        )
        self.db.commit()
        return cur.lastrowid

    def list(self, query: str = "", by_name: bool = False) -> list[SavedSignature]:
        order = "name COLLATE NOCASE ASC" if by_name else "last_used DESC"
        rows = self.db.execute(
            "SELECT id, name, png, width_pt, height_pt, created, last_used"
            f" FROM signatures WHERE name LIKE ? ORDER BY {order}",
            (f"%{query}%",),
        ).fetchall()
        return [SavedSignature(*r) for r in rows]

    def get(self, sig_id: int) -> SavedSignature | None:
        r = self.db.execute(
            "SELECT id, name, png, width_pt, height_pt, created, last_used"
            " FROM signatures WHERE id=?",
            (sig_id,),
        ).fetchone()
        return SavedSignature(*r) if r else None

    def rename(self, sig_id: int, name: str) -> None:
        self.db.execute("UPDATE signatures SET name=? WHERE id=?", (name, sig_id))
        self.db.commit()

    def touch(self, sig_id: int) -> None:
        self.db.execute("UPDATE signatures SET last_used=? WHERE id=?", (time.time(), sig_id))
        self.db.commit()

    def delete(self, sig_id: int) -> None:
        self.db.execute("DELETE FROM signatures WHERE id=?", (sig_id,))
        self.db.commit()
        self.db.execute("VACUUM")  # 지운 서명 데이터가 파일에 남지 않도록

    def close(self) -> None:
        self.db.close()
