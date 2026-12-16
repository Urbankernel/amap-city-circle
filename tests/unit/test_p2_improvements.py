"""P2 改进点专项测试：ferry 透传、绕行系数置空、geocode city 限定与歧义校验、
预 geocode 去重涉及的 cache key、KeyPool / Cache 线程安全。全部不联网。"""

import threading

import pytest

from amap_city_circle.auth import KeyPool
from amap_city_circle.cache import Cache
from amap_city_circle.route import build_driving_url


# ---------------------------------------------------------------------------
# ferry 可配
# ---------------------------------------------------------------------------
def test_build_driving_url_ferry_default_zero():
    url = build_driving_url("116,39", "117,40", "KEY", 10, "all")
    assert "ferry=0" in url


def test_build_driving_url_ferry_one():
    url = build_driving_url("116,39", "117,40", "KEY", 10, "all", ferry=1)
    assert "ferry=1" in url


def test_fetch_driving_cache_key_includes_ferry(monkeypatch):
    """cache key 必须把 ferry 纳入维度，否则 ferry=0/1 结果互相污染。"""
    from amap_city_circle import route

    captured = {}

    class FakeCache:
        def get(self, key):
            captured["get"] = key
            return None

        def set(self, key, data, raw):
            captured["set"] = key

    fake_data = {"status": "1", "infocode": "10000", "route": {"paths": []}}

    def fake_get_json(build, key_pool, api_name, sleep=0.0):
        captured["url"] = build("KEY")
        return fake_data, "{}"

    monkeypatch.setattr(route, "http_get_json_with_keys", fake_get_json)

    route.fetch_driving("116,39", "117,40", KeyPool(["KEY"]), 10, "all",
                        cache=FakeCache(), ferry=1)

    assert captured["set"].endswith("|1"), captured["set"]
    assert captured["get"].endswith("|1"), captured["get"]
    assert "ferry=1" in captured["url"]


def test_fetch_driving_cache_key_default_ferry(monkeypatch):
    from amap_city_circle import route

    captured = {}

    class FakeCache:
        def get(self, key):
            captured["get"] = key
            return None

        def set(self, key, data, raw):
            captured["set"] = key

    fake_data = {"status": "1", "infocode": "10000", "route": {"paths": []}}

    def fake_get_json(build, key_pool, api_name, sleep=0.0):
        return fake_data, "{}"

    monkeypatch.setattr(route, "http_get_json_with_keys", fake_get_json)

    route.fetch_driving("116,39", "117,40", KeyPool(["KEY"]), 10, "all",
                        cache=FakeCache())

    assert captured["set"].endswith("|0"), captured["set"]


# ---------------------------------------------------------------------------
# straight_m=0 绕行系数置空
# ---------------------------------------------------------------------------
def test_write_summary_csv_detour_none_writes_empty(tmp_path):
    from amap_city_circle.summary import write_summary_csv

    results = [{
        "origin": "A", "destination": "B",
        "straight_km": 0.0, "distance_km": 100.0, "duration_hour": 1.5,
        "tolls": 50, "toll_distance_m": 10000, "detour_ratio": None,
        "strategy": "速度最快",
    }]
    p = tmp_path / "s.csv"
    write_summary_csv(str(p), results)
    lines = p.read_text(encoding="utf-8-sig").strip().splitlines()
    header = lines[0].split(",")
    assert header.index("detour_ratio") == 7
    assert lines[1].split(",")[7] == ""


def test_write_summary_csv_detour_value_kept(tmp_path):
    from amap_city_circle.summary import write_summary_csv

    results = [{
        "origin": "A", "destination": "B",
        "straight_km": 50.0, "distance_km": 100.0, "duration_hour": 1.5,
        "tolls": 50, "toll_distance_m": 10000, "detour_ratio": 2.0,
        "strategy": "速度最快",
    }]
    p = tmp_path / "s.csv"
    write_summary_csv(str(p), results)
    lines = p.read_text(encoding="utf-8-sig").strip().splitlines()
    assert lines[1].split(",")[7] == "2.0"


# ---------------------------------------------------------------------------
# geocode city 限定
# ---------------------------------------------------------------------------
def test_geocode_city_param_passed(monkeypatch):
    from amap_city_circle import geocode as gc

    captured = {}

    def fake_get_json(build, key_pool, api_name, sleep=0.0):
        captured["url"] = build("KEY")
        return {"status": "1", "infocode": "10000", "geocodes": [
            {"formatted_address": "北京市通州区", "province": "北京市",
             "location": "116.6,39.9"}
        ]}, "{}"

    monkeypatch.setattr(gc, "http_get_json_with_keys", fake_get_json)
    gc.geocode("通州", KeyPool(["KEY"]), city="北京市")
    assert "city=" in captured["url"]


def test_geocode_no_city_param_omitted(monkeypatch):
    from amap_city_circle import geocode as gc

    captured = {}

    def fake_get_json(build, key_pool, api_name, sleep=0.0):
        captured["url"] = build("KEY")
        return {"status": "1", "infocode": "10000", "geocodes": [
            {"formatted_address": "通州区", "province": "北京市",
             "location": "116.6,39.9"}
        ]}, "{}"

    monkeypatch.setattr(gc, "http_get_json_with_keys", fake_get_json)
    gc.geocode("通州", KeyPool(["KEY"]))
    assert "city=" not in captured["url"]


# ---------------------------------------------------------------------------
# 歧义校验
# ---------------------------------------------------------------------------
def test_resolve_point_cross_province_warns(monkeypatch, capsys):
    from amap_city_circle import geocode as gc

    def fake_geocode(name, key_pool, sleep=0.0, cache=None, city=None):
        return {"geocodes": [
            {"province": "北京市", "formatted_address": "北京市通州区",
             "location": "116.6,39.9"},
            {"province": "江苏省", "formatted_address": "江苏省南通市通州区",
             "location": "121.0,32.0"},
        ]}

    monkeypatch.setattr(gc, "geocode", fake_geocode)
    pt, _ = gc.resolve_point("通州", None)
    assert pt.startswith("116.6")
    assert "跨省歧义" in capsys.readouterr().err


def test_resolve_point_same_province_no_warn(monkeypatch, capsys):
    from amap_city_circle import geocode as gc

    def fake_geocode(name, key_pool, sleep=0.0, cache=None, city=None):
        return {"geocodes": [
            {"province": "北京市", "formatted_address": "北京市东城区",
             "location": "116.4,39.9"},
            {"province": "北京市", "formatted_address": "北京市西城区",
             "location": "116.3,39.9"},
        ]}

    monkeypatch.setattr(gc, "geocode", fake_geocode)
    gc.resolve_point("北京", None)
    assert "跨省歧义" not in capsys.readouterr().err


# ---------------------------------------------------------------------------
# 线程安全
# ---------------------------------------------------------------------------
def test_keypool_thread_safe():
    pool = KeyPool(["k1", "k2", "k3"])
    collected = []
    lock = threading.Lock()

    def worker():
        for _ in range(200):
            k = pool.rotate()
            with lock:
                collected.append(k)

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert set(collected) <= {"k1", "k2", "k3"}
    assert len(collected) == 8 * 200


def test_cache_thread_safe(tmp_path):
    c = Cache(str(tmp_path / "c.db"))
    errors = []

    def worker(i):
        try:
            for j in range(50):
                key = f"k{i}_{j}"
                c.set(key, {"v": j}, "raw")
                assert c.get(key) == ({"v": j}, "raw")
        except Exception as e:  # noqa: BLE001
            errors.append(e)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    c.close()

    assert not errors, errors
