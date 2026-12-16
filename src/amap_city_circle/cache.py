"""SQLite 响应缓存：断点续跑。"""

import json
import os
import sqlite3
import threading
import time
from typing import Any, Dict, Optional, Tuple


class Cache:
    """SQLite 响应缓存：按请求语义 key 去重，支持断点续跑。仅缓存成功结果。

    线程安全：check_same_thread=False 允许跨线程复用同一连接，并用锁
    串行化 get/set，保证并发算路下 SQLite 操作不产生竞态。
    """

    def __init__(self, db_path: str):
        os.makedirs(os.path.dirname(db_path) or ".", exist_ok=True)
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self._lock = threading.Lock()
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS cache ("
            " ckey TEXT PRIMARY KEY, data TEXT, raw TEXT, ts REAL)"
        )
        self.conn.commit()

    def get(self, ckey: str) -> Optional[Tuple[Dict[str, Any], str]]:
        with self._lock:
            row = self.conn.execute(
                "SELECT data, raw FROM cache WHERE ckey = ?", (ckey,)
            ).fetchone()
        if not row:
            return None
        try:
            return json.loads(row[0]), row[1]
        except (json.JSONDecodeError, TypeError):
            return None

    def set(self, ckey: str, data: Dict[str, Any], raw: str) -> None:
        with self._lock:
            self.conn.execute(
                "INSERT OR REPLACE INTO cache (ckey, data, raw, ts) VALUES (?,?,?,?)",
                (ckey, json.dumps(data, ensure_ascii=False), raw or "", time.time()),
            )
            self.conn.commit()

    def close(self) -> None:
        try:
            self.conn.close()
        except Exception:
            pass
