"""run_csv 端到端集成测试：mock 掉网络依赖，验证预 geocode 去重、fail-fast 跳过、
并发执行、straight_m=0 绕行系数置空的组合行为。全部离线。"""

import argparse

import pytest

import amap_city_circle.pipeline as pipeline
from amap_city_circle.auth import KeyPool

FAKE_DRIVING = {
    "status": "1",
    "infocode": "10000",
    "route": {
        "paths": [{
            "distance": "100000",
            "duration": "7200",
            "tolls": "50",
            "toll_distance": "5000",
            "strategy": "速度最快",
            "steps": [{"polyline": "120.3,36.06;120.4,36.07;121.6,38.9"}],
        }]
    },
}


def _make_args(tmp_path, csv_path, workers=2):
    return argparse.Namespace(
        dest_file=str(csv_path),
        encoding="auto",
        outdir=str(tmp_path / "out"),
        tianditu_tk="",
        carto_key="",
        sleep=0.0,
        strategy=10,
        extensions="all",
        simplify=0.0,
        keep_raw=False,
        skip_shp=True,
        skip_html=True,
        basemap="tianditu",
        top_k=0,
        city=None,
        ferry=0,
        workers=workers,
    )


def test_run_csv_pregeocode_dedup_and_fail_fast(tmp_path, monkeypatch):
    """3 城两两匹配（3 对）；「北京」geocode 失败，应只对唯一城市 geocode 一次、
    相关 pair 跳过，且只对成功城市对调一次驾车规划。"""
    csv_path = tmp_path / "cities.csv"
    csv_path.write_text("起点城市,终点城市,两两匹配城市\n,,青岛\n,,大连\n,,北京\n",
                        encoding="utf-8")

    resolve_calls = []
    fetch_calls = []

    def fake_resolve(name, key_pool, sleep=0.0, cache=None, city=None):
        resolve_calls.append(name)
        if name == "北京":
            raise RuntimeError("未解析到城市坐标")
        coords = {"青岛": "120.3,36.06", "大连": "121.6,38.9"}
        return coords[name], {"geocodes": [{"location": coords[name]}]}

    def fake_fetch(origin_pt, dest_pt, key_pool, strategy, extensions,
                   sleep=0.0, cache=None, ferry=0):
        fetch_calls.append((origin_pt, dest_pt))
        return FAKE_DRIVING, "{}"

    monkeypatch.setattr(pipeline, "resolve_point", fake_resolve)
    monkeypatch.setattr(pipeline, "fetch_driving", fake_fetch)

    rc = pipeline.run_csv(_make_args(tmp_path, csv_path), KeyPool(["KEY"]), None)

    assert rc == 0
    # 预 geocode 去重：3 个唯一城市各解析一次，而非每对 2 次（6 次）
    assert set(resolve_calls) == {"青岛", "大连", "北京"}
    assert len(resolve_calls) == 3
    # 只有青岛→大连成功触发驾车规划；含北京的两对被跳过
    assert len(fetch_calls) == 1

    summary = (tmp_path / "out" / "summary.csv").read_text(encoding="utf-8-sig")
    lines = [l for l in summary.strip().splitlines() if l.strip()]
    assert len(lines) == 2  # 表头 + 1 条成功记录
    assert "青岛" in lines[1] and "大连" in lines[1]


def test_run_csv_straight_zero_detour_none(tmp_path, monkeypatch):
    """两点 geocode 到同一坐标 → straight_m=0 → detour_ratio 应为空而非 0。"""
    csv_path = tmp_path / "cities.csv"
    csv_path.write_text("起点城市,终点城市,两两匹配城市\n,,A\n,,B\n", encoding="utf-8")

    def fake_resolve(name, key_pool, sleep=0.0, cache=None, city=None):
        return "120.3,36.06", {"geocodes": [{"location": "120.3,36.06"}]}

    def fake_fetch(origin_pt, dest_pt, key_pool, strategy, extensions,
                   sleep=0.0, cache=None, ferry=0):
        return FAKE_DRIVING, "{}"

    monkeypatch.setattr(pipeline, "resolve_point", fake_resolve)
    monkeypatch.setattr(pipeline, "fetch_driving", fake_fetch)

    rc = pipeline.run_csv(_make_args(tmp_path, csv_path, workers=1), KeyPool(["KEY"]), None)
    assert rc == 0

    summary = (tmp_path / "out" / "summary.csv").read_text(encoding="utf-8-sig")
    lines = [l for l in summary.strip().splitlines() if l.strip()]
    header = lines[0].split(",")
    assert header.index("detour_ratio") == 7
    # 起终点重合 → 绕行系数列为空（不是 0）
    assert lines[1].split(",")[7] == ""


def test_run_csv_failure_artifacts_on_total_failure(tmp_path, monkeypatch):
    """全量失败（geocode 失败 + 算路失败）也必须落盘失败清单与重跑清单。"""
    import csv as _csv

    csv_path = tmp_path / "cities.csv"
    csv_path.write_text("起点城市,终点城市,两两匹配城市\n,,青岛\n,,大连\n,,北京\n",
                        encoding="utf-8")

    def fake_resolve(name, key_pool, sleep=0.0, cache=None, city=None):
        if name == "北京":
            raise RuntimeError("未解析到城市坐标")
        coords = {"青岛": "120.3,36.06", "大连": "121.6,38.9"}
        return coords[name], {"geocodes": [{"location": coords[name]}]}

    def fake_fetch(origin_pt, dest_pt, key_pool, strategy, extensions,
                   sleep=0.0, cache=None, ferry=0):
        raise RuntimeError("接口超时")

    monkeypatch.setattr(pipeline, "resolve_point", fake_resolve)
    monkeypatch.setattr(pipeline, "fetch_driving", fake_fetch)

    rc = pipeline.run_csv(_make_args(tmp_path, csv_path), KeyPool(["KEY"]), None)
    assert rc == 1  # 无成功结果

    # 失败清单落盘（含 geocode 失败 + 算路失败两类）
    with open(tmp_path / "out" / "failures.csv", encoding="utf-8-sig", newline="") as f:
        rows = list(_csv.reader(f))
    assert rows[0] == ["type", "origin", "destination", "reason"]
    assert ["geocode", "北京", "", "未解析到城市坐标"] in rows
    assert ["route", "青岛", "大连", "接口超时"] in rows

    # 重跑清单只含算路失败对（geocode 失败无法重跑，不放进去）
    with open(tmp_path / "out" / "failed_pairs.csv", encoding="utf-8-sig", newline="") as f:
        rerun = list(_csv.reader(f))
    assert rerun[0] == ["起点城市", "终点城市"]
    assert ["青岛", "大连"] in rerun
    assert len(rerun) == 2  # 表头 + 1 条


def test_run_csv_rerun_mode_reads_explicit_pairs(tmp_path, monkeypatch):
    """--rerun 模式应把 CSV 当作显式对列表（不做两两匹配/笛卡尔积）。"""
    csv_path = tmp_path / "failed_pairs.csv"
    csv_path.write_text("起点城市,终点城市\n青岛,大连\n", encoding="utf-8")

    def fake_resolve(name, key_pool, sleep=0.0, cache=None, city=None):
        coords = {"青岛": "120.3,36.06", "大连": "121.6,38.9"}
        return coords[name], {"geocodes": [{"location": coords[name]}]}

    def fake_fetch(origin_pt, dest_pt, key_pool, strategy, extensions,
                   sleep=0.0, cache=None, ferry=0):
        return FAKE_DRIVING, "{}"

    monkeypatch.setattr(pipeline, "resolve_point", fake_resolve)
    monkeypatch.setattr(pipeline, "fetch_driving", fake_fetch)

    args = _make_args(tmp_path, csv_path, workers=1)
    args.rerun = True
    rc = pipeline.run_csv(args, KeyPool(["KEY"]), None)
    assert rc == 0

    # 显式 1 对 → summary 只有 1 条记录
    summary = (tmp_path / "out" / "summary.csv").read_text(encoding="utf-8-sig")
    lines = [l for l in summary.strip().splitlines() if l.strip()]
    assert len(lines) == 2  # 表头 + 1 条
