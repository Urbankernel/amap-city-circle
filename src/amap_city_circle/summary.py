"""汇总与摘要：top-K 过滤、汇总 CSV、矩阵 CSV、控制台摘要。"""

import os
from typing import Any, Dict, Optional

from .utils import _to_float, _to_int


def apply_topk(results: list, mode: str, k: int) -> list:
    """
    top-K 过滤：返回应保留的 result 下标（升序）。
    - cross 模式：按 origin 分组，每个起点保留驾车时长最短的 K 个终点；
    - pairwise 模式：每条边计入两端城市，每个城市保留最短 K 条边（对称 kNN）。
    k <= 0 表示不过滤（全连）。
    """
    if k <= 0:
        return list(range(len(results)))
    by_node: Dict[str, list] = {}
    for i, r in enumerate(results):
        by_node.setdefault(r["origin"], []).append((r["duration_s"], i))
        if mode == "pairwise":
            by_node.setdefault(r["destination"], []).append((r["duration_s"], i))
    keep = set()
    for items in by_node.values():
        items.sort()
        for _, i in items[:k]:
            keep.add(i)
    return sorted(keep)


def write_summary_csv(path: str, results: list) -> None:
    """写出批量汇总 CSV（每对一行，utf-8-sig 以便 Excel 直接打开；时长单位：小时）。"""
    import csv
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow([
            "origin", "destination", "straight_distance_km", "driving_distance_km",
            "driving_duration_hour", "tolls", "toll_distance_km", "detour_ratio", "strategy",
        ])
        for r in results:
            w.writerow([
                r["origin"],
                r["destination"],
                round(r["straight_km"], 3),
                round(r["distance_km"], 2),
                round(r["duration_hour"], 2),
                r.get("tolls"),
                round((r["toll_distance_m"] or 0) / 1000.0, 2),
                ("" if r["detour_ratio"] is None else round(r["detour_ratio"], 3)),
                r.get("strategy"),
            ])


def write_matrix_csv(
    path: str, origins: list, destinations: list, mode: str, results: list, field: str
) -> None:
    """
    写矩阵 CSV（行=起点、列=终点）。field 为取值字段名（duration_hour / distance_km / straight_km）。
    pairwise 模式下对称填充（(o,d) 与 (d,o) 取同一值）。
    """
    import csv
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    lookup = {(r["origin"], r["destination"]): r[field] for r in results}

    def _fmt(v: float) -> str:
        if v is None:
            return ""
        return f"{round(v, 2 if field != 'straight_km' else 3)}"

    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow([""] + list(destinations))
        for o in origins:
            row = [o]
            for d in destinations:
                v = lookup.get((o, d))
                if v is None and mode == "pairwise":
                    v = lookup.get((d, o))
                row.append(_fmt(v))
            w.writerow(row)


def print_summary(
    origin_name: str,
    destination_name: str,
    origin_pt: str,
    destination_pt: str,
    data: Dict[str, Any],
    saved_paths: Dict[str, str],
    straight_km: Optional[float] = None,
) -> None:
    print("=" * 64)
    print("高德驾车路径规划 · 结果摘要")
    print("=" * 64)
    print(f"起点：{origin_name}  ({origin_pt})")
    print(f"终点：{destination_name}  ({destination_pt})")
    if straight_km is not None:
        print(f"直线距离（Haversine）：{straight_km:.3f} km（{straight_km * 1000:.0f} m）")
    print("-" * 64)

    if str(data.get("status", "")) != "1":
        print(f"[调用失败] status={data.get('status')} "
              f"infocode={data.get('infocode')} info={data.get('info')}")
        return

    route = data.get("route") or {}
    paths = route.get("paths") or []
    print(f"返回路径方案数：{data.get('count')}（extensions 含全部字段）")
    for i, p in enumerate(paths, 1):
        distance = _to_int(p.get("distance"))
        duration = _to_int(p.get("duration"))
        print(f"  ── 方案 {i} ──")
        print(f"    驾车距离：{distance} 米（{_to_float(distance) and distance/1000:.2f} 公里）" if distance is not None else "    驾车距离：—")
        if duration is not None:
            hours, rem = divmod(duration, 3600)
            minutes = rem // 60
            print(f"    驾车时长：{duration} 秒（约 {hours} 小时 {minutes} 分钟）")
        print(f"    过路费：{p.get('tolls')} 元｜收费距离：{p.get('toll_distance')} 米")
        print(f"    红绿灯数：{p.get('traffic_lights')}｜限行：{p.get('restriction')}")
        print(f"    策略：{p.get('strategy')}｜步骤数：{len(p.get('steps') or [])}")

    print("-" * 64)
    print("已完整落盘（保留接口返回的全部字段）：")
    for label, path in saved_paths.items():
        print(f"  · {label}: {path}")
    print("=" * 64)
