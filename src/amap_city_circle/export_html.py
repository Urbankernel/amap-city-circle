"""交互式 HTML 导出：单对路径地图、批量网络图、底图与注记 JS、颜色渐变。"""

import base64
import functools
import json
import os
import re
from typing import Dict, Tuple

from .constants import (
    CARTO_TILE,
    TIANDITU_SUBDOMAINS,
    TIANDITU_TILE,
    _PATH_COLORS,
)
from .utils import save_text

# 包内 Leaflet 资源目录（离线自包含单文件用）
_STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")


@functools.lru_cache(maxsize=1)
def _load_leaflet_assets() -> Tuple[str, str]:
    """读取包内 Leaflet 资源，返回 (css, js)。

    css 里的 images/*.png 已替换为 base64 data URI，实现离线自包含单文件；
    js 原样返回。资源文件位于 static/ 目录（leaflet.js / leaflet.css / images/）。
    """
    js_path = os.path.join(_STATIC_DIR, "leaflet.js")
    css_path = os.path.join(_STATIC_DIR, "leaflet.css")
    with open(js_path, "r", encoding="utf-8") as f:
        js = f.read()
    with open(css_path, "r", encoding="utf-8") as f:
        css = f.read()

    def _img_to_data_uri(match) -> str:
        rel = match.group(1)
        img_path = os.path.join(_STATIC_DIR, rel.replace("/", os.sep))
        if os.path.isfile(img_path):
            with open(img_path, "rb") as f:
                b64 = base64.b64encode(f.read()).decode("ascii")
            return f"url(data:image/png;base64,{b64})"
        return match.group(0)

    css = re.sub(r"url\(([^)]*\.png)\)", _img_to_data_uri, css)
    return css, js


# 单对模式交互 HTML 模板（占位符 __XXX__ 由 export_route_html 填充）
_HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>__TITLE__</title>
<style>__LEAFLET_CSS__</style>
<script>__LEAFLET_JS__</script>
<style>
  html, body { margin: 0; padding: 0; height: 100%; }
  #map { position: absolute; inset: 0; }
  .legend { background: rgba(255,255,255,.92); padding: 8px 10px; border-radius: 6px;
            box-shadow: 0 1px 4px rgba(0,0,0,.3); font: 13px/1.6 "Microsoft YaHei", sans-serif; }
  .legend b { display: block; margin-bottom: 4px; }
  .legend i { display: inline-block; width: 18px; height: 4px; margin-right: 6px; vertical-align: middle; }
</style>
</head>
<body>
<div id="map"></div>
<script>
var routeData = __GEOJSON__;

var map = L.map('map', { zoomControl: true }).setView([34.5, 108.9], 5);

var baseLayers = {};
__BASE_JS__

var overlayLayers = {};
__OVERLAY_JS__

var defaultBase = __DEFAULT_BASE__;
if (baseLayers[defaultBase]) { baseLayers[defaultBase].addTo(map); }

var defaultOverlays = __DEFAULT_OVERLAYS__;
defaultOverlays.forEach(function(name) {
  if (overlayLayers[name]) { overlayLayers[name].addTo(map); }
});

var pathColors = __PATH_COLORS__;
function colorFor(i) { return pathColors[(i - 1) % pathColors.length]; }

function popupHtml(p) {
  if (p.role === 'origin' || p.role === 'destination') {
    return '<b>' + (p.role === 'origin' ? '起点' : '终点') + '：' + (p.name || '') + '</b>';
  }
  var h = '<b>方案 ' + p.path_index + '</b><br/>';
  h += '驾车距离：' + ((p.distance_m || 0) / 1000).toFixed(2) + ' 公里<br/>';
  h += '驾车时长：' + ((p.duration_s || 0) / 3600).toFixed(2) + ' 小时<br/>';
  h += '过路费：' + (p.tolls || 0) + ' 元<br/>';
  h += '红绿灯：' + (p.traffic_lights || 0) + ' 个<br/>';
  h += '驾车策略：' + (p.strategy || '');
  return h;
}

var routeLayer = L.geoJSON(routeData, {
  filter: function(feature) { return feature.geometry.type === 'LineString'; },
  style: function(feature) {
    return { color: colorFor(feature.properties.path_index), weight: 4, opacity: 0.85 };
  },
  onEachFeature: function(feature, layer) {
    layer.bindPopup(popupHtml(feature.properties || {}));
  }
}).addTo(map);

var cityLayer = L.geoJSON(routeData, {
  filter: function(feature) { return feature.geometry.type === 'Point'; },
  pointToLayer: function(feature, latlng) {
    var isO = feature.properties.role === 'origin';
    var color = isO ? '#2ca02c' : '#d62728';
    return L.circleMarker(latlng, { radius: 8, color: color, weight: 2,
                                    fillColor: color, fillOpacity: 0.9 });
  },
  onEachFeature: function(feature, layer) {
    layer.bindPopup(popupHtml(feature.properties || {}));
  }
}).addTo(map);

map.fitBounds(routeLayer.getBounds(), { padding: [30, 30] });

var overlays = Object.assign({}, overlayLayers, { '驾车路径': routeLayer, '城市点': cityLayer });
L.control.layers(baseLayers, overlays, { position: 'topright' }).addTo(map);
L.control.scale({ metric: true, imperial: false }).addTo(map);

var legend = L.control({ position: 'bottomleft' });
legend.onAdd = function() {
  var div = L.DomUtil.create('div', 'legend');
  var html = '<b>__LEGEND_TITLE__</b>';
  routeData.features.forEach(function(f) {
    if (f.geometry.type === 'LineString') {
      html += '<div><i style="background:' + colorFor(f.properties.path_index) +
              '"></i>方案 ' + f.properties.path_index +
              '（' + ((f.properties.distance_m || 0) / 1000).toFixed(1) + ' km）</div>';
    }
  });
  div.innerHTML = html;
  return div;
};
legend.addTo(map);
</script>
</body>
</html>
"""


def _build_basemap_js(
    basemap: str, tianditu_tk: str, carto_key: str
) -> Tuple[list, list, str, list]:
    """
    构建天地图 / CartoDB 底图与注记的 JS 代码片段。
    返回 (base_js, overlay_js, default_base, default_overlays)。
    底图（矢量 vec / 影像 img）不含注记；注记（cva / cia）作为独立叠加图层单独呈现。
    """
    use_td = basemap == "tianditu" and bool(tianditu_tk)
    sub = json.dumps(TIANDITU_SUBDOMAINS)

    base_js = []
    overlay_js = []
    default_overlays = []
    if use_td:
        base_js.append(
            "var tdVec = L.tileLayer('%s', {subdomains:%s, maxZoom:18, attribution:'&copy; 天地图'});"
            % (TIANDITU_TILE.replace("{layer}", "vec").replace("{tk}", tianditu_tk), sub)
        )
        base_js.append("baseLayers['天地图矢量'] = tdVec;")
        base_js.append(
            "var tdImg = L.tileLayer('%s', {subdomains:%s, maxZoom:18, attribution:'&copy; 天地图'});"
            % (TIANDITU_TILE.replace("{layer}", "img").replace("{tk}", tianditu_tk), sub)
        )
        base_js.append("baseLayers['天地图影像'] = tdImg;")
        overlay_js.append(
            "var tdCva = L.tileLayer('%s', {subdomains:%s, maxZoom:18, attribution:'&copy; 天地图'});"
            % (TIANDITU_TILE.replace("{layer}", "cva").replace("{tk}", tianditu_tk), sub)
        )
        overlay_js.append("overlayLayers['天地图矢量注记'] = tdCva;")
        overlay_js.append(
            "var tdCia = L.tileLayer('%s', {subdomains:%s, maxZoom:18, attribution:'&copy; 天地图'});"
            % (TIANDITU_TILE.replace("{layer}", "cia").replace("{tk}", tianditu_tk), sub)
        )
        overlay_js.append("overlayLayers['天地图影像注记'] = tdCia;")
        default_base = "天地图矢量"
        default_overlays = ["天地图矢量注记"]
    else:
        default_base = "CartoDB 浅色"

    carto_url = CARTO_TILE + ("?key=" + carto_key if carto_key else "")
    base_js.append(
        "var carto = L.tileLayer('%s', {maxZoom:20, attribution:'&copy; CartoDB'});"
        % carto_url
    )
    base_js.append("baseLayers['CartoDB 浅色'] = carto;")
    return base_js, overlay_js, default_base, default_overlays


def export_route_html(
    geojson: Dict,
    out_path: str,
    origin_name: str,
    destination_name: str,
    basemap: str = "tianditu",
    tianditu_tk: str = "",
    carto_key: str = "",
) -> Tuple[str, str]:
    """
    生成自包含的 Leaflet 交互 HTML。
    底图：天地图（矢量 vec / 影像 img，需 tk）为主，CartoDB 浅色为备用；
    注记：天地图注记（矢量注记 cva / 影像注记 cia）作为**独立叠加图层**单独呈现，
    可独立勾选开关——底图与注记分离，而非把注记合并进底图。
    返回 (文件路径, 实际使用的底图名)。
    """
    base_js, overlay_js, default_base, default_overlays = _build_basemap_js(
        basemap, tianditu_tk, carto_key
    )
    leaflet_css, leaflet_js = _load_leaflet_assets()
    geojson_str = json.dumps(geojson, ensure_ascii=False).replace("</", "<\\/")
    title = f"{origin_name} → {destination_name} 真实驾车路径"

    html = (
        _HTML_TEMPLATE
        .replace("__TITLE__", title)
        .replace("__LEAFLET_CSS__", leaflet_css)
        .replace("__LEAFLET_JS__", leaflet_js)
        .replace("__GEOJSON__", geojson_str)
        .replace("__BASE_JS__", "\n  ".join(base_js))
        .replace("__OVERLAY_JS__", "\n  ".join(overlay_js))
        .replace("__DEFAULT_BASE__", json.dumps(default_base, ensure_ascii=False))
        .replace("__DEFAULT_OVERLAYS__", json.dumps(default_overlays, ensure_ascii=False))
        .replace("__PATH_COLORS__", json.dumps(_PATH_COLORS))
        .replace("__LEGEND_TITLE__", f"{origin_name} → {destination_name}")
    )
    save_text(out_path, html)
    return out_path, default_base


# ---------------------------------------------------------------------------
# 批量模式：颜色渐变 / 图例 / 网络图模板
# ---------------------------------------------------------------------------
def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _time_to_color(duration_s: float, dmin: float, dmax: float) -> str:
    """按驾车时长映射为 绿→黄→红 渐变色（对齐「彩虹等时」效果）。"""
    if dmax <= dmin:
        t = 0.0
    else:
        t = (duration_s - dmin) / (dmax - dmin)
    t = max(0.0, min(1.0, t))
    stops = ((0.0, (0, 166, 81)), (0.5, (255, 209, 0)), (1.0, (214, 39, 40)))
    for i in range(len(stops) - 1):
        t0, c0 = stops[i]
        t1, c1 = stops[i + 1]
        if t <= t1:
            u = (t - t0) / (t1 - t0) if t1 > t0 else 0.0
            r = int(round(_lerp(c0[0], c1[0], u)))
            g = int(round(_lerp(c0[1], c1[1], u)))
            b = int(round(_lerp(c0[2], c1[2], u)))
            return f"#{r:02x}{g:02x}{b:02x}"
    return "#d62728"


def _fmt_duration(s: float) -> str:
    """把秒数格式化为可读时长（如 '2小时45分钟' / '38分钟'）。"""
    s = int(s or 0)
    h, rem = divmod(s, 3600)
    m = rem // 60
    if h:
        return f"{h}小时{m}分钟"
    return f"{m}分钟"


def _build_network_legend_html(results: list, mode: str, dmin: float, dmax: float, topk: int) -> str:
    """构建网络图例 HTML：标题 + 时长渐变条 + 起终点数量统计。"""
    origin_set = {r["origin"] for r in results}
    n_origin = len(origin_set)
    n_dest = len({r["destination"] for r in results} - origin_set)
    title = f"城市驾车路径网络 · {len(results)} 条路线"
    if topk > 0:
        title += f"（top-{topk}）"
    parts = [f"<b>{title}</b>"]
    parts.append(
        '<div class="grad" style="background:linear-gradient(to right,#00a651,#ffd100,#d62728);"></div>'
    )
    parts.append(
        f'<div class="glabel"><span>{_fmt_duration(dmin)}</span><span>{_fmt_duration(dmax)}</span></div>'
    )
    parts.append(
        f'<div class="row"><i style="background:#ff7f0e"></i><span>起点：{n_origin} 个</span></div>'
    )
    if mode == "cross" and n_dest:
        parts.append(
            f'<div class="row"><i style="background:#2ca02c"></i><span>终点：{n_dest} 个</span></div>'
        )
    return "".join(parts)


def _radiance_color(v: float, rmin: float, rmax: float) -> str:
    """辐射力指数 → 颜色（弱=浅黄 → 强=红，YlOrRd 渐变）。"""
    if rmax <= rmin:
        t = 0.5
    else:
        t = (v - rmin) / (rmax - rmin)
    t = max(0.0, min(1.0, t))
    stops = ((0.0, (255, 255, 178)), (0.5, (254, 204, 92)), (1.0, (214, 39, 40)))
    for i in range(len(stops) - 1):
        t0, c0 = stops[i]
        t1, c1 = stops[i + 1]
        if t <= t1:
            u = (t - t0) / (t1 - t0) if t1 > t0 else 0.0
            r = int(round(_lerp(c0[0], c1[0], u)))
            g = int(round(_lerp(c0[1], c1[1], u)))
            b = int(round(_lerp(c0[2], c1[2], u)))
            return f"#{r:02x}{g:02x}{b:02x}"
    return "#d62728"


def _build_radiance_legend_html(rmin: float, rmax: float) -> str:
    """辐射力指数与最近邻连接图例 HTML。"""
    parts = [
        '<hr style="margin:8px 0;border:none;border-top:1px solid #ddd">',
        "<b>辐射力指数（点大小 + 颜色）</b>",
        '<div class="grad" style="background:linear-gradient(to right,#ffffb2,#fecc5c,#d62728);"></div>',
        f'<div class="glabel"><span>弱 {rmin:.1f}</span><span>强 {rmax:.1f}</span></div>',
        '<div class="row"><i style="background:#e7298a"></i><span>最近邻连接（互为最近）</span></div>',
        '<div class="row"><i style="background:#00e0ff"></i><span>最近邻连接（单向最近）</span></div>',
    ]
    return "".join(parts)


def _build_metric_layers(city_coords, rows):
    """由城市坐标 + 指标行构建「最近邻连接」「辐射力指数」两个图层的数据。

    city_coords: {城市名: (lng, lat)}（WGS84）；
    rows: metrics.compute_city_metrics 返回的 rows 列表。
    返回 (nearest_geojson, radiance_geojson, radiance_legend_html)；无可用数据时返回 None。
    """
    if not city_coords or not rows:
        return None
    row_by_name = {r.get("city"): r for r in rows}
    cities = [c for c in row_by_name if c in city_coords]
    if not cities:
        return None

    rad_values = [row_by_name[c].get("radiance_index") or 0.0 for c in cities]
    rmin, rmax = min(rad_values), max(rad_values)

    rad_points = []
    for c in cities:
        r = row_by_name[c]
        lng, lat = city_coords[c]
        rad = r.get("radiance_index") or 0.0
        radius = 6.0 + 14.0 * (rad - rmin) / (rmax - rmin) if rmax > rmin else 12.0
        rad_points.append({
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [lng, lat]},
            "properties": {
                "name": c,
                "radiance_index": rad,
                "rad_color": _radiance_color(rad, rmin, rmax),
                "rad_radius": round(radius, 2),
                "within_1h_count": r.get("within_1h_count"),
                "within_2h_count": r.get("within_2h_count"),
                "within_3h_count": r.get("within_3h_count"),
                "within_5h_count": r.get("within_5h_count"),
                "within_8h_count": r.get("within_8h_count"),
                "closeness": r.get("closeness"),
                "betweenness": r.get("betweenness"),
                "circle_cohesion": r.get("circle_cohesion"),
                "nearest_neighbor": r.get("nearest_neighbor"),
                "nearest_neighbor_hours": r.get("nearest_neighbor_hours"),
            },
        })

    nn_lines = []
    seen_pairs = set()
    for c in cities:
        r = row_by_name[c]
        nbr = r.get("nearest_neighbor")
        if not nbr or nbr not in city_coords:
            continue
        key = tuple(sorted((c, nbr)))
        if key in seen_pairs:
            continue
        seen_pairs.add(key)
        mutual = row_by_name.get(nbr, {}).get("nearest_neighbor") == c
        lng0, lat0 = city_coords[c]
        lng1, lat1 = city_coords[nbr]
        nn_lines.append({
            "type": "Feature",
            "geometry": {"type": "LineString", "coordinates": [[lng0, lat0], [lng1, lat1]]},
            "properties": {
                "origin": c,
                "destination": nbr,
                "hours": r.get("nearest_neighbor_hours"),
                "mutual": bool(mutual),
            },
        })

    return (
        {"type": "FeatureCollection", "features": nn_lines},
        {"type": "FeatureCollection", "features": rad_points},
        _build_radiance_legend_html(rmin, rmax),
    )


def _build_label_geojson(city_coords) -> Dict:
    """由城市坐标构建「城市名」标签图层数据（每城市一个 Point，属性 name）。"""
    features = []
    for name, (lng, lat) in (city_coords or {}).items():
        features.append({
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [lng, lat]},
            "properties": {"name": name},
        })
    return {"type": "FeatureCollection", "features": features}


_BATCH_HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>__TITLE__</title>
<style>__LEAFLET_CSS__</style>
<script>__LEAFLET_JS__</script>
<style>
  html, body { margin: 0; padding: 0; height: 100%; }
  #map { position: absolute; inset: 0; }
  .legend { background: rgba(255,255,255,.94); padding: 10px 12px; border-radius: 6px;
            box-shadow: 0 1px 4px rgba(0,0,0,.3); font: 13px/1.7 "Microsoft YaHei", sans-serif;
            max-height: 70vh; overflow-y: auto; min-width: 230px; }
  .legend b { display: block; margin-bottom: 4px; }
  .legend .grad { height: 10px; border-radius: 5px; margin: 4px 0 2px; }
  .legend .glabel { display: flex; justify-content: space-between; font-size: 11px; color: #555; }
  .legend .row { display: flex; align-items: center; gap: 6px; }
  .legend i { display: inline-block; width: 14px; height: 14px; border-radius: 3px; flex: 0 0 auto; }
  .city-name-label { background: rgba(0,0,0,.62); color: #fff; border: 1px solid rgba(255,255,255,.28);
                     padding: 1px 6px; border-radius: 4px; font: 11px/1.4 "Microsoft YaHei", sans-serif;
                     box-shadow: none; white-space: nowrap; }
  .city-name-label::before { display: none; }
</style>
</head>
<body>
<div id="map"></div>
<script>
var routeData = __GEOJSON__;

var map = L.map('map', { zoomControl: true }).setView([34.5, 108.9], 5);

var baseLayers = {};
__BASE_JS__

var overlayLayers = {};
__OVERLAY_JS__

var defaultBase = __DEFAULT_BASE__;
if (baseLayers[defaultBase]) { baseLayers[defaultBase].addTo(map); }

var defaultOverlays = __DEFAULT_OVERLAYS__;
defaultOverlays.forEach(function(name) {
  if (overlayLayers[name]) { overlayLayers[name].addTo(map); }
});

function fmtDur(s) {
  s = s || 0;
  var h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60);
  return (h > 0 ? h + '小时' : '') + (m > 0 ? m + '分钟' : (h > 0 ? '' : (s % 60) + '秒'));
}

function popupHtml(p) {
  if (p.role === 'origin') return '<b>起点：' + (p.name || '') + '</b>';
  if (p.role === 'destination') return '<b>终点：' + (p.name || '') + '</b>';
  var h = '<b>' + (p.origin || '') + ' → ' + (p.destination || '') + '</b>';
  h += '<br/>驾车距离：' + ((p.distance_m || 0) / 1000).toFixed(2) + ' 公里<br/>';
  h += '驾车时长：' + fmtDur(p.duration_s) + '（' + ((p.duration_s || 0) / 3600).toFixed(2) + ' 小时）<br/>';
  h += '过路费：' + (p.tolls || 0) + ' 元<br/>';
  h += '收费路段：' + ((p.toll_distance_m || 0) / 1000).toFixed(2) + ' 公里<br/>';
  h += '绕行系数：' + (p.detour_ratio != null ? p.detour_ratio : '—') + '<br/>';
  h += '驾车策略：' + (p.strategy || '');
  return h;
}

var nearestData = __NEAREST_GEOJSON__;
var radianceData = __RADIANCE_GEOJSON__;
var labelsData = __LABELS_GEOJSON__;

function metricPopupHtml(p) {
  var h = '<b>' + (p.name || '') + '</b>';
  h += '<br/>辐射力指数：' + (p.radiance_index != null ? p.radiance_index : '—');
  h += '<br/>等时圈：1h=' + (p.within_1h_count || 0) + ' · 2h=' + (p.within_2h_count || 0)
     + ' · 3h=' + (p.within_3h_count || 0) + ' · 5h=' + (p.within_5h_count || 0)
     + ' · 8h=' + (p.within_8h_count || 0);
  h += '<br/>接近中心性：' + (p.closeness != null ? p.closeness : '—');
  h += '<br/>可达圈紧密度：' + (p.circle_cohesion != null ? p.circle_cohesion : '—');
  if (p.nearest_neighbor) {
    h += '<br/>最近邻：' + p.nearest_neighbor + '（' + (p.nearest_neighbor_hours != null ? p.nearest_neighbor_hours : '—') + ' 小时）';
  }
  return h;
}

var routeLayer = L.geoJSON(routeData, {
  filter: function(feature) { return feature.geometry.type === 'LineString'; },
  style: function(feature) {
    return { color: feature.properties.color || '#4363d8', weight: 4, opacity: 0.9 };
  },
  onEachFeature: function(feature, layer) {
    layer.bindPopup(popupHtml(feature.properties || {}));
  }
}).addTo(map);

var cityLayer = L.geoJSON(routeData, {
  filter: function(feature) { return feature.geometry.type === 'Point'; },
  pointToLayer: function(feature, latlng) {
    return L.circleMarker(latlng, { radius: 7, color: '#ffffff', weight: 1.5,
                                    fillColor: '#ff7f0e', fillOpacity: 0.95 });
  },
  onEachFeature: function(feature, layer) {
    layer.bindPopup(popupHtml(feature.properties || {}));
  }
}).addTo(map);

var nearestLayer = L.geoJSON(nearestData, {
  style: function(feature) {
    var p = feature.properties || {};
    if (p.mutual) {
      return { color: '#e7298a', weight: 4, opacity: 0.95 };
    }
    return { color: '#00e0ff', weight: 3, opacity: 0.9, dashArray: '4,4' };
  },
  onEachFeature: function(feature, layer) {
    var p = feature.properties || {};
    var h = '<b>最近邻连接</b><br/>' + p.origin + ' ↔ ' + p.destination;
    h += '<br/>驾车时长：' + p.hours + ' 小时';
    h += (p.mutual ? '<br/>互为最近' : '<br/>单向最近');
    layer.bindPopup(h);
  }
}).addTo(map);

var radianceLayer = L.geoJSON(radianceData, {
  pointToLayer: function(feature, latlng) {
    var p = feature.properties || {};
    return L.circleMarker(latlng, {
      radius: p.rad_radius || 10,
      color: p.rad_color || '#d62728',
      weight: 2,
      fillColor: p.rad_color || '#d62728',
      fillOpacity: 0.25
    });
  },
  onEachFeature: function(feature, layer) {
    layer.bindPopup(metricPopupHtml(feature.properties || {}));
  }
}).addTo(map);

var labelLayer = L.layerGroup();
labelsData.features.forEach(function(f) {
  var p = f.properties || {};
  var ll = L.latLng(f.geometry.coordinates[1], f.geometry.coordinates[0]);
  var anchor = L.circleMarker(ll, { radius: 0.01, stroke: false, fillOpacity: 0, interactive: false });
  anchor.bindTooltip(p.name || '', {
    permanent: true,
    direction: 'top',
    offset: [0, -4],
    className: 'city-name-label'
  });
  labelLayer.addLayer(anchor);
});

var allBounds = L.latLngBounds([]);
if (routeLayer.getLayers().length) allBounds.extend(routeLayer.getBounds());
if (nearestLayer.getLayers().length) allBounds.extend(nearestLayer.getBounds());
if (radianceLayer.getLayers().length) allBounds.extend(radianceLayer.getBounds());
if (allBounds.isValid()) { map.fitBounds(allBounds, { padding: [40, 40] }); }

var overlays = Object.assign({}, overlayLayers, {
  '驾车路径': routeLayer,
  '城市点': cityLayer,
  '最近邻连接': nearestLayer,
  '辐射力指数': radianceLayer,
  '城市名': labelLayer
});
L.control.layers(baseLayers, overlays, { position: 'topright' }).addTo(map);
L.control.scale({ metric: true, imperial: false }).addTo(map);

var legend = L.control({ position: 'bottomleft' });
legend.onAdd = function() {
  var div = L.DomUtil.create('div', 'legend');
  div.innerHTML = __LEGEND_HTML__;
  return div;
};
legend.addTo(map);
</script>
</body>
</html>
"""


def export_network_html(
    geojson: Dict,
    out_path: str,
    title: str,
    results: list,
    mode: str,
    dmin: float,
    dmax: float,
    topk: int,
    basemap: str = "tianditu",
    tianditu_tk: str = "",
    carto_key: str = "",
    metrics: dict = None,
    city_coords: dict = None,
) -> Tuple[str, str]:
    """
    生成 CSV 批量模式的合并交互 HTML（多起点多终点网络图，按驾车时长渐变着色）。

    若提供 metrics（compute_city_metrics 结果）与 city_coords（{城市名: (lng,lat)}），
    额外叠加两个指标图层：
    - 「最近邻连接」：每个城市连向其驾车时间最近城市的线（互为最近加粗高亮）；
    - 「辐射力指数」：城市点按辐射力指数做大小 + 颜色编码。
    另据 city_coords 生成「城市名」标签图层（永久显示城市名称，可在图层面板开关）。
    """
    base_js, overlay_js, default_base, default_overlays = _build_basemap_js(
        basemap, tianditu_tk, carto_key
    )
    leaflet_css, leaflet_js = _load_leaflet_assets()
    geojson_str = json.dumps(geojson, ensure_ascii=False).replace("</", "<\\/")
    legend_html = _build_network_legend_html(results, mode, dmin, dmax, topk)

    empty_fc = {"type": "FeatureCollection", "features": []}
    nearest_geojson = empty_fc
    radiance_geojson = empty_fc
    labels_geojson = _build_label_geojson(city_coords)
    if metrics and city_coords:
        layers = _build_metric_layers(city_coords, metrics.get("rows", []))
        if layers:
            nearest_geojson, radiance_geojson, rad_legend = layers
            legend_html += rad_legend

    html = (
        _BATCH_HTML_TEMPLATE
        .replace("__TITLE__", title)
        .replace("__LEAFLET_CSS__", leaflet_css)
        .replace("__LEAFLET_JS__", leaflet_js)
        .replace("__GEOJSON__", geojson_str)
        .replace("__NEAREST_GEOJSON__", json.dumps(nearest_geojson, ensure_ascii=False).replace("</", "<\\/"))
        .replace("__RADIANCE_GEOJSON__", json.dumps(radiance_geojson, ensure_ascii=False).replace("</", "<\\/"))
        .replace("__LABELS_GEOJSON__", json.dumps(labels_geojson, ensure_ascii=False).replace("</", "<\\/"))
        .replace("__BASE_JS__", "\n  ".join(base_js))
        .replace("__OVERLAY_JS__", "\n  ".join(overlay_js))
        .replace("__DEFAULT_BASE__", json.dumps(default_base, ensure_ascii=False))
        .replace("__DEFAULT_OVERLAYS__", json.dumps(default_overlays, ensure_ascii=False))
        .replace("__LEGEND_HTML__", json.dumps(legend_html, ensure_ascii=False))
    )
    save_text(out_path, html)
    return out_path, default_base
