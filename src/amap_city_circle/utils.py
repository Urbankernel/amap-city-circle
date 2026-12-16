"""通用工具：文件落盘、文件名清洗、数值类型转换。"""

import json
import os
from datetime import datetime
from typing import Any, Optional


def _sanitize_filename(s: str) -> str:
    """
    把城市名 / 坐标整理为可安全用于文件名的片段。
    同时替换 "," 与 "."：坐标输入含小数点，若不替换，pyshp 会因
    os.path.splitext 把 "." 之后的 "95_route" 误判为扩展名而截断文件名。
    """
    s = (s or "unnamed").strip()
    for ch in '\\/:*?"<>|,.':
        s = s.replace(ch, "_")
    return s or "unnamed"


def save_text(path: str, text: str) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def save_json_pretty(path: str, data: Any) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def _to_int(value: Any) -> Optional[int]:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _to_float(value: Any) -> Optional[float]:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def make_run_dir(outdir: str, tag: str) -> str:
    """在 outdir 下创建「时间戳_任务标签」子目录，返回其绝对路径。

    命名规则：YYYYMMDD_HHMMSS_<tag>。时间戳前置，目录按名排序即时间序；
    tag 由调用方传入（单对为「起点-终点」，批量为 CSV 文件名 stem）。
    若同一秒内重复运行导致目录已存在，追加序号避免覆盖。
    """
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_tag = _sanitize_filename(tag)
    run_dir = os.path.join(outdir, f"{ts}_{safe_tag}")
    # 同秒重跑冲突时追加 _2、_3 … 序号
    candidate = run_dir
    n = 2
    while os.path.exists(candidate):
        candidate = f"{run_dir}_{n}"
        n += 1
    os.makedirs(candidate, exist_ok=True)
    return os.path.abspath(candidate)
