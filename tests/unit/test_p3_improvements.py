"""P3 改进点单元测试：显式重跑清单、失败落盘、Leaflet 内联。均不联网。"""

import csv

import pytest

from amap_city_circle.csv_input import read_explicit_pairs
from amap_city_circle.export_html import _load_leaflet_assets
from amap_city_circle.pipeline import _write_failure_artifacts


# ---------------------------------------------------------------------------
# 显式对模式（read_explicit_pairs）
# ---------------------------------------------------------------------------
def test_read_explicit_pairs_basic(tmp_path):
    csv_path = tmp_path / "failed_pairs.csv"
    csv_path.write_text("起点城市,终点城市\n青岛,大连\n济南,烟台\n", encoding="utf-8")
    info = read_explicit_pairs(str(csv_path))
    assert info["mode"] == "explicit"
    assert info["pairs"] == [("青岛", "大连"), ("济南", "烟台")]
    assert info["origins"] == ["青岛", "济南"]
    assert info["destinations"] == ["大连", "烟台"]


def test_read_explicit_pairs_skips_header_and_blanks(tmp_path):
    csv_path = tmp_path / "p.csv"
    csv_path.write_text("起点城市,终点城市\n青岛,大连\n\n,烟台\n", encoding="utf-8")
    info = read_explicit_pairs(str(csv_path))
    assert info["pairs"] == [("青岛", "大连")]


def test_read_explicit_pairs_empty_raises(tmp_path):
    csv_path = tmp_path / "empty.csv"
    csv_path.write_text("起点城市,终点城市\n", encoding="utf-8")
    with pytest.raises(ValueError):
        read_explicit_pairs(str(csv_path))


# ---------------------------------------------------------------------------
# 失败清单落盘（_write_failure_artifacts）
# ---------------------------------------------------------------------------
def test_write_failure_artifacts_both_types(tmp_path):
    failed_cities = ["北京"]
    failed_city_reasons = {"北京": "地理编码无结果"}
    failures = [("青岛", "大连", "接口超时"), ("济南", "烟台", "无路径")]
    _write_failure_artifacts(str(tmp_path), failed_cities, failed_city_reasons, failures)

    with open(tmp_path / "failures.csv", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.reader(f))
    assert rows[0] == ["type", "origin", "destination", "reason"]
    assert ["geocode", "北京", "", "地理编码无结果"] in rows
    assert ["route", "青岛", "大连", "接口超时"] in rows
    assert ["route", "济南", "烟台", "无路径"] in rows

    with open(tmp_path / "failed_pairs.csv", encoding="utf-8-sig", newline="") as f:
        rerun = list(csv.reader(f))
    assert rerun[0] == ["起点城市", "终点城市"]
    assert ["青岛", "大连"] in rerun
    assert ["济南", "烟台"] in rerun


def test_write_failure_artifacts_geocode_only(tmp_path):
    # 只有 geocode 失败、无算路失败时：写 failures.csv，不写重跑清单
    _write_failure_artifacts(str(tmp_path), ["北京"], {"北京": "x"}, [])
    assert (tmp_path / "failures.csv").exists()
    assert not (tmp_path / "failed_pairs.csv").exists()


# ---------------------------------------------------------------------------
# Leaflet 内联（_load_leaflet_assets）
# ---------------------------------------------------------------------------
def test_load_leaflet_assets_inline():
    css, js = _load_leaflet_assets()
    assert "Leaflet 1.9.4" in js
    assert ".leaflet-pane" in css
    assert "data:image/png;base64" in css  # 图片已 base64 内联
    assert "images/layers.png" not in css  # 原始相对路径已被替换
    assert "unpkg.com" not in css and "unpkg.com" not in js
