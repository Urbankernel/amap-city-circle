"""常量定义：接口地址、驾车策略表、底图瓦片模板、坐标系 WKT、配色等。"""

import re

# 高德 Web 服务接口地址
GEOCODE_URL = "https://restapi.amap.com/v3/geocode/geo"
DRIVING_URL = "https://restapi.amap.com/v3/direction/driving"

# 驾车策略（strategy）取值对照 —— 严格对齐高德官方文档
# 说明：
#   · 策略 10~20 会返回【多条】路径规划结果（即高德地图 APP 的策略，官方强烈建议从中选择）；
#   · 策略 0~9   仅返回【一条】路径规划结果。
STRATEGY_TABLE = {
    # —— 返回多条路径规划结果（10~20，高德地图 APP 策略，官方强烈建议）——
    10: "躲避拥堵，路程较短，尽量缩短时间（高德地图默认策略，即不勾选任何选项）",
    11: "返回 3 个结果：时间最短 / 距离最短 / 躲避拥堵（官方建议用 10 代替）",
    12: "考虑路况，尽量躲避拥堵（高德地图「躲避拥堵」策略）",
    13: "不走高速（高德地图「不走高速」策略）",
    14: "尽可能规划收费较低甚至免费（高德地图「避免收费」策略）",
    15: "躲避拥堵 + 不走高速（高德地图「躲避拥堵&不走高速」策略）",
    16: "避免收费 + 不走高速（高德地图「避免收费&不走高速」策略）",
    17: "躲避拥堵 + 避免收费（高德地图「躲避拥堵&避免收费」策略）",
    18: "躲避拥堵 + 避免收费 + 不走高速（高德地图「避免拥堵&避免收费&不走高速」策略）",
    19: "优先选择高速（高德地图「高速优先」策略）",
    20: "高速优先 + 躲避拥堵（高德地图「躲避拥堵&高速优先」策略）",
    # —— 仅返回一条路径规划结果（0~9）——
    0: "速度优先，此路线不一定距离最短",
    1: "费用优先，不走收费路段，且耗时最少",
    2: "常规最快，综合距离/耗时规划",
    3: "速度优先，不走快速路（如京通快速路；因策略迭代，官方建议用 13）",
    4: "躲避拥堵，但可能绕路、耗时较长",
    5: "多策略（同时用速度/费用/距离三策略算路，按路况不固定返回 1~3 条路径）",
    6: "速度优先，不走高速，但不排除其余收费路段",
    7: "费用优先，不走高速且避免所有收费路段",
    8: "躲避拥堵和收费，可能走高速，可能绕路、耗时较长",
    9: "躲避拥堵和收费，不走高速",
}

# 分组顺序（用于 --help 清晰展示「多条 / 单条」两档）
_STRATEGY_MULTI = [10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20]
_STRATEGY_SINGLE = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9]


def strategy_help() -> str:
    """生成驾车策略的说明文本，按「多条 / 单条」分组。"""
    lines = [
        "驾车策略 strategy 取值（对齐高德官方文档）：",
        "  —— 策略 10~20：返回【多条】路径规划结果（高德地图 APP 策略，强烈建议从中选择）——",
    ]
    lines += [f"  {k}: {STRATEGY_TABLE[k]}" for k in _STRATEGY_MULTI]
    lines.append("  —— 策略 0~9：仅返回【一条】路径规划结果 ——")
    lines += [f"  {k}: {STRATEGY_TABLE[k]}" for k in _STRATEGY_SINGLE]
    return "\n".join(lines)


# 坐标形如 "116.434307,39.90909"（经度,纬度）
_COORD_RE = re.compile(
    r"^\s*(-?\d{1,3}(?:\.\d+)?)\s*,\s*(-?\d{1,3}(?:\.\d+)?)\s*$"
)

HTTP_TIMEOUT = 30  # 秒

# Haversine 直线距离：地球平均半径（米）。
# 采用 IUGG 平均地球半径 R1 = 6371008.7714 m（(2a+b)/3，a=6378137，b=6356752.3142）。
EARTH_RADIUS_M = 6371008.7714

# 天地图 / CartoDB 底图瓦片模板（{s}{z}{x}{y}{r} 由 Leaflet 填充，{tk} 由脚本注入）
# 天地图：vec=矢量底图 / cva=矢量注记 / img=影像底图 / cia=影像注记（Web 墨卡托，需 tk）
TIANDITU_TILE = (
    "https://{s}.tianditu.gov.cn/{layer}_w/wmts?SERVICE=WMTS&REQUEST=GetTile"
    "&VERSION=1.0.0&LAYER={layer}&STYLE=default&TILEMATRIXSET=w&FORMAT=tiles"
    "&TILEMATRIX={z}&TILEROW={y}&TILECOL={x}&tk={tk}"
)
TIANDITU_SUBDOMAINS = ["t0", "t1", "t2", "t3", "t4", "t5", "t6", "t7"]
# CartoDB Positron（浅色）备用底图：需在 URL 附加 ?key= 认证，无 key 时瓦片带
# "API key required" 水印。官方现行瓦片地址（rastertiles 路径，无子域名）：
CARTO_TILE = "https://basemaps.cartocdn.com/rastertiles/light_all/{z}/{x}/{y}{r}.png"

# WGS-84 的 Shapefile .prj 内容（ESRI WKT）
_WGS84_PRJ = (
    'GEOGCS["WGS 84",DATUM["WGS_1984",SPHEROID["WGS 84",6378137,298.257223563]],'
    'PRIMEM["Greenwich",0],UNIT["degree",0.0174532925199433]]'
)

# 多路径方案配色（超出后循环复用）
_PATH_COLORS = [
    "#e6194b", "#3cb44b", "#4363d8", "#f58231", "#911eb4",
    "#42d4f4", "#f032e6", "#bfef45", "#fabed4", "#469990",
]
