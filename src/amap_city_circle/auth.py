"""多 Key 轮换：KeyPool、key 收集、带 key 池的请求执行。"""

import os
import sys
import threading
import time
from typing import Any, Dict, Tuple

from . import http


class KeyPool:
    """高德 key 池：多 key 轮换。触发限流/配额时切换到下一个 key。

    线程安全：current/rotate 内部加锁，避免并发算路下多个线程
    同时对共享下标 idx 做「读-改-写」导致数据竞争。
    """

    def __init__(self, keys: list):
        self.keys = [k for k in keys if k]
        self.idx = 0
        self._lock = threading.Lock()

    def current(self) -> str:
        with self._lock:
            return self.keys[self.idx] if self.keys else ""

    def rotate(self) -> str:
        with self._lock:
            if len(self.keys) > 1:
                self.idx = (self.idx + 1) % len(self.keys)
            return self.keys[self.idx] if self.keys else ""

    def __len__(self) -> int:
        return len(self.keys)

    def __bool__(self) -> bool:
        return bool(self.keys)


def _mask_key(key: str) -> str:
    """安全显示 key（仅前几位 + …），避免泄露到日志。"""
    if not key:
        return "<空>"
    return (key[:4] + "…") if len(key) > 4 else key[:2] + "…"


def collect_keys(cli_key: str) -> list:
    """
    收集高德 key 列表（去重、保序）。优先级：
    1. --key（可用英文逗号分隔多个 key，如 k1,k2,k3）；
    2. 环境变量 AMAP_KEY（同样支持逗号分隔）；
    3. 环境变量 AMAP_KEY_1、AMAP_KEY_2、…（逐个追加）。
    """
    raw: list = []
    if cli_key:
        raw += [k.strip() for k in cli_key.split(",") if k.strip()]
    else:
        env = os.environ.get("AMAP_KEY", "")
        raw += [k.strip() for k in env.split(",") if k.strip()]
        i = 1
        while True:
            k = os.environ.get(f"AMAP_KEY_{i}", "").strip()
            if not k:
                break
            raw.append(k)
            i += 1

    seen, uniq = set(), []
    for k in raw:
        if k not in seen:
            seen.add(k)
            uniq.append(k)
    return uniq


def http_get_json_with_keys(
    build_url,
    key_pool: KeyPool,
    api_name: str = "",
    sleep: float = 0.0,
) -> Tuple[Dict[str, Any], str]:
    """
    用 key 池依次尝试请求：某 key 触发配额耗尽（10019/10020）或 QPS 超限（10021/10044）
    时自动轮换到下一个 key 重试，直至成功或所有 key 均已尝试。
    返回 (data, raw)；最终仍失败时返回最后一次结果，交由调用方 _check_api_ok 抛错。
    sleep>0 时每次底层请求后间隔 sleep 秒（轮换时每次尝试各计一次）。
    """
    last_data: Dict[str, Any] = {}
    last_raw = ""
    for _ in range(max(1, len(key_pool))):
        key = key_pool.current()
        url = build_url(key)
        data, raw = http.http_get_json_retry(url, api_name=api_name)
        if sleep > 0:
            time.sleep(sleep)
        if http._api_succeeded(data):
            return data, raw

        last_data, last_raw = data, raw
        infocode = str(data.get("infocode", ""))
        if infocode in (http._QPS_LIMIT_INFOCODES | http._QUOTA_INFOCODES) and len(key_pool) > 1:
            old_key = key
            key_pool.rotate()
            reason = "QPS 超限" if infocode in http._QPS_LIMIT_INFOCODES else "配额耗尽"
            print(
                f"[轮换] key {_mask_key(old_key)} → {_mask_key(key_pool.current())}"
                f"（infocode={infocode}：{reason}）",
                file=sys.stderr,
            )
            continue
        return data, raw
    return last_data, last_raw
