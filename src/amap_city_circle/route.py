"""驾车路径规划：URL 构建与请求。"""

import urllib.parse
from typing import Any, Dict, Optional, Tuple

from . import http
from .auth import KeyPool, http_get_json_with_keys
from .cache import Cache
from .constants import DRIVING_URL


def build_driving_url(
    origin_pt: str,
    destination_pt: str,
    key: str,
    strategy: int,
    extensions: str,
    ferry: int = 0,
) -> str:
    """构造驾车路径规划请求 URL。extensions=all 以获取全量字段。"""
    params = {
        "origin": origin_pt,
        "destination": destination_pt,
        "key": key,
        "strategy": strategy,
        "extensions": extensions,  # base | all
        "ferry": ferry,            # 0 不考虑轮渡 / 1 考虑轮渡
        # 不传 nosteps（默认 0），保留完整步骤 steps
    }
    return f"{DRIVING_URL}?{urllib.parse.urlencode(params)}"


def fetch_driving(
    origin_pt: str,
    destination_pt: str,
    key_pool: KeyPool,
    strategy: int,
    extensions: str,
    sleep: float = 0.0,
    cache: Optional[Cache] = None,
    ferry: int = 0,
) -> Tuple[Dict[str, Any], str]:
    """调用驾车路径规划，返回 (完整响应, 原始文本)。支持多 key 轮换与缓存。

    ferry：0 不考虑轮渡 / 1 考虑轮渡（默认 0，向后兼容；跨海城市对如青岛⇄大连建议设 1）。
    """
    ckey = f"driving:{origin_pt}|{destination_pt}|{strategy}|{extensions}|{ferry}"
    if cache is not None:
        hit = cache.get(ckey)
        if hit is not None and http._api_succeeded(hit[0]):
            return hit[0], hit[1]

    def build(key: str) -> str:
        return build_driving_url(
            origin_pt, destination_pt, key, strategy, extensions, ferry=ferry
        )

    data, raw = http_get_json_with_keys(
        build, key_pool, "驾车路径规划 direction/driving", sleep=sleep
    )
    http._check_api_ok(data, "驾车路径规划 direction/driving")
    if cache is not None:
        cache.set(ckey, data, raw)
    return data, raw
