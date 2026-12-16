"""命令行入口：参数解析（含配置文件合并）、main 主流程。"""

import argparse
import os
import sys
from typing import Optional

from . import config
from . import geo
from . import utils
from .auth import KeyPool
from .cache import Cache
from .constants import STRATEGY_TABLE, strategy_help
from .geocode import resolve_point
from .pipeline import run_csv, save_pair_results
from .route import fetch_driving
from .summary import print_summary


def parse_args(argv: Optional[list] = None) -> argparse.Namespace:
    """解析命令行参数。参数默认值为 None，用于与配置文件做优先级合并。"""
    parser = argparse.ArgumentParser(
        description="基于高德驾车路径规划接口计算两城市间真实驾车路径（完整保留全部返回字段）。",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=strategy_help(),
    )
    parser.add_argument("--config", default=config.DEFAULT_CONFIG_PATH,
                        help="配置文件路径（YAML；默认 configs/config.yaml，不存在则用默认值）")
    parser.add_argument("--origin", default=None,
                        help="起点：城市名 或 'lng,lat' 坐标（单对模式必填；CSV 批量模式忽略，起点来自文件第1列）")
    parser.add_argument("--destination", default=None,
                        help="终点：城市名 或 'lng,lat' 坐标（单对模式必填；CSV 批量模式忽略）")
    parser.add_argument("--dest-file", default=None,
                        help="CSV 批量模式：读含表头「起点城市,终点城市,两两匹配城市」的 CSV（第3列两两匹配，或第1列起点×第2列终点）")
    parser.add_argument("--rerun", action="store_true", default=None,
                        help="配合 --dest-file 使用：把 CSV 当作「显式对列表」（前两列逐行一对）精确重跑，"
                             "不做两两匹配/笛卡尔积（用于消费 failed_pairs.csv 重跑清单）")
    parser.add_argument("--encoding", default=None,
                        help="CSV 文件编码（默认 auto 自动探测 utf-8/gb18030/big5/utf-16；"
                             "可显式指定如 gbk、utf-8、gb18030）")
    parser.add_argument("--city", default=None,
                        help="地理编码 city 限定：城市名存在同名歧义时，限定到指定城市"
                             "（城市名/citycode/adcode）")
    parser.add_argument("--sleep", type=float, default=None,
                        help="批量模式：每次 API 请求之间的间隔秒数（默认 1.0；每对城市约 3 次请求："
                             "起点编码、终点编码、驾车规划；触发限流可调大到 2.0+，企业 key 可设 0 关闭；"
                             "偶发 QPS 超限已内置自动重试）")
    parser.add_argument("--workers", type=int, default=None,
                        help="批量模式并发线程数（默认 1 串行；建议对齐高德 key 的 QPS 配额，"
                             "个人 key 约 3、企业 key 更高；设为 0 或 1 表示串行）")
    parser.add_argument("--top-k", type=int, default=None,
                        help="HTML 网络图 top-K：每个起点保留驾车时长最短的 K 个终点（默认 5；0 表示全连）")
    parser.add_argument("--keep-raw", action="store_true", default=None,
                        help="CSV 批量模式：额外为每对城市保存完整原始 JSON（含全部字段，默认关闭）")
    parser.add_argument("--key", default=None,
                        help="高德 Web 服务 key；可用英文逗号分隔多个以轮换（如 k1,k2,k3）。"
                             "优先级：--key > 配置文件 key_file（外部 keys.txt）> 配置文件 amap_keys > 环境变量")
    parser.add_argument("--simplify", type=float, default=None,
                        help="轨迹 Douglas-Peucker 抽稀容差（米；默认 0 不抽稀，全量跑建议 10~20）")
    parser.add_argument("--cache", default=None,
                        help="SQLite 响应缓存文件路径（默认 ./cache.db，用于断点续跑）")
    parser.add_argument("--no-cache", action="store_true", default=None,
                        help="禁用响应缓存（每次重新请求，不落盘）")
    parser.add_argument("--strategy", type=int, default=None, choices=sorted(STRATEGY_TABLE),
                        help="驾车策略编号（默认 10：高德地图默认策略，返回多条路径）")
    parser.add_argument("--extensions", default=None, choices=["base", "all"],
                        help="返回信息量（默认 all，保留全量字段）")
    parser.add_argument("--ferry", type=int, default=None, choices=[0, 1],
                        help="驾车路径是否使用轮渡（默认 0 使用；跨海城市对如青岛⇄大连走海路请设 0）")
    parser.add_argument("--outdir", default=None,
                        help="结果输出根目录（默认 ./output；每次运行在其下自动创建「时间戳_任务标签」子目录）")
    parser.add_argument("--basemap", default=None, choices=["tianditu", "cartodb"],
                        help="HTML 底图（默认 tianditu；无 tk 时自动降级 cartodb）")
    parser.add_argument("--tianditu-tk", default=None,
                        help="天地图 key。优先级：--tianditu-tk > keys.txt（tianditu: 前缀）"
                             "> 配置文件 tianditu_tk > 环境变量 TIANDITU_TK")
    parser.add_argument("--carto-key", default=None,
                        help="CartoDB key。优先级：--carto-key > keys.txt（carto: 前缀）"
                             "> 配置文件 carto_key > 环境变量 CARTO_KEY")
    parser.add_argument("--skip-shp", action="store_true", default=None,
                        help="不生成 Shapefile（真实路径线要素 + 城市点要素）")
    parser.add_argument("--skip-html", action="store_true", default=None,
                        help="不生成交互式 HTML 地图")
    return parser.parse_args(argv)


def main(argv: Optional[list] = None) -> int:
    args = parse_args(argv)

    # 加载配置文件并做三级合并（命令行 > 配置文件 > 默认值）
    cfg = config.load_config(args.config)
    if args.config and os.path.isfile(args.config):
        print(f"[配置] 已加载配置文件：{args.config}")
    args = config.merge_config(args, cfg)

    # 解析高德 key（--key > key_file > amap_keys > 环境变量）
    keys = config.resolve_keys(args.key, cfg)

    # 解析天地图 tk / CartoDB key（命令行 > keys.txt > 配置文件 > 环境变量）
    args.tianditu_tk = config.resolve_tianditu_tk(args.tianditu_tk, cfg)
    args.carto_key = config.resolve_carto_key(args.carto_key, cfg)

    if not keys:
        print("[错误] 未提供高德 key。请任选其一：", file=sys.stderr)
        print("       1) 命令行：--key 你的key（可逗号分隔多个）", file=sys.stderr)
        print("       2) 配置文件：configs/config.yaml 的 key_file（外部 keys.txt，推荐）或 amap_keys", file=sys.stderr)
        print("       3) 环境变量：AMAP_KEY / AMAP_KEY_1..AMAP_KEY_N", file=sys.stderr)
        print("       示例：cp configs/keys.txt.example configs/keys.txt 并填入你的 key", file=sys.stderr)
        return 2

    key_pool = KeyPool(keys)
    cache = None
    if not args.no_cache:
        cache = Cache(args.cache)
        print(f"[缓存] SQLite 响应缓存：{args.cache}（断点续跑；--no-cache 可关闭）")

    try:
        # 每次运行在 outdir 下自动创建「时间戳_任务标签」子目录
        if args.dest_file:
            tag = os.path.splitext(os.path.basename(args.dest_file))[0]
        else:
            # 单对模式：需 --origin 与 --destination
            if not args.origin or not args.destination:
                print("[错误] 单对模式需要 --origin 与 --destination；CSV 批量模式请用 --dest-file。", file=sys.stderr)
                return 2
            tag = f"{args.origin}-{args.destination}"
        args.outdir = utils.make_run_dir(args.outdir, tag)
        print(f"[输出] 本次结果目录：{args.outdir}")

        # CSV 批量模式
        if args.dest_file:
            return run_csv(args, key_pool, cache)

        try:
            # 1) 解析起终点（城市名 → 坐标）
            origin_pt, origin_geocode = resolve_point(args.origin, key_pool, cache=cache, city=args.city)
            destination_pt, destination_geocode = resolve_point(args.destination, key_pool, cache=cache, city=args.city)

            # 1.5) 直线距离（Haversine，GCJ-02 → WGS-84 后计算）
            straight_m, origin_wgs, dest_wgs = geo.straight_line_distance_m(
                origin_pt, destination_pt
            )

            # 2) 驾车路径规划
            print(f"[*] 请求驾车路径规划（strategy={args.strategy}, extensions={args.extensions}, ferry={args.ferry}）…")
            data, raw_text = fetch_driving(
                origin_pt, destination_pt, key_pool, args.strategy, args.extensions,
                cache=cache, ferry=args.ferry,
            )

            # 3) 落盘全部结果
            outdir = os.path.abspath(args.outdir)
            tk = args.tianditu_tk
            carto_key = args.carto_key

            _geojson, saved_paths, _base = save_pair_results(
                origin_name=args.origin,
                destination_name=args.destination,
                origin_pt=origin_pt,
                destination_pt=destination_pt,
                data=data,
                raw_text=raw_text,
                origin_geocode=origin_geocode,
                destination_geocode=destination_geocode,
                straight_m=straight_m,
                origin_wgs=origin_wgs,
                dest_wgs=dest_wgs,
                outdir=outdir,
                skip_shp=args.skip_shp,
                skip_html=args.skip_html,
                basemap=args.basemap,
                tianditu_tk=tk,
                carto_key=carto_key,
                simplify=args.simplify,
            )

            if not args.skip_html and args.basemap == "tianditu" and not tk:
                print("[提示] 未提供天地图 tk，HTML 底图已降级为 CartoDB"
                      "（可用 --tianditu-tk、keys.txt 的 tianditu: 行、配置 tianditu_tk 或环境变量 TIANDITU_TK 指定）。",
                      file=sys.stderr)

            # 4) 摘要
            print_summary(args.origin, args.destination, origin_pt, destination_pt,
                          data, saved_paths, straight_km=straight_m / 1000.0)
            return 0

        except (RuntimeError, ValueError) as e:
            print(f"[错误] {e}", file=sys.stderr)
            return 1
    finally:
        if cache is not None:
            cache.close()


if __name__ == "__main__":
    sys.exit(main())
