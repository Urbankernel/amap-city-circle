"""城市名 / 坐标解析：地理编码、坐标识别与规范化。"""

import sys
import urllib.parse
from typing import Any, Dict, Optional, Tuple

from . import http
from .auth import KeyPool, http_get_json_with_keys
from .cache import Cache
from .constants import GEOCODE_URL, _COORD_RE


def is_coordinate(s: str) -> bool:
    """判断字符串是否为 "lng,lat" 坐标形式。"""
    return bool(_COORD_RE.match(s or ""))


def normalize_coordinate(s: str) -> str:
    """把 "lng,lat" 规范化为高德要求的 "lng,lat"（去除空格，校验范围）。"""
    m = _COORD_RE.match(s or "")
    if not m:
        raise ValueError(f"无法识别坐标：{s!r}（应为 lng,lat，如 121.4737,31.2304）")
    lng, lat = float(m.group(1)), float(m.group(2))
    if not (-180.0 <= lng <= 180.0 and -90.0 <= lat <= 90.0):
        raise ValueError(f"坐标越界：lng={lng} lat={lat}")
    return f"{lng},{lat}"


def geocode(
    city_name: str,
    key_pool: KeyPool,
    sleep: float = 0.0,
    cache: Optional[Cache] = None,
    city: Optional[str] = None,
) -> Dict[str, Any]:
    """调用高德地理编码接口，返回**完整**响应（含全部字段）。支持多 key 轮换与缓存。

    city：可选，高德 geocode 的 city 限定参数（城市名 / citycode / adcode），
    用于城市名存在同名歧义时把结果限定到指定城市。
    """
    ckey = f"geocode:{city_name}|{city or ''}"
    if cache is not None:
        hit = cache.get(ckey)
        if hit is not None and http._api_succeeded(hit[0]):
            return hit[0]

    def build(key: str) -> str:
        params = {"address": city_name, "key": key, "output": "JSON"}
        if city:
            params["city"] = city
        return f"{GEOCODE_URL}?{urllib.parse.urlencode(params)}"

    data, raw = http_get_json_with_keys(
        build, key_pool, "地理编码 geocode/geo", sleep=sleep
    )
    http._check_api_ok(data, "地理编码 geocode/geo")
    geocodes = data.get("geocodes") or []
    if not geocodes:
        raise RuntimeError(f"未解析到城市坐标：{city_name!r}（geocodes 为空）")
    if cache is not None:
        cache.set(ckey, data, raw)
    return data


def resolve_point(
    name_or_coord: str,
    key_pool: KeyPool,
    sleep: float = 0.0,
    cache: Optional[Cache] = None,
    city: Optional[str] = None,
) -> Tuple[str, Optional[Dict[str, Any]]]:
    """
    把「城市名或坐标」解析为 "lng,lat" 坐标字符串。

    返回 (坐标字符串, 地理编码完整响应)。若输入已是坐标，则第二项为 None。
    sleep>0 时每次地理编码请求后间隔 sleep 秒（输入为坐标时不发请求、不间隔）。
    city 透传给 geocode 的 city 限定参数，用于同名歧义时锁定城市。
    """
    if is_coordinate(name_or_coord):
        return normalize_coordinate(name_or_coord), None
    data = geocode(name_or_coord, key_pool, sleep=sleep, cache=cache, city=city)
    geocodes = data["geocodes"]
    # 歧义校验：返回多个结果且分属不同省级行政区时提示（不中断，保持向后兼容）
    if len(geocodes) > 1:
        provinces = {g.get("province") for g in geocodes if g.get("province")}
        if len(provinces) > 1:
            first = geocodes[0]
            print(
                f"[提示] 城市名 {name_or_coord!r} 存在跨省歧义"
                f"（{', '.join(sorted(provinces))}），当前取首个结果"
                f" {first.get('formatted_address') or first.get('location')}。"
                f"可用 --city 限定到具体城市。",
                file=sys.stderr,
            )
    # 取第一个结果；保留其 formatted_address 用于展示
    first = geocodes[0]
    location = first.get("location")
    if not location:
        raise RuntimeError(f"地理编码结果缺少 location 字段：{first!r}")
    return normalize_coordinate(location), data
