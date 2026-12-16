"""GeoJSON 构建：单对路径 GeoJSON、批量网络 GeoJSON。"""

from typing import Any, Dict, Tuple

from .crs import gcj02_to_wgs84
from .simplify import extract_path_coords
from .utils import _to_int


def build_route_geojson(
    origin_name: str,
    destination_name: str,
    origin_pt: str,
    destination_pt: str,
    data: Dict[str, Any],
    crs: str = "wgs84",
    simplify: float = 0.0,
) -> Dict[str, Any]:
    """
    把驾车路径构建为 GeoJSON FeatureCollection：
    - 每条 path 一个 LineString（真实轨迹）；
    - 起 / 终点各一个 Point。
    crs="wgs84" 时做 GCJ-02 → WGS-84 转换（默认），"gcj02" 则保留原值。
    simplify>0 时对轨迹做 Douglas-Peucker 抽稀（单位米）。
    """
    def conv(lng: float, lat: float) -> Tuple[float, float]:
        if crs == "wgs84":
            return gcj02_to_wgs84(lng, lat)
        return lng, lat

    features: list = []
    route = data.get("route") or {}
    paths = route.get("paths") or []

    # 起终点（Point）
    for pt, name, role in (
        (origin_pt, origin_name, "origin"),
        (destination_pt, destination_name, "destination"),
    ):
        lng, lat = (float(x) for x in pt.split(","))
        clng, clat = conv(lng, lat)
        features.append({
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [clng, clat]},
            "properties": {"name": name, "role": role},
        })

    # 每条路径（LineString）
    for i, p in enumerate(paths, 1):
        coords = extract_path_coords(p, tolerance=simplify)
        if not coords:
            continue
        wgs = [[conv(x, y)[0], conv(x, y)[1]] for x, y in coords]
        features.append({
            "type": "Feature",
            "geometry": {"type": "LineString", "coordinates": wgs},
            "properties": {
                "path_index": i,
                "distance_m": _to_int(p.get("distance")) or 0,
                "duration_s": _to_int(p.get("duration")) or 0,
                "tolls": p.get("tolls"),
                "toll_distance_m": _to_int(p.get("toll_distance")) or 0,
                "traffic_lights": _to_int(p.get("traffic_lights")) or 0,
                "strategy": p.get("strategy"),
                "num_points": len(wgs),
            },
        })

    crs_name = "WGS84" if crs == "wgs84" else "GCJ02"
    return {
        "type": "FeatureCollection",
        "crs": {"type": "name", "properties": {"name": crs_name}},
        "features": features,
    }


def build_network_geojson(results: list) -> Dict[str, Any]:
    """
    把多个城市对的最短路线合并为一个 FeatureCollection：
    - 起点（role=origin）与终点（role=destination）各一个 Point，同名城市合并为起点；
    - 每个城市对一条 LineString，标注 origin/destination/距离/时长/收费/绕行系数/策略/颜色。
    """
    features = []
    origin_seen = set()
    dest_seen = set()
    for r in results:
        o = r["origin"]
        if o not in origin_seen:
            origin_seen.add(o)
            features.append({
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": list(r["origin_wgs"])},
                "properties": {"name": o, "role": "origin"},
            })
    for r in results:
        d = r["destination"]
        if d not in dest_seen and d not in origin_seen:
            dest_seen.add(d)
            features.append({
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": list(r["dest_wgs"])},
                "properties": {"name": d, "role": "destination"},
            })
    for r in results:
        features.append({
            "type": "Feature",
            "geometry": {"type": "LineString", "coordinates": r["coords"]},
            "properties": {
                "origin": r["origin"],
                "destination": r["destination"],
                "distance_m": r["distance_m"],
                "duration_s": r["duration_s"],
                "tolls": r["tolls"],
                "toll_distance_m": r["toll_distance_m"],
                "detour_ratio": r["detour_ratio"],
                "strategy": r["strategy"],
                "color": r["color"],
            },
        })
    return {
        "type": "FeatureCollection",
        "crs": {"type": "name", "properties": {"name": "WGS84"}},
        "features": features,
    }
