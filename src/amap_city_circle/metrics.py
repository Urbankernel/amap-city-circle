"""城市级指标：等时圈计数、中心度、可达圈紧密度、辐射力指数、最近邻连接。

所有指标均为「二次聚合」——输入 pair 数据（城市对 + 驾车时长），
不重新调用高德接口，零额外配额消耗。详细定义见 docs/METRICS.md。

用法：
    from amap_city_circle.metrics import compute_city_metrics
    data = compute_city_metrics(pairs, threshold=3.0)

或作为模块运行（读批量模式的 summary.csv）：
    python -m amap_city_circle.metrics output/xxx/summary.csv --outdir output/xxx
"""

import argparse
import csv
import heapq
import json
import os
import sys
from typing import Any, Dict, List, Optional, Tuple

# 等时圈分档（小时）
DEFAULT_BINS = (1, 2, 3, 5, 8)
# 可达圈阈值（小时）
DEFAULT_THRESHOLD = 3.0
# 最近邻数量
DEFAULT_K = 1

Pair = Tuple[str, str, float]  # (origin, destination, duration_hour)


# ---------------------------------------------------------------------------
# 基础：时长矩阵
# ---------------------------------------------------------------------------
def build_matrix(pairs: List[Pair]) -> Tuple[Dict[str, Dict[str, float]], List[str]]:
    """
    由 (origin, destination, duration_hour) 列表构建对称驾车时长矩阵。
    返回 (matrix, cities)。matrix[o][d] = hours，且 matrix[d][o] 取同一值
    （驾车时间近似对称）；cities 为去重后按名称排序的城市列表。
    """
    cities_set: set = set()
    edges: List[Pair] = []
    for o, d, h in pairs:
        if o == d:
            continue
        if h is None:
            continue
        cities_set.add(o)
        cities_set.add(d)
        edges.append((o, d, float(h)))
    cities = sorted(cities_set)
    matrix: Dict[str, Dict[str, float]] = {c: {} for c in cities}
    for o, d, h in edges:
        # 重复出现时取更短者（保证矩阵口径一致）
        if o in matrix and (d not in matrix[o] or h < matrix[o][d]):
            matrix[o][d] = h
            matrix[d][o] = h
    return matrix, cities


# ---------------------------------------------------------------------------
# 指标一：等时圈计数
# ---------------------------------------------------------------------------
def within_counts(
    matrix: Dict[str, Dict[str, float]], cities: List[str], bins: Tuple[int, ...] = DEFAULT_BINS
) -> Dict[str, Dict[str, int]]:
    """每个城市在 1/2/3/5/8h 等时圈内的可达城市数（累计口径）。"""
    result: Dict[str, Dict[str, int]] = {}
    for c in cities:
        counts = {f"within_{b}h_count": 0 for b in bins}
        for o, h in matrix[c].items():
            if o == c:
                continue
            for b in bins:
                if h <= b:
                    counts[f"within_{b}h_count"] += 1
        result[c] = counts
    return result


# ---------------------------------------------------------------------------
# 指标二：中心度（接近中心性 + 介数中心性）
# ---------------------------------------------------------------------------
def closeness_centrality(
    matrix: Dict[str, Dict[str, float]], cities: List[str]
) -> Dict[str, float]:
    """接近中心性：到其他城市驾车时间之和的倒数（乘 (N-1) 归一化）。"""
    n = len(cities)
    result: Dict[str, float] = {}
    for c in cities:
        total = sum(matrix[c].get(o, 0.0) for o in cities if o != c)
        if total <= 0:
            result[c] = 0.0
        else:
            result[c] = (n - 1) / total
    return result


def betweenness_centrality(
    matrix: Dict[str, Dict[str, float]], cities: List[str]
) -> Dict[str, float]:
    """
    介数中心性（加权 Brandes 算法，边权 = 驾车时间）。
    返回无向图口径（累加后除以 2）。

    注意：全连接且驾车时间近似满足三角不等式时，最短路径多为直连边，
    该值趋近 0；在稀疏图（最近邻连接 / top-K 图）上才有明显区分度。
    """
    betweenness = {c: 0.0 for c in cities}
    inf = float("inf")

    for s in cities:
        dist = {c: inf for c in cities}
        sigma = {c: 0.0 for c in cities}
        pred: Dict[str, List[str]] = {c: [] for c in cities}
        dist[s] = 0.0
        sigma[s] = 1.0
        pq = [(0.0, s)]
        stack: List[str] = []

        while pq:
            d, v = heapq.heappop(pq)
            if d > dist[v]:
                continue
            stack.append(v)
            for w, wt in matrix[v].items():
                if w == v:
                    continue
                nd = d + wt
                if nd < dist[w]:
                    dist[w] = nd
                    sigma[w] = sigma[v]
                    pred[w] = [v]
                    heapq.heappush(pq, (nd, w))
                elif nd == dist[w]:
                    sigma[w] += sigma[v]
                    pred[w].append(v)

        delta = {c: 0.0 for c in cities}
        while stack:
            w = stack.pop()
            for v in pred[w]:
                if sigma[w] > 0:
                    delta[v] += (sigma[v] / sigma[w]) * (1.0 + delta[w])
            if w != s:
                betweenness[w] += delta[w]

    for c in cities:
        betweenness[c] /= 2.0
    return betweenness


# ---------------------------------------------------------------------------
# 指标三：可达圈紧密度
# ---------------------------------------------------------------------------
def circle_cohesion(
    matrix: Dict[str, Dict[str, float]],
    cities: List[str],
    threshold: float = DEFAULT_THRESHOLD,
) -> Dict[str, float]:
    """可达圈紧密度：阈值 T 内的朋友圈内部互相可达的边占比。"""
    result: Dict[str, float] = {}
    inf = float("inf")
    for c in cities:
        friends = [o for o in cities if o != c and matrix[c].get(o, inf) <= threshold]
        k = len(friends)
        if k < 2:
            result[c] = 0.0
            continue
        internal = 0
        for i in range(k):
            for j in range(i + 1, k):
                if matrix[friends[i]].get(friends[j], inf) <= threshold:
                    internal += 1
        result[c] = internal / (k * (k - 1) / 2.0)
    return result


# ---------------------------------------------------------------------------
# 指标四：辐射力指数
# ---------------------------------------------------------------------------
def _default_weight(hours: float) -> float:
    """默认分档权重：≤1h 5 分，≤2h 4 分，≤3h 3 分，≤5h 2 分，≤8h 1 分。"""
    if hours <= 1:
        return 5.0
    if hours <= 2:
        return 4.0
    if hours <= 3:
        return 3.0
    if hours <= 5:
        return 2.0
    if hours <= 8:
        return 1.0
    return 0.0


def radiance_index(
    matrix: Dict[str, Dict[str, float]], cities: List[str]
) -> Dict[str, float]:
    """辐射力指数：对每个城市，把到所有城市的驾车时间按权重累加。"""
    result: Dict[str, float] = {}
    for c in cities:
        result[c] = sum(_default_weight(h) for o, h in matrix[c].items() if o != c)
    return result


# ---------------------------------------------------------------------------
# 指标五：最近邻连接
# ---------------------------------------------------------------------------
def nearest_neighbor(
    matrix: Dict[str, Dict[str, float]], cities: List[str], k: int = DEFAULT_K
) -> Dict[str, List[Tuple[str, float]]]:
    """最近邻连接：每个城市驾车时间最近的前 k 个城市（升序）。"""
    result: Dict[str, List[Tuple[str, float]]] = {}
    for c in cities:
        items = sorted((h, o) for o, h in matrix[c].items() if o != c)
        result[c] = [(o, h) for h, o in items[:k]]
    return result


# ---------------------------------------------------------------------------
# 汇总：一次算全
# ---------------------------------------------------------------------------
def compute_city_metrics(
    pairs: List[Pair],
    threshold: float = DEFAULT_THRESHOLD,
    bins: Tuple[int, ...] = DEFAULT_BINS,
    k: int = DEFAULT_K,
) -> Dict[str, Any]:
    """
    一次计算全部城市级指标。pairs 为 [(origin, destination, duration_hour), ...]。

    返回 {
        "cities": [城市名...],
        "matrix": {城市: {城市: 小时}},
        "rows": [{city, within_*h_count, closeness, betweenness,
                  circle_cohesion, radiance_index, nearest_neighbor,
                  nearest_neighbor_hours, nearest_neighbors}, ...],
    }
    """
    matrix, cities = build_matrix(pairs)
    if not cities:
        return {"cities": [], "matrix": {}, "rows": []}

    wc = within_counts(matrix, cities, bins)
    cl = closeness_centrality(matrix, cities)
    bt = betweenness_centrality(matrix, cities)
    co = circle_cohesion(matrix, cities, threshold)
    rd = radiance_index(matrix, cities)
    nn = nearest_neighbor(matrix, cities, k)

    rows: List[Dict[str, Any]] = []
    for c in cities:
        row: Dict[str, Any] = {"city": c}
        for b in bins:
            row[f"within_{b}h_count"] = wc[c].get(f"within_{b}h_count", 0)
        row["closeness"] = round(cl[c], 6)
        row["betweenness"] = round(bt[c], 6)
        row["circle_cohesion"] = round(co[c], 6)
        row["radiance_index"] = round(rd[c], 2)
        nbrs = nn[c]
        row["nearest_neighbor"] = nbrs[0][0] if nbrs else ""
        row["nearest_neighbor_hours"] = round(nbrs[0][1], 2) if nbrs else ""
        row["nearest_neighbors"] = [(o, round(h, 2)) for o, h in nbrs]
        rows.append(row)

    return {"cities": cities, "matrix": matrix, "rows": rows}


# ---------------------------------------------------------------------------
# 输入适配：从 results 列表 / summary.csv 读取
# ---------------------------------------------------------------------------
def pairs_from_results(results: List[Dict[str, Any]]) -> List[Pair]:
    """从 pipeline 的 results 列表（含 origin/destination/duration_hour）提取 pair。"""
    out: List[Pair] = []
    for r in results:
        o = r.get("origin")
        d = r.get("destination")
        h = r.get("duration_hour")
        if o and d and h is not None:
            out.append((str(o), str(d), float(h)))
    return out


def pairs_from_summary_csv(path: str) -> List[Pair]:
    """从批量模式生成的 summary.csv 读取 pair（按列名定位，兼容列顺序变化）。"""
    pairs: List[Pair] = []
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.reader(f)
        header = next(reader, None)
        if not header:
            return pairs
        idx = {name.strip(): i for i, name in enumerate(header)}
        oi = idx.get("origin")
        di = idx.get("destination")
        hi = idx.get("driving_duration_hour")
        if oi is None or di is None or hi is None:
            raise ValueError(
                "summary.csv 缺少必需列：origin / destination / driving_duration_hour"
            )
        for row in reader:
            if len(row) <= max(oi, di, hi):
                continue
            try:
                hours = float(row[hi])
            except (ValueError, TypeError):
                continue
            pairs.append((row[oi].strip(), row[di].strip(), hours))
    return pairs


# ---------------------------------------------------------------------------
# 输出
# ---------------------------------------------------------------------------
def write_metrics_csv(path: str, rows: List[Dict[str, Any]], bins: Tuple[int, ...]) -> None:
    """写出 metrics.csv（utf-8-sig，Excel 可直接打开）。"""
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    fields = (
        ["city"]
        + [f"within_{b}h_count" for b in bins]
        + ["closeness", "betweenness", "circle_cohesion", "radiance_index",
           "nearest_neighbor", "nearest_neighbor_hours"]
    )
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(fields)
        for r in rows:
            w.writerow([r.get(field, "") for field in fields])


def write_metrics_json(path: str, data: Dict[str, Any]) -> None:
    """写出 metrics.json（含矩阵与每城市前 k 个最近邻）。"""
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------------------
# 命令行入口
# ---------------------------------------------------------------------------
def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="城市级指标计算：基于批量 summary.csv 的 pair 数据二次聚合，"
                    "输出等时圈计数、中心度、可达圈紧密度、辐射力指数、最近邻连接。"
    )
    parser.add_argument("summary_csv", help="批量模式生成的 summary.csv（含 driving_duration_hour 列）")
    parser.add_argument("--outdir", default=None,
                        help="输出目录（默认与 summary.csv 同目录）")
    parser.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD,
                        help="可达圈阈值（小时，默认 3.0）")
    parser.add_argument("--bins", default=",".join(str(b) for b in DEFAULT_BINS),
                        help="等时圈分档（逗号分隔，默认 1,2,3,5,8）")
    parser.add_argument("--k", type=int, default=DEFAULT_K,
                        help="最近邻数量（默认 1）")
    args = parser.parse_args(argv)

    if not os.path.isfile(args.summary_csv):
        print(f"[错误] 找不到 summary.csv：{args.summary_csv}", file=sys.stderr)
        return 1

    try:
        bins = tuple(int(x.strip()) for x in args.bins.split(",") if x.strip())
    except ValueError:
        print("[错误] --bins 需为逗号分隔的整数，如 1,2,3,5,8", file=sys.stderr)
        return 1

    outdir = args.outdir or os.path.dirname(os.path.abspath(args.summary_csv)) or "."
    try:
        pairs = pairs_from_summary_csv(args.summary_csv)
    except (OSError, ValueError) as e:
        print(f"[错误] 读取 summary.csv 失败：{e}", file=sys.stderr)
        return 1

    if not pairs:
        print("[错误] summary.csv 中没有可用的城市对数据。", file=sys.stderr)
        return 1

    data = compute_city_metrics(pairs, threshold=args.threshold, bins=bins, k=args.k)
    csv_path = os.path.join(outdir, "metrics.csv")
    json_path = os.path.join(outdir, "metrics.json")
    write_metrics_csv(csv_path, data["rows"], bins)
    write_metrics_json(json_path, data)

    print(f"城市级指标已生成（共 {len(data['cities'])} 个城市）：")
    print(f"  · {csv_path}")
    print(f"  · {json_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
