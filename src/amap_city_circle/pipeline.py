"""流程编排：单对结果落盘（save_pair_results）与 CSV 批量模式（run_csv）。"""

import argparse
import concurrent.futures
import os
import sys
import threading
import traceback
from typing import Any, Dict, Optional, Tuple

from . import crs, geo
from .auth import KeyPool
from .cache import Cache
from .constants import EARTH_RADIUS_M
from .csv_input import read_city_pairs, read_explicit_pairs
from .export_geojson import build_network_geojson, build_route_geojson
from .export_html import _time_to_color, export_network_html, export_route_html
from .export_shp import (
    export_city_points_shp,
    export_lines_shp,
    export_route_shp,
)
from .geocode import resolve_point
from .route import fetch_driving
from .simplify import extract_path_coords, pick_shortest_path
from .summary import apply_topk, write_matrix_csv, write_summary_csv
from .utils import _sanitize_filename, _to_int, save_json_pretty, save_text
from . import metrics as _metrics


def save_pair_results(
    origin_name: str,
    destination_name: str,
    origin_pt: str,
    destination_pt: str,
    data: Dict[str, Any],
    raw_text: str,
    origin_geocode: Optional[Dict[str, Any]],
    destination_geocode: Optional[Dict[str, Any]],
    straight_m: float,
    origin_wgs: Tuple[float, float],
    dest_wgs: Tuple[float, float],
    outdir: str,
    skip_shp: bool,
    skip_html: bool,
    basemap: str,
    tianditu_tk: str,
    carto_key: str,
    simplify: float = 0.0,
) -> Tuple[Dict[str, Any], Dict[str, str], str]:
    """
    保存一对城市（起→终）的全部结果文件：完整 JSON、原始文本、地理编码、
    GeoJSON、直线距离 JSON、SHP、交互 HTML（可选）。
    返回 (geojson, saved_paths, base)。
    """
    base = f"{_sanitize_filename(origin_name)}_to_{_sanitize_filename(destination_name)}"
    straight_km = straight_m / 1000.0

    route_path = os.path.join(outdir, f"{base}_driving_route.json")
    raw_path = os.path.join(outdir, f"{base}_driving_route.raw.json")
    save_json_pretty(route_path, data)
    save_text(raw_path, raw_text)
    saved_paths: Dict[str, str] = {
        "驾车路径（完整 JSON，美化）": route_path,
        "驾车路径（原始返回文本）": raw_path,
    }

    if origin_geocode is not None:
        g_path = os.path.join(outdir, f"geocode_{_sanitize_filename(origin_name)}.json")
        save_json_pretty(g_path, origin_geocode)
        saved_paths[f"起点地理编码（{origin_name}）"] = g_path
    if destination_geocode is not None:
        g_path = os.path.join(outdir, f"geocode_{_sanitize_filename(destination_name)}.json")
        save_json_pretty(g_path, destination_geocode)
        saved_paths[f"终点地理编码（{destination_name}）"] = g_path

    geojson = build_route_geojson(
        origin_name, destination_name, origin_pt, destination_pt, data,
        crs="wgs84", simplify=simplify,
    )
    geojson_path = os.path.join(outdir, f"{base}_route.geojson")
    save_json_pretty(geojson_path, geojson)
    saved_paths["真实路径（GeoJSON，WGS-84）"] = geojson_path

    straight_path = os.path.join(outdir, f"{base}_straight_distance.json")
    straight_info = {
        "origin": origin_name,
        "destination": destination_name,
        "origin_gcj02": origin_pt,
        "destination_gcj02": destination_pt,
        "origin_wgs84": [round(origin_wgs[0], 6), round(origin_wgs[1], 6)],
        "destination_wgs84": [round(dest_wgs[0], 6), round(dest_wgs[1], 6)],
        "straight_distance_km": round(straight_km, 3),
        "straight_distance_m": round(straight_m, 1),
        "earth_radius_m": EARTH_RADIUS_M,
        "formula": "Haversine",
    }
    save_json_pretty(straight_path, straight_info)
    saved_paths["直线距离（Haversine，JSON）"] = straight_path

    if not skip_shp:
        shp_base = os.path.join(outdir, f"{base}_route")
        shp_path = export_route_shp(geojson, shp_base, origin_name, destination_name)
        if shp_path:
            saved_paths["真实路径（Shapefile，WGS-84）"] = shp_path

    if not skip_html:
        html_path = os.path.join(outdir, f"{base}_map.html")
        html_out, used_base = export_route_html(
            geojson, html_path, origin_name, destination_name,
            basemap=basemap, tianditu_tk=tianditu_tk, carto_key=carto_key,
        )
        saved_paths[f"交互地图（HTML，{used_base}底图）"] = html_out

    return geojson, saved_paths, base


def run_csv(args: argparse.Namespace, key_pool: KeyPool, cache: Optional[Cache]) -> int:
    """CSV 批量模式：读取城市对列表，逐对计算最短驾车路线，输出统一汇总产物。"""
    try:
        if getattr(args, "rerun", False):
            info = read_explicit_pairs(args.dest_file, encoding=args.encoding)
        else:
            info = read_city_pairs(args.dest_file, encoding=args.encoding)
    except (OSError, ValueError) as e:
        print(f"[错误] 读取 CSV 失败：{e}", file=sys.stderr)
        return 1
    pairs = info["pairs"]
    if not pairs:
        print(f"[错误] CSV 中没有可用的城市对：{args.dest_file}", file=sys.stderr)
        return 1

    mode = info["mode"]
    origins = info["origins"]
    destinations = info["destinations"]
    outdir = os.path.abspath(args.outdir)
    tk = args.tianditu_tk
    carto_key = args.carto_key

    print("=" * 64)
    print(f"CSV 批量驾车路径：{mode} 模式，共 {len(pairs)} 对城市"
          f"（文件编码 {info.get('encoding', '?')}）")
    print("=" * 64)

    # —— 预地理编码：唯一城市集只解析一次（去重 + fail-fast）——
    unique_cities = list(dict.fromkeys(list(origins) + list(destinations)))
    print(f"[预解析] 共 {len(unique_cities)} 个唯一城市，先行地理编码…")
    city_geocode: Dict[str, Dict[str, Any]] = {}
    failed_cities: list = []
    failed_city_reasons: Dict[str, str] = {}
    for name in unique_cities:
        try:
            pt, geo_resp = resolve_point(
                name, key_pool, sleep=args.sleep, cache=cache, city=args.city
            )
            lng, lat = (float(x) for x in pt.split(","))
            city_geocode[name] = {
                "pt": pt,
                "geocode": geo_resp,
                "wgs": crs.gcj02_to_wgs84(lng, lat),
            }
        except (RuntimeError, ValueError) as e:
            print(f"  [预解析失败] {name}：{e}", file=sys.stderr)
            failed_cities.append(name)
            failed_city_reasons[name] = str(e)
    if failed_cities:
        print(f"[提示] {len(failed_cities)} 个城市地理编码失败，相关城市对将被跳过："
              f"{', '.join(failed_cities)}", file=sys.stderr)
    city_coords: Dict[str, Tuple[float, float]] = {
        name: info["wgs"] for name, info in city_geocode.items()
    }

    # —— 逐对算路（并发可选）——
    workers = max(1, int(getattr(args, "workers", 1) or 1))
    results: list = []
    failures: list = []
    skipped = 0
    total = len(pairs)
    progress_lock = threading.Lock()
    progress = {"done": 0}

    def _process_pair(pair: Tuple[str, str]) -> Tuple[Any, ...]:
        origin_name, dest_name = pair
        if origin_name in failed_cities or dest_name in failed_cities:
            return ("skip", origin_name, dest_name, "地理编码失败")
        origin_pt = city_geocode[origin_name]["pt"]
        dest_pt = city_geocode[dest_name]["pt"]
        straight_m, origin_wgs, dest_wgs = geo.straight_line_distance_m(origin_pt, dest_pt)
        data, raw_text = fetch_driving(
            origin_pt, dest_pt, key_pool, args.strategy, args.extensions,
            sleep=args.sleep, cache=cache, ferry=args.ferry,
        )

        route = data.get("route") or {}
        path = pick_shortest_path(route.get("paths") or [])
        if path is None:
            raise RuntimeError("接口未返回任何路径方案")

        distance_m = _to_int(path.get("distance")) or 0
        duration_s = _to_int(path.get("duration")) or 0
        tolls = path.get("tolls")
        toll_distance_m = _to_int(path.get("toll_distance")) or 0
        strategy = path.get("strategy") or args.strategy
        straight_km = straight_m / 1000.0
        detour_ratio = (distance_m / straight_m) if straight_m else None

        coords = extract_path_coords(path, tolerance=args.simplify)
        wgs_coords = [list(crs.gcj02_to_wgs84(lng, lat)) for lng, lat in coords] if coords else []

        if args.keep_raw:
            base = f"{_sanitize_filename(origin_name)}_to_{_sanitize_filename(dest_name)}"
            save_json_pretty(os.path.join(outdir, f"{base}_driving_route.json"), data)
            save_text(os.path.join(outdir, f"{base}_driving_route.raw.json"), raw_text)

        return ("ok", {
            "origin": origin_name,
            "destination": dest_name,
            "origin_wgs": origin_wgs,
            "dest_wgs": dest_wgs,
            "coords": wgs_coords,
            "straight_km": straight_km,
            "distance_m": distance_m,
            "distance_km": distance_m / 1000.0,
            "duration_s": duration_s,
            "duration_hour": duration_s / 3600.0,
            "tolls": tolls,
            "toll_distance_m": toll_distance_m,
            "detour_ratio": detour_ratio,
            "strategy": strategy,
            "color": "",
        })

    def _run_pair(pair: Tuple[str, str]) -> Tuple[Any, ...]:
        try:
            outcome = _process_pair(pair)
        except (RuntimeError, ValueError) as e:
            outcome = ("fail", pair[0], pair[1], str(e))
        with progress_lock:
            progress["done"] += 1
            mark = "✓" if outcome[0] == "ok" else ("·" if outcome[0] == "skip" else "✗")
            print(f"[{progress['done']}/{total}] {pair[0]} → {pair[1]} {mark}")
        return outcome

    if workers > 1:
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
            outcomes = list(ex.map(_run_pair, pairs))
    else:
        outcomes = [_run_pair(p) for p in pairs]

    for outcome in outcomes:
        status = outcome[0]
        if status == "ok":
            results.append(outcome[1])
        elif status == "skip":
            skipped += 1
        else:
            failures.append((outcome[1], outcome[2], outcome[3]))
            print(f"  [跳过] {outcome[1]} → {outcome[2]}：{outcome[3]}", file=sys.stderr)

    if failed_cities or failures:
        _write_failure_artifacts(outdir, failed_cities, failed_city_reasons, failures)
        print(f"\n失败清单：{os.path.join(outdir, 'failures.csv')}")
        for name in failed_cities:
            print(f"  · [geocode] {name}: {failed_city_reasons.get(name, '')}")
        for o, d, err in failures:
            print(f"  · [route] {o} → {d}: {err}")
        if failures:
            print(f"重跑清单：{os.path.join(outdir, 'failed_pairs.csv')}"
                  f"（可用 --dest-file 该文件 --rerun 精确重跑）")

    if not results:
        print("[错误] 所有城市对均失败，未生成任何结果。", file=sys.stderr)
        return 1

    # 颜色按驾车时长渐变（绿→黄→红）
    durs = [r["duration_s"] for r in results]
    dmin, dmax = min(durs), max(durs)
    for r in results:
        r["color"] = _time_to_color(r["duration_s"], dmin, dmax)

    # 全量合并 GeoJSON（数据产物，不受 top-K 过滤）
    full_geojson = build_network_geojson(results)
    full_gj_path = os.path.join(outdir, "routes.geojson")
    save_json_pretty(full_gj_path, full_geojson)

    # 汇总 CSV（全量）
    summary_path = os.path.join(outdir, "summary.csv")
    write_summary_csv(summary_path, results)

    # 矩阵（全量）
    write_matrix_csv(os.path.join(outdir, "duration_matrix.csv"),
                     origins, destinations, mode, results, "duration_hour")
    write_matrix_csv(os.path.join(outdir, "distance_matrix.csv"),
                     origins, destinations, mode, results, "distance_km")
    write_matrix_csv(os.path.join(outdir, "straight_matrix.csv"),
                     origins, destinations, mode, results, "straight_km")

    # 合并 SHP（全量）
    shp_path = None
    city_shp_path = None
    if not args.skip_shp:
        shp_path = export_lines_shp(full_geojson, os.path.join(outdir, "routes"))
        city_shp_path = export_city_points_shp(
            city_coords, mode, origins, destinations, os.path.join(outdir, "cities")
        )

    # 城市级指标（复用 pair 数据二次聚合，零额外 API 请求）——提前计算，供 HTML 分图层使用
    metric_data = None
    try:
        metric_data = _metrics.compute_city_metrics(_metrics.pairs_from_results(results))
    except Exception as e:
        print(f"[警告] 城市级指标计算失败，未生成 metrics.csv / metrics.json，"
              f"HTML 地图将无指标图层：{e}", file=sys.stderr)
        traceback.print_exc()
        try:
            save_text(
                os.path.join(outdir, "metrics_error.txt"),
                "城市级指标计算失败（未生成 metrics.csv / metrics.json）\n\n"
                + traceback.format_exc(),
            )
        except OSError:
            pass

    # 交互 HTML（top-K 过滤）
    html_out, used_base = None, ""
    if not args.skip_html:
        keep_idx = apply_topk(results, mode, args.top_k)
        kept = [results[i] for i in keep_idx]
        kept_geojson = build_network_geojson(kept)
        title = (
            "城市驾车路径网络（两两匹配）" if mode == "pairwise"
            else "城市驾车路径网络（起点→终点）"
        )
        html_out, used_base = export_network_html(
            kept_geojson, os.path.join(outdir, "map.html"), title, kept, mode,
            dmin, dmax, args.top_k,
            basemap=args.basemap, tianditu_tk=tk, carto_key=carto_key,
            metrics=metric_data, city_coords=city_coords,
        )

    print("\n" + "=" * 64)
    summary_msg = f"批量完成：成功 {len(results)} / 失败 {len(failures)}"
    if skipped:
        summary_msg += f" / 跳过(地理编码失败) {skipped}"
    print(summary_msg)
    print("=" * 64)
    print(f"汇总 CSV：{summary_path}")
    print(f"时长矩阵（小时）：{os.path.join(outdir, 'duration_matrix.csv')}")
    print(f"距离矩阵（km）：{os.path.join(outdir, 'distance_matrix.csv')}")
    print(f"直线距离矩阵（km）：{os.path.join(outdir, 'straight_matrix.csv')}")
    print(f"合并 GeoJSON：{full_gj_path}")
    if shp_path:
        print(f"合并 SHP：{shp_path}")
    if city_shp_path:
        print(f"城市点要素 SHP：{city_shp_path}")
    if html_out:
        print(f"交互地图（{used_base}底图）：{html_out}")

    # 城市级指标落盘（CSV + JSON）
    if metric_data is not None:
        _metrics.write_metrics_csv(
            os.path.join(outdir, "metrics.csv"), metric_data["rows"], _metrics.DEFAULT_BINS
        )
        _metrics.write_metrics_json(os.path.join(outdir, "metrics.json"), metric_data)
        print(f"城市级指标：{os.path.join(outdir, 'metrics.csv')}（{len(metric_data['cities'])} 个城市）")

    return 0


def _write_failure_artifacts(
    outdir: str,
    failed_cities: list,
    failed_city_reasons: Dict[str, str],
    failures: list,
) -> None:
    """把失败信息落盘为 failures.csv（人类可读清单）+ failed_pairs.csv（显式重跑清单）。

    failed_cities: 地理编码失败的城市名列表；
    failed_city_reasons: {城市名: 失败原因}；
    failures: [(origin, destination, reason), ...] 算路失败对。
    """
    import csv

    os.makedirs(outdir, exist_ok=True)

    # 1) 失败清单（人类可读，含 geocode 失败与算路失败两类）
    csv_path = os.path.join(outdir, "failures.csv")
    with open(csv_path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["type", "origin", "destination", "reason"])
        for name in failed_cities:
            w.writerow(["geocode", name, "", failed_city_reasons.get(name, "")])
        for o, d, err in failures:
            w.writerow(["route", o, d, err])

    # 2) 显式重跑清单（只含算路失败对，可被 --dest-file --rerun 精确消费）
    if failures:
        rerun_path = os.path.join(outdir, "failed_pairs.csv")
        with open(rerun_path, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["起点城市", "终点城市"])
            for o, d, _ in failures:
                w.writerow([o, d])
