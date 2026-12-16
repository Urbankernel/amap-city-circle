"""geo 模块单元测试：Haversine 直线距离。"""

import math

import pytest

from amap_city_circle.constants import EARTH_RADIUS_M
from amap_city_circle.geo import haversine_distance, straight_line_distance_m


def test_haversine_zero_distance():
    assert haversine_distance(39.9042, 116.4074, 39.9042, 116.4074) == 0.0


def test_haversine_symmetry():
    a = (39.9042, 116.4074)
    b = (31.2304, 121.4737)
    assert haversine_distance(*a, *b) == pytest.approx(haversine_distance(*b, *a))


def test_haversine_equator_one_degree():
    # 赤道上经度差 1 度 = 地球半径 × 1 弧度（数学恒等式，精确到浮点）
    expected = EARTH_RADIUS_M * math.radians(1.0)
    assert haversine_distance(0.0, 0.0, 0.0, 1.0) == pytest.approx(expected, rel=1e-12)


def test_haversine_known_city_distance():
    # 北京↔上海 直线距离约 1067 km（量级校验，范围宽松）
    d = haversine_distance(39.9042, 116.4074, 31.2304, 121.4737)
    assert 1_000_000 < d < 1_150_000  # 米


def test_haversine_same_latitude_distance():
    # 同纬度（39°N）经度差 1 度的大圆距离 = 2·R·asin(cosφ·sin(Δλ/2))
    phi = math.radians(39.0)
    dlam = math.radians(1.0)
    expected = 2 * EARTH_RADIUS_M * math.asin(math.cos(phi) * math.sin(dlam / 2))
    assert haversine_distance(39.0, 116.0, 39.0, 117.0) == pytest.approx(expected, rel=1e-12)


def test_straight_line_distance_structure():
    dist_m, origin_wgs, dest_wgs = straight_line_distance_m(
        "116.4074,39.9042", "121.4737,31.2304"
    )
    assert dist_m > 0
    assert len(origin_wgs) == 2 and len(dest_wgs) == 2
    # 返回 WGS-84（与输入 GCJ-02 有偏移，北京境内必有偏移）
    assert origin_wgs != (116.4074, 39.9042)
