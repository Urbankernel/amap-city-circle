"""直线距离计算（Haversine 球面大圆）。"""

import math
from typing import Tuple

from . import crs
from .constants import EARTH_RADIUS_M


def haversine_distance(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """
    计算两点间的球面大圆距离（Haversine 公式），返回单位为米。

    输入经纬度单位为「度」，内部转弧度；地球半径直接使用常量 EARTH_RADIUS_M。
    公式：a = sin²(Δφ/2) + cosφ1·cosφ2·sin²(Δλ/2)
          c = 2·atan2(√a, √(1−a))
          d = R·c
    """
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2.0) ** 2
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return EARTH_RADIUS_M * c


def straight_line_distance_m(
    origin_pt: str, destination_pt: str
) -> Tuple[float, Tuple[float, float], Tuple[float, float]]:
    """
    计算两城市（点）间的球面大圆直线距离（米）。

    origin_pt / destination_pt 为 GCJ-02 的 "lng,lat" 字符串；
    先转 WGS-84 再计算，返回 (距离米, 起点WGS-84(lng,lat), 终点WGS-84(lng,lat))。
    """
    lng1, lat1 = (float(x) for x in origin_pt.split(","))
    lng2, lat2 = (float(x) for x in destination_pt.split(","))
    wlng1, wlat1 = crs.gcj02_to_wgs84(lng1, lat1)
    wlng2, wlat2 = crs.gcj02_to_wgs84(lng2, lat2)
    d_m = haversine_distance(wlat1, wlng1, wlat2, wlng2)
    return d_m, (wlng1, wlat1), (wlng2, wlat2)
