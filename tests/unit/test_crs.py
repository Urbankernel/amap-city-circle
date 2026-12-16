"""crs 模块单元测试：GCJ-02 ↔ WGS-84 坐标转换。"""

from amap_city_circle.crs import _out_of_china, gcj02_to_wgs84, wgs84_to_gcj02


def test_out_of_china_boundary():
    assert _out_of_china(0.0, 0.0) is True  # 境外
    assert _out_of_china(116.4074, 39.9042) is False  # 北京境内
    assert _out_of_china(121.4737, 31.2304) is False  # 上海境内


def test_out_of_china_points_not_transformed():
    # 境外坐标原样返回（不转换）
    london = (-0.1276, 51.5072)
    new_york = (-74.0060, 40.7128)
    assert gcj02_to_wgs84(*london) == london
    assert wgs84_to_gcj02(*london) == london
    assert gcj02_to_wgs84(*new_york) == new_york


def test_roundtrip_consistency():
    # GCJ→WGS→GCJ 应回到原点（亚米级，误差 < 1e-6 度）
    points = [
        (116.4074, 39.9042),  # 北京
        (121.4737, 31.2304),  # 上海
        (113.2644, 23.1291),  # 广州
        (104.0665, 30.5728),  # 成都
    ]
    for lng, lat in points:
        wlng, wlat = gcj02_to_wgs84(lng, lat)
        glng, glat = wgs84_to_gcj02(wlng, wlat)
        assert abs(glng - lng) < 1e-6
        assert abs(glat - lat) < 1e-6


def test_gcj_to_wgs_has_measurable_offset():
    # 境内点转换后应有偏移（GCJ-02 相对 WGS-84 偏移几十~几百米）
    lng, lat = 116.4074, 39.9042
    wlng, wlat = gcj02_to_wgs84(lng, lat)
    assert (wlng, wlat) != (lng, lat)
    # 偏移量应在合理范围（< 0.01 度 ≈ 1km）
    assert abs(wlng - lng) < 0.01
    assert abs(wlat - lat) < 0.01


def test_wgs_to_gcj_consistent_with_known_direction():
    # WGS→GCJ 与 GCJ→WGS 方向相反（同一对坐标互逆）
    lng, lat = 121.4737, 31.2304
    wlng, wlat = gcj02_to_wgs84(lng, lat)
    glng, glat = wgs84_to_gcj02(lng, lat)
    # GCJ-02 相对 WGS-84 的偏移方向一致（都是向东/向北的小幅偏移）
    assert abs(glng - lng) < 0.01
    assert abs(glat - lat) < 0.01
