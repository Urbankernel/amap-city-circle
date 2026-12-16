"""csv_input 模块单元测试：城市对生成与编码探测。"""

from amap_city_circle.csv_input import read_city_pairs


def test_pairwise_mode(tmp_path):
    p = tmp_path / "pairs.csv"
    p.write_text(
        "起点城市,终点城市,两两匹配城市\n"
        ",,A\n,,B\n,,C\n",
        encoding="utf-8",
    )
    info = read_city_pairs(str(p))
    assert info["mode"] == "pairwise"
    # 3 城无向两两匹配 = C(3,2) = 3 对
    assert info["pairs"] == [("A", "B"), ("A", "C"), ("B", "C")]
    assert info["origins"] == ["A", "B", "C"]
    assert info["destinations"] == ["A", "B", "C"]


def test_cross_mode_cartesian_product(tmp_path):
    p = tmp_path / "cross.csv"
    p.write_text(
        "起点城市,终点城市,两两匹配城市\n"
        "上海,苏州,\n"
        "上海,杭州,\n"
        "南京,苏州,\n",
        encoding="utf-8",
    )
    info = read_city_pairs(str(p))
    assert info["mode"] == "cross"
    # 起点 {上海,南京} × 终点 {苏州,杭州} = 4 对（南京→杭州 由笛卡尔积自动生成）
    assert info["pairs"] == [
        ("上海", "苏州"),
        ("上海", "杭州"),
        ("南京", "苏州"),
        ("南京", "杭州"),
    ]


def test_gb18030_encoding_detection(tmp_path):
    p = tmp_path / "gbk.csv"
    content = "起点城市,终点城市,两两匹配城市\n,,济南\n,,青岛\n"
    p.write_bytes(content.encode("gb18030"))
    info = read_city_pairs(str(p))  # 默认 auto 探测
    assert info["pairs"] == [("济南", "青岛")]
    assert info["encoding"] == "gb18030"


def test_explicit_encoding(tmp_path):
    p = tmp_path / "gbk.csv"
    content = "起点城市,终点城市,两两匹配城市\n,,济南\n,,青岛\n"
    p.write_bytes(content.encode("gbk"))
    info = read_city_pairs(str(p), encoding="gbk")
    assert info["pairs"] == [("济南", "青岛")]


def test_dedup_preserves_order(tmp_path):
    p = tmp_path / "dup.csv"
    p.write_text(
        "起点城市,终点城市,两两匹配城市\n"
        ",,B\n,,A\n,,B\n",  # 重复 B 应去重
        encoding="utf-8",
    )
    info = read_city_pairs(str(p))
    assert info["pairs"] == [("B", "A")]
