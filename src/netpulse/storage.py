import sqlite3
import threading
from datetime import datetime
from pathlib import Path

from .config import DB_PATH


class NetPulseDB:
    def __init__(self, db_path: Path = DB_PATH) -> None:
        self._lock = threading.Lock()
        self._closed = False
        self._db_path = db_path
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self._db_path, check_same_thread=False)
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            cur = self._conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL;")
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS speedtests (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    dl_mbps REAL,
                    ul_mbps REAL,
                    server TEXT NOT NULL,
                    status TEXT NOT NULL
                )
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS anomalies (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    ping_ms REAL,
                    jitter_ms REAL,
                    loss_pct REAL,
                    detail TEXT
                )
                """
            )
            self._conn.commit()

    def log_speedtest(
        self,
        dl_mbps: float | None,
        ul_mbps: float | None,
        server: str,
        status: str = "OK",
    ) -> None:
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self._lock:
            if self._closed:
                return
            self._conn.execute(
                """
                INSERT INTO speedtests (timestamp, dl_mbps, ul_mbps, server, status)
                VALUES (?, ?, ?, ?, ?)
                """,
                (now, dl_mbps, ul_mbps, server, status),
            )
            self._conn.commit()

    def log_anomaly(
        self,
        event_type: str,
        ping_ms: float | None,
        jitter_ms: float,
        loss_pct: float,
        detail: str = "",
    ) -> None:
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self._lock:
            if self._closed:
                return
            self._conn.execute(
                """
                INSERT INTO anomalies (timestamp, event_type, ping_ms, jitter_ms, loss_pct, detail)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (now, event_type, ping_ms, jitter_ms, loss_pct, detail),
            )
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            if not self._closed:
                self._closed = True
                self._conn.close()
