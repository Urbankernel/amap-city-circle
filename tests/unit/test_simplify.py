"""simplify 模块单元测试：Douglas-Peucker 抽稀与最短路径选取。"""

from amap_city_circle.simplify import (
    extract_path_coords,
    pick_shortest_path,
    simplify_coords,
)


def test_simplify_zero_tolerance_noop():
    coords = [(116.0, 39.0), (116.5, 39.5), (117.0, 39.0)]
    assert simplify_coords(coords, tolerance=0.0) == coords


def test_simplify_few_points_noop():
    coords = [(116.0, 39.0), (116.5, 39.5)]
    assert simplify_coords(coords, tolerance=10.0) == coords


def test_simplify_collinear_reduces_to_endpoints():
    # 共线 200 点 → 抽稀后仅剩首尾 2 点
    coords = [(116.0 + i * 0.005, 39.0) for i in range(200)]
    out = simplify_coords(coords, tolerance=10.0)
    assert len(out) == 2
    assert out[0] == coords[0]
    assert out[-1] == coords[-1]


def test_simplify_preserves_corner():
    # 折线拐角应保留：L 形折线 → 3 点
    coords = [(0, 0), (1, 0), (2, 0), (2, 1), (2, 2)]
    out = simplify_coords(coords, tolerance=0.1)
    assert out == [(0, 0), (2, 0), (2, 2)]


def test_pick_shortest_path_empty():
    assert pick_shortest_path([]) is None
    assert pick_shortest_path(None) is None


def test_pick_shortest_path_by_duration():
    paths = [
        {"duration": "7200", "distance": "300000"},
        {"duration": "6800", "distance": "310000"},
    ]
    assert pick_shortest_path(paths) == paths[1]


def test_pick_shortest_path_tie_breaks_by_distance():
    paths = [
        {"duration": "6800", "distance": "320000"},
        {"duration": "6800", "distance": "310000"},
    ]
    assert pick_shortest_path(paths) == paths[1]


def test_extract_path_coords_from_steps():
    path = {
        "steps": [
            {"polyline": "116.0,39.0;116.1,39.1"},
            {"polyline": "116.1,39.1;116.2,39.2"},  # 衔接点去重
        ]
    }
    coords = extract_path_coords(path, tolerance=0.0)
    assert coords == [(116.0, 39.0), (116.1, 39.1), (116.2, 39.2)]


def test_extract_path_coords_empty():
    assert extract_path_coords({"steps": []}) == []
    assert extract_path_coords({}) == []
