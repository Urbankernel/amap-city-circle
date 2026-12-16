"""metrics 模块单元测试：城市级指标（等时圈/中心性/紧密度/辐射力/最近邻）。"""

import pytest

from amap_city_circle.metrics import (
    betweenness_centrality,
    build_matrix,
    circle_cohesion,
    closeness_centrality,
    compute_city_metrics,
    nearest_neighbor,
    radiance_index,
    within_counts,
)


def test_build_matrix_symmetric_and_dedup():
    pairs = [("A", "B", 2.0), ("B", "A", 3.0), ("A", "B", 1.5)]
    matrix, cities = build_matrix(pairs)
    assert cities == ["A", "B"]
    # 重复出现取更短者，且对称
    assert matrix["A"]["B"] == 1.5
    assert matrix["B"]["A"] == 1.5


def test_within_counts_cumulative():
    matrix = {
        "A": {"B": 0.5, "C": 2.5, "D": 6.0},
        "B": {"A": 0.5, "C": 3.0, "D": 5.5},
        "C": {"A": 2.5, "B": 3.0, "D": 4.0},
        "D": {"A": 6.0, "B": 5.5, "C": 4.0},
    }
    cities = ["A", "B", "C", "D"]
    wc = within_counts(matrix, cities, bins=(1, 2, 3, 5, 8))
    # A: 1h=1(B), 2h=1, 3h=2(B,C), 5h=2, 8h=3(B,C,D)
    assert wc["A"]["within_1h_count"] == 1
    assert wc["A"]["within_2h_count"] == 1
    assert wc["A"]["within_3h_count"] == 2
    assert wc["A"]["within_5h_count"] == 2
    assert wc["A"]["within_8h_count"] == 3


def test_closeness_centrality():
    matrix = {
        "A": {"B": 1.0, "C": 2.0},
        "B": {"A": 1.0, "C": 1.0},
        "C": {"A": 2.0, "B": 1.0},
    }
    cities = ["A", "B", "C"]
    cl = closeness_centrality(matrix, cities)
    # (n-1)/Σt：A=2/(1+2)=2/3, B=2/(1+1)=1.0, C=2/(2+1)=2/3
    assert cl["B"] == pytest.approx(1.0)
    assert cl["A"] == pytest.approx(2 / 3)
    assert cl["C"] == pytest.approx(2 / 3)


def test_betweenness_identifies_bridge_nodes():
    # 非三角不等式图：A-C 直连 10h，但 A-B-C 仅 2h，B 是必经枢纽
    matrix = {
        "A": {"B": 1.0, "C": 10.0, "D": 10.0},
        "B": {"A": 1.0, "C": 1.0, "D": 10.0},
        "C": {"A": 10.0, "B": 1.0, "D": 1.0},
        "D": {"A": 10.0, "B": 10.0, "C": 1.0},
    }
    cities = ["A", "B", "C", "D"]
    bt = betweenness_centrality(matrix, cities)
    # B、C 是枢纽（介数 > 0），端点 A、D 介数为 0
    assert bt["B"] > 0
    assert bt["C"] > 0
    assert bt["A"] == pytest.approx(0.0)
    assert bt["D"] == pytest.approx(0.0)


def test_circle_cohesion_tight():
    # A 可达圈(3h)={B,C}，B-C=1h≤3h → 完全抱团 = 1.0
    matrix = {
        "A": {"B": 1.0, "C": 2.0},
        "B": {"A": 1.0, "C": 1.0},
        "C": {"A": 2.0, "B": 1.0},
    }
    co = circle_cohesion(matrix, ["A", "B", "C"], threshold=3.0)
    assert co["A"] == pytest.approx(1.0)


def test_circle_cohesion_loose():
    # A 可达圈={B,C}，但 B-C=10h>3h → 松散 = 0.0
    matrix = {
        "A": {"B": 1.0, "C": 2.0},
        "B": {"A": 1.0, "C": 10.0},
        "C": {"A": 2.0, "B": 10.0},
    }
    co = circle_cohesion(matrix, ["A", "B", "C"], threshold=3.0)
    assert co["A"] == pytest.approx(0.0)


def test_radiance_index_weights():
    matrix = {
        "A": {"B": 0.5, "C": 2.5, "D": 9.0},
        "B": {"A": 0.5, "C": 3.0, "D": 8.0},
        "C": {"A": 2.5, "B": 3.0, "D": 7.0},
        "D": {"A": 9.0, "B": 8.0, "C": 7.0},
    }
    rd = radiance_index(matrix, ["A", "B", "C", "D"])
    # A: 0.5h→5, 2.5h→3, 9h→0 = 8
    assert rd["A"] == pytest.approx(8.0)


def test_nearest_neighbor():
    matrix = {
        "A": {"B": 1.0, "C": 3.0},
        "B": {"A": 1.0, "C": 2.0},
        "C": {"A": 3.0, "B": 2.0},
    }
    nn = nearest_neighbor(matrix, ["A", "B", "C"], k=1)
    assert nn["A"] == [("B", 1.0)]
    assert nn["B"] == [("A", 1.0)]
    assert nn["C"] == [("B", 2.0)]


def test_compute_city_metrics_end_to_end():
    pairs = [("A", "B", 1.0), ("A", "C", 2.0), ("B", "C", 1.5)]
    data = compute_city_metrics(pairs)
    assert set(data["cities"]) == {"A", "B", "C"}
    assert len(data["rows"]) == 3
    row_by_city = {r["city"]: r for r in data["rows"]}
    a = row_by_city["A"]
    # 字段齐全
    for key in ("within_1h_count", "closeness", "betweenness", "circle_cohesion",
                "radiance_index", "nearest_neighbor", "nearest_neighbor_hours"):
        assert key in a
    # A 最近邻是 B（1h < 2h）
    assert a["nearest_neighbor"] == "B"
    assert a["nearest_neighbor_hours"] == pytest.approx(1.0)
