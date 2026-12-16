"""基础 HTTP 请求（仅标准库）：GET、JSON 解析、限流重试、接口校验。"""

import json
import sys
import time
import urllib.error
import urllib.request
from typing import Any, Dict, Tuple

from .constants import HTTP_TIMEOUT


def http_get_raw(url: str, timeout: int = HTTP_TIMEOUT) -> str:
    """发起 GET 请求并返回原始响应文本（含状态码异常处理）。"""
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "amap-city-circle/0.1 (driving_route)"
            )
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return raw
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code}：{e.reason}（URL 可能缺少有效 key 或参数错误）")
    except urllib.error.URLError as e:
        raise RuntimeError(f"网络请求失败：{e.reason}")


def http_get_json(url: str, timeout: int = HTTP_TIMEOUT) -> Tuple[Dict[str, Any], str]:
    """发起 GET 请求，返回 (解析后的 JSON, 原始文本)。原始文本用于完整落盘。"""
    raw = http_get_raw(url, timeout)
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        raise RuntimeError(f"接口返回非 JSON（无法解析）：{e}\n原始内容：{raw[:500]}")
    if not isinstance(data, dict):
        raise RuntimeError(f"接口返回结构异常（非对象）：{raw[:500]}")
    return data, raw


def _check_api_ok(data: Dict[str, Any], api_name: str) -> None:
    """校验高德接口通用返回字段：status=1 且 infocode=10000 视为成功。"""
    status = str(data.get("status", ""))
    infocode = str(data.get("infocode", ""))
    info = data.get("info", "")
    if status != "1" or infocode != "10000":
        raise RuntimeError(
            f"[{api_name}] 调用失败：status={status} infocode={infocode} info={info}"
        )


# 高德接口限流/配额相关 infocode
_QPS_LIMIT_INFOCODES = {"10021", "10044"}  # QPS 超限（可重试）
_QUOTA_INFOCODES = {"10019", "10020"}      # 当日配额/总量超限（不可重试，直接失败）


def _api_succeeded(data: Dict[str, Any]) -> bool:
    return str(data.get("status", "")) == "1" and str(data.get("infocode", "")) == "10000"


def http_get_json_retry(
    url: str,
    timeout: int = HTTP_TIMEOUT,
    api_name: str = "",
    max_retries: int = 5,
    base_delay: float = 1.0,
) -> Tuple[Dict[str, Any], str]:
    """
    带限流重试的 GET 请求，返回 (解析后的 JSON, 原始文本)。

    高德在 QPS 超限时返回 infocode=10021（部分接口 10044），这里做指数退避重试
    （1s、2s、4s、8s、16s…）。当日配额耗尽（10019/10020）不重试，直接交由 _check_api_ok 抛错。
    """
    for attempt in range(max_retries + 1):
        data, raw = http_get_json(url, timeout)
        if _api_succeeded(data):
            return data, raw

        infocode = str(data.get("infocode", ""))
        if infocode in _QPS_LIMIT_INFOCODES and attempt < max_retries:
            delay = base_delay * (2 ** attempt)
            print(
                f"[限流] {api_name or '接口'} 触发 QPS 超限（infocode={infocode}），"
                f"{delay:.1f}s 后重试（第 {attempt + 1}/{max_retries} 次）…",
                file=sys.stderr,
            )
            time.sleep(delay)
            continue
        # 非 QPS 错误，或重试已耗尽：返回原始数据，交由调用方校验并抛出明确错误
        return data, raw
    # 兜底（理论上循环总会 return）
    return data, raw
