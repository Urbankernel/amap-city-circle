"""契约测试：输出文件 Schema（CSV 表头 / GeoJSON 结构 / SHP 字段）。"""

import csv

import pytest

from amap_city_circle.export_geojson import build_network_geojson, build_route_geojson
from amap_city_circle.summary import write_matrix_csv, write_summary_csv


def _sample_results():
    return [
        {
            "origin": "济南",
            "destination": "青岛",
            "origin_wgs": (117.12, 36.65),
            "dest_wgs": (120.38, 36.07),
            "coords": [[117.12, 36.65], [118.0, 36.4], [120.38, 36.07]],
            "straight_km": 299.4,
            "distance_m": 355920,
            "distance_km": 355.92,
            "duration_s": 13824,
            "duration_hour": 3.84,
            "tolls": 150,
            "toll_distance_m": 329650,
            "detour_ratio": 1.189,
            "strategy": "速度最快",
            "color": "#00a651",
        }
    ]


# ---------------------------------------------------------------------------
# CSV 契约
# ---------------------------------------------------------------------------
def test_summary_csv_header(tmp_path):
    p = tmp_path / "summary.csv"
    write_summary_csv(str(p), _sample_results())
    with open(p, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.reader(f))
    assert rows[0] == [
        "origin", "destination", "straight_distance_km", "driving_distance_km",
        "driving_duration_hour", "tolls", "toll_distance_km", "detour_ratio", "strategy",
    ]
    assert len(rows) == 2  # 表头 + 1 数据行
    assert rows[1][0] == "济南"
    assert rows[1][1] == "青岛"


def test_matrix_csv_header_and_symmetry(tmp_path):
    results = _sample_results()
    # cross 模式：非对称（只有 济南→青岛）
    p = tmp_path / "duration_matrix.csv"
    write_matrix_csv(str(p), ["济南", "青岛"], ["济南", "青岛"], "cross", results, "duration_hour")
    with open(p, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.reader(f))
    assert rows[0] == ["", "济南", "青岛"]  # 表头角为空


def test_matrix_csv_pairwise_symmetry(tmp_path):
    results = [
        dict(_sample_results()[0]),
        dict(_sample_results()[0],
             origin="青岛", destination="济南",
             origin_wgs=(120.38, 36.07), dest_wgs=(117.12, 36.65)),
    ]
    p = tmp_path / "duration_matrix.csv"
    write_matrix_csv(str(p), ["济南", "青岛"], ["济南", "青岛"], "pairwise", results, "duration_hour")
    with open(p, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.reader(f))
    # 对称填充：rows[1][2]（济南→青岛）与 rows[2][1]（青岛→济南）相等
    assert rows[1][2] == rows[2][1]
    assert rows[1][2] == "3.84"


# ---------------------------------------------------------------------------
# GeoJSON 契约
# ---------------------------------------------------------------------------
def test_network_geojson_structure():
    geojson = build_network_geojson(_sample_results())
    assert geojson["type"] == "FeatureCollection"
    assert geojson["crs"]["properties"]["name"] == "WGS84"
    types = {f["geometry"]["type"] for f in geojson["features"]}
    assert "Point" in types and "LineString" in types


def test_network_geojson_line_properties():
    geojson = build_network_geojson(_sample_results())
    lines = [f for f in geojson["features"] if f["geometry"]["type"] == "LineString"]
    assert len(lines) == 1
    props = lines[0]["properties"]
    for key in ("origin", "destination", "distance_m", "duration_s",
                "detour_ratio", "strategy", "color"):
        assert key in props


def test_route_geojson_structure():
    data = {
        "route": {
            "paths": [
                {
                    "distance": "355920", "duration": "13824", "tolls": "150",
                    "toll_distance": "329650", "traffic_lights": "22",
                    "strategy": "速度最快",
                    "steps": [{"polyline": "117.12,36.65;120.38,36.07"}],
                }
            ]
        }
    }
    geojson = build_route_geojson("济南", "青岛", "117.12,36.65", "120.38,36.07", data)
    assert geojson["crs"]["properties"]["name"] == "WGS84"
    roles = [f["properties"].get("role") for f in geojson["features"]]
    assert "origin" in roles and "destination" in roles
    lines = [f for f in geojson["features"] if f["geometry"]["type"] == "LineString"]
    assert len(lines) == 1


def test_route_geojson_wgs84_offset():
    # 输出 LineString 坐标应为 WGS-84（与输入 GCJ-02 有偏移）
    data = {
        "route": {
            "paths": [
                {
                    "distance": "1000", "duration": "600", "tolls": "0",
                    "toll_distance": "0", "traffic_lights": "0",
                    "strategy": "速度最快",
                    "steps": [{"polyline": "116.4074,39.9042"}],
                }
            ]
        }
    }
    geojson = build_route_geojson("北京", "北京", "116.4074,39.9042", "116.4074,39.9042", data)
    line = next(f for f in geojson["features"] if f["geometry"]["type"] == "LineString")
    coord = line["geometry"]["coordinates"][0]
    assert (coord[0], coord[1]) != (116.4074, 39.9042)


# ---------------------------------------------------------------------------
# Shapefile 契约（可选依赖 pyshp，未安装时自动跳过）
# ---------------------------------------------------------------------------
def test_shp_export_and_fields(tmp_path):
    pytest.importorskip("shapefile")
    from amap_city_circle.export_shp import export_lines_shp

    geojson = build_network_geojson(_sample_results())
    shp_path = export_lines_shp(geojson, str(tmp_path / "routes"))
    assert shp_path is not None

    import shapefile
    reader = shapefile.Reader(shp_path)
    fields = [f[0] for f in reader.fields[1:]]  # 去掉首位的删除标记字段
    assert fields == [
        "origin", "dest", "dist_m", "dur_s", "tolls", "toll_m", "detour", "strategy"
    ]
