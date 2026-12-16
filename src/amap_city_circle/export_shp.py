"""Shapefile 导出：单对路径、批量合并路径线、城市点要素。"""

import sys
from typing import Any, Dict, Optional, Tuple

from .constants import _WGS84_PRJ
from .utils import save_text


def export_route_shp(
    geojson: Dict[str, Any],
    out_base: str,
    origin_name: str,
    destination_name: str,
) -> Optional[str]:
    """
    用 pyshp 把真实路径导出为 Shapefile（POLYLINE，WGS-84）。
    每条 path 一条记录；未安装 pyshp 时返回 None（跳过，不影响其他产物）。
    """
    try:
        import shapefile
    except ImportError:
        print("[提示] 未安装 pyshp，跳过 SHP 导出（可 `pip install pyshp`）。", file=sys.stderr)
        return None

    w = shapefile.Writer(out_base, shapeType=shapefile.POLYLINE, encoding="utf-8")
    # SHP 字段名受 10 字符限制
    w.field("path_idx", "N", 5, 0)
    w.field("dist_m", "N", 15, 0)
    w.field("dur_s", "N", 15, 0)
    w.field("tolls", "N", 12, 2)
    w.field("toll_m", "N", 15, 0)
    w.field("lights", "N", 10, 0)
    w.field("strategy", "C", 60)
    w.field("origin", "C", 60)
    w.field("dest", "C", 60)

    n = 0
    for feat in geojson.get("features", []):
        if feat.get("geometry", {}).get("type") != "LineString":
            continue
        coords = feat["geometry"]["coordinates"]
        props = feat.get("properties", {})
        w.line([[(c[0], c[1]) for c in coords]])
        w.record(
            int(props.get("path_index") or 0),
            int(props.get("distance_m") or 0),
            int(props.get("duration_s") or 0),
            float(props.get("tolls") or 0),
            int(props.get("toll_distance_m") or 0),
            int(props.get("traffic_lights") or 0),
            str(props.get("strategy") or ""),
            origin_name,
            destination_name,
        )
        n += 1
    w.close()
    save_text(out_base + ".prj", _WGS84_PRJ)
    save_text(out_base + ".cpg", "UTF-8")
    return (out_base + ".shp") if n else None


def export_lines_shp(geojson: Dict[str, Any], out_base: str) -> Optional[str]:
    """把合并后的最短路线导出为 Shapefile（POLYLINE，每条 LineString 一条记录）。"""
    try:
        import shapefile
    except ImportError:
        print("[提示] 未安装 pyshp，跳过合并 SHP 导出。", file=sys.stderr)
        return None
    w = shapefile.Writer(out_base, shapeType=shapefile.POLYLINE, encoding="utf-8")
    w.field("origin", "C", 60)
    w.field("dest", "C", 60)
    w.field("dist_m", "N", 15, 0)
    w.field("dur_s", "N", 15, 0)
    w.field("tolls", "N", 12, 2)
    w.field("toll_m", "N", 15, 0)
    w.field("detour", "N", 12, 3)  # -1 表示绕行系数无定义（直线距离为 0）
    w.field("strategy", "C", 60)
    n = 0
    for feat in geojson.get("features", []):
        if feat.get("geometry", {}).get("type") != "LineString":
            continue
        coords = feat["geometry"]["coordinates"]
        props = feat.get("properties", {})
        w.line([[(c[0], c[1]) for c in coords]])
        w.record(
            str(props.get("origin") or ""),
            str(props.get("destination") or ""),
            int(props.get("distance_m") or 0),
            int(props.get("duration_s") or 0),
            float(props.get("tolls") or 0),
            int(props.get("toll_distance_m") or 0),
            -1.0 if props.get("detour_ratio") is None else float(props.get("detour_ratio")),
            str(props.get("strategy") or ""),
        )
        n += 1
    w.close()
    save_text(out_base + ".prj", _WGS84_PRJ)
    save_text(out_base + ".cpg", "UTF-8")
    return (out_base + ".shp") if n else None


def export_city_points_shp(
    city_coords: Dict[str, Tuple[float, float]],
    mode: str,
    origins: list,
    destinations: list,
    out_base: str,
) -> Optional[str]:
    """
    把所有城市（起点 / 终点 / 两两匹配）导出为点要素 Shapefile（POINT，WGS-84）。

    - city_coords：{城市名: (lng, lat)}，坐标来自成功地理编码的结果；
      无坐标（地理编码失败）的城市不会写入。
    - role 取值：两两匹配 / 起点 / 终点 / 起点终点。
    """
    try:
        import shapefile
    except ImportError:
        print("[提示] 未安装 pyshp，跳过城市点要素 SHP 导出。", file=sys.stderr)
        return None

    origin_set = set(origins)
    dest_set = set(destinations)

    def _role(name: str) -> str:
        if mode == "pairwise":
            return "两两匹配"
        if name in origin_set and name in dest_set:
            return "起点/终点"
        if name in origin_set:
            return "起点"
        return "终点"

    # 城市顺序：origins ∪ destinations（去重、保持 CSV 出现顺序）
    all_cities = list(dict.fromkeys(list(origins) + list(destinations)))

    w = shapefile.Writer(out_base, shapeType=shapefile.POINT, encoding="utf-8")
    w.field("name", "C", 60)
    w.field("role", "C", 20)
    w.field("lng", "N", 15, 6)
    w.field("lat", "N", 15, 6)

    n = 0
    for name in all_cities:
        coord = city_coords.get(name)
        if not coord:
            continue
        lng, lat = coord
        w.point(float(lng), float(lat))
        w.record(name, _role(name), round(float(lng), 6), round(float(lat), 6))
        n += 1
    w.close()
    save_text(out_base + ".prj", _WGS84_PRJ)
    save_text(out_base + ".cpg", "UTF-8")
    return (out_base + ".shp") if n else None
