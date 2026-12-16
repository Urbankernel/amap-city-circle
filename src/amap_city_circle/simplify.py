"""真实路径轨迹提取与 Douglas-Peucker 抽稀。"""

import math
from typing import Any, Dict, Optional, Tuple

from .constants import EARTH_RADIUS_M
from .utils import _to_int


def _coord_to_local_meters(coords: list) -> list:
    """把 (lng, lat) 坐标列表投影到近似的局部平面（米），以首点纬度做基准。"""
    if not coords:
        return []
    lat0 = math.radians(coords[0][1])
    cos_lat0 = math.cos(lat0)
    out = []
    for lng, lat in coords:
        x = EARTH_RADIUS_M * math.radians(lng) * cos_lat0
        y = EARTH_RADIUS_M * math.radians(lat)
        out.append((x, y))
    return out


def _perp_distance_sq(p: tuple, a: tuple, b: tuple) -> float:
    """点到线段 ab 的垂直距离平方（米制平面坐标）。"""
    px, py = p
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    denom = dx * dx + dy * dy
    if denom == 0.0:
        return (px - ax) ** 2 + (py - ay) ** 2
    t = ((px - ax) * dx + (py - ay) * dy) / denom
    t = max(0.0, min(1.0, t))
    cx, cy = ax + t * dx, ay + t * dy
    return (px - cx) ** 2 + (py - cy) ** 2


def simplify_coords(coords: list, tolerance: float = 0.0) -> list:
    """
    Douglas-Peucker 轨迹抽稀。tolerance 单位为米（>0 时生效，0 表示不抽稀）。
    返回抽稀后的坐标列表，首尾点始终保留。用显式栈实现，避免长轨迹递归栈溢出。
    """
    if tolerance <= 0 or len(coords) <= 2:
        return list(coords)
    pts = _coord_to_local_meters(coords)
    n = len(pts)
    keep = [False] * n
    keep[0] = keep[n - 1] = True
    tol2 = tolerance * tolerance
    stack = [(0, n - 1)]
    while stack:
        i, j = stack.pop()
        if j <= i + 1:
            continue
        max_d, max_idx = -1.0, -1
        for k in range(i + 1, j):
            d = _perp_distance_sq(pts[k], pts[i], pts[j])
            if d > max_d:
                max_d, max_idx = d, k
        if max_idx >= 0 and max_d > tol2:
            keep[max_idx] = True
            stack.append((i, max_idx))
            stack.append((max_idx, j))
    return [coords[k] for k in range(n) if keep[k]]


def extract_path_coords(path: Dict[str, Any], tolerance: float = 0.0) -> list:
    """
    从单个 path 中提取真实驾车轨迹坐标序列（拼接所有 steps 的 polyline）。
    返回 [(lng, lat), ...]，坐标为接口原始 GCJ-02，相邻重复点已去除；
    tolerance>0 时再做 Douglas-Peucker 抽稀（单位米）。
    """
    coords = []
    for step in path.get("steps") or []:
        poly = step.get("polyline") or ""
        for seg in poly.split(";"):
            seg = seg.strip()
            if not seg:
                continue
            parts = seg.split(",")
            if len(parts) != 2:
                continue
            try:
                lng, lat = float(parts[0]), float(parts[1])
            except ValueError:
                continue
            if coords and coords[-1] == (lng, lat):
                continue
            coords.append((lng, lat))
    if tolerance > 0:
        coords = simplify_coords(coords, tolerance)
    return coords


def pick_shortest_path(paths: list) -> Optional[Dict[str, Any]]:
    """
    从 paths（多条路径方案）中选取驾车时长最短的方案；
    时长并列时取驾车距离更短者。duration / distance 均为字符串，内部转数字比较。
    """
    if not paths:
        return None

    def key(p: Dict[str, Any]) -> Tuple[float, float]:
        dur = _to_int(p.get("duration"))
        dist = _to_int(p.get("distance"))
        return (
            float(dur) if dur is not None else float("inf"),
            float(dist) if dist is not None else float("inf"),
        )

    return min(paths, key=key)
