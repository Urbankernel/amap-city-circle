"""CSV 输入：编码自动探测、城市对读取。"""

import csv
import io
from typing import Any, Dict, Tuple

# CSV 输入编码候选（按优先级依次尝试；gb18030 覆盖 GBK/GB2312/GB18030）
_CSV_ENCODING_CANDIDATES = ("utf-8-sig", "gb18030", "big5", "utf-16")


def _read_csv_text(path: str, encoding: str = "auto") -> Tuple[str, str]:
    """
    读取文本文件内容，返回 (文本, 实际编码)。

    - encoding="auto"：按候选编码自动探测（utf-8-sig → gb18030 → big5 → utf-16），
      全部失败时用 utf-8 + errors="replace" 兜底，保证不中断。
    - encoding 为明确编码（如 "gbk" / "utf-8" / "gb18030"）：直接按该编码解码，错误原样抛出。
    """
    with open(path, "rb") as f:
        raw = f.read()

    if encoding and encoding != "auto":
        return raw.decode(encoding), encoding

    for enc in _CSV_ENCODING_CANDIDATES:
        try:
            return raw.decode(enc), enc
        except (UnicodeDecodeError, LookupError):
            continue
    # 兜底：强制替换非法字节，保证能继续解析（可能含乱码）
    return raw.decode("utf-8", errors="replace"), "utf-8(replace)"


def read_city_pairs(path: str, encoding: str = "auto") -> Dict[str, Any]:
    """
    从 CSV 文件读取城市对。表头固定为「起点城市,终点城市,两两匹配城市」，数据自表头后开始。

    城市对生成规则（按优先级）：
    1. 第3列（两两匹配城市）非空 → 该列城市**无向自配对**（a<b，排除自匹配，N(N-1)/2 对）；
    2. 否则第1列（起点）与第2列（终点）非空 → **笛卡尔积**（每个起点 × 每个终点，排除同名自匹配）；
    3. 否则报错。

    返回 {"pairs": [(origin, destination), ...], "mode": "pairwise"|"cross",
          "origins": [去重起点], "destinations": [去重终点], "encoding": 实际编码}。
    pairwise 模式下 origins 与 destinations 均为该城市集。
    """
    text, used_encoding = _read_csv_text(path, encoding)

    origins: list = []
    destinations: list = []
    pair_cities: list = []

    def _push(lst: list, v: str) -> None:
        v = (v or "").strip()
        if v:
            lst.append(v)

    rows = list(csv.reader(io.StringIO(text)))

    # 表头兼容：若首行首格含「起点/城市/名称」等关键词则视为表头并跳过
    data_rows = rows
    if rows:
        first_cell = (rows[0][0] if rows[0] else "").strip()
        if any(k in first_cell for k in ("起点", "城市", "名称", "origin", "city")):
            data_rows = rows[1:]

    for row in data_rows:
        if not row:
            continue
        _push(origins, row[0] if len(row) > 0 else "")
        _push(destinations, row[1] if len(row) > 1 else "")
        _push(pair_cities, row[2] if len(row) > 2 else "")

    origins = _dedup(origins)
    destinations = _dedup(destinations)
    pair_cities = _dedup(pair_cities)

    if pair_cities:
        pairs = [
            (pair_cities[i], pair_cities[j])
            for i in range(len(pair_cities))
            for j in range(i + 1, len(pair_cities))
        ]
        return {"pairs": pairs, "mode": "pairwise",
                "origins": pair_cities, "destinations": pair_cities,
                "encoding": used_encoding}

    if origins and destinations:
        pairs = [
            (o, d) for o in origins for d in destinations if o != d
        ]
        return {"pairs": pairs, "mode": "cross",
                "origins": origins, "destinations": destinations,
                "encoding": used_encoding}

    raise ValueError(
        "CSV 内容无效：请填写第3列「两两匹配城市」，"
        "或同时填写第1列「起点城市」与第2列「终点城市」。"
    )


def _dedup(lst: list) -> list:
    """去重并保序。"""
    seen, out = set(), []
    for v in lst:
        if v not in seen:
            seen.add(v)
            out.append(v)
    return out


def read_explicit_pairs(path: str, encoding: str = "auto") -> Dict[str, Any]:
    """
    读取「显式对列表」CSV：前两列逐行即一对 (origin, destination)，不做任何
    聚合（既不两两匹配、也不笛卡尔积）。用于消费重跑清单（failed_pairs.csv）
    做精确重跑。

    表头兼容：若首行首格含「起点/城市/名称/origin/city」等关键词则跳过。
    返回 {"pairs": [(origin, destination), ...], "mode": "explicit",
          "origins": [去重起点], "destinations": [去重终点], "encoding": 实际编码}。
    """
    text, used_encoding = _read_csv_text(path, encoding)

    pairs: list = []
    rows = list(csv.reader(io.StringIO(text)))
    data_rows = rows
    if rows:
        first_cell = (rows[0][0] if rows[0] else "").strip()
        if any(k in first_cell for k in ("起点", "城市", "名称", "origin", "city")):
            data_rows = rows[1:]

    for row in data_rows:
        if not row:
            continue
        o = (row[0] if len(row) > 0 else "").strip()
        d = (row[1] if len(row) > 1 else "").strip()
        if o and d:
            pairs.append((o, d))

    if not pairs:
        raise ValueError(
            "重跑清单为空：请确保前两列「起点城市,终点城市」逐行填写。"
        )

    origins = _dedup([o for o, _ in pairs])
    destinations = _dedup([d for _, d in pairs])
    return {"pairs": pairs, "mode": "explicit",
            "origins": origins, "destinations": destinations,
            "encoding": used_encoding}
