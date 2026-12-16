"""配置系统：极简 YAML 解析、外部 key 文件读取、命令行/配置文件/环境变量三级合并。

优先级（从高到低）：
- 普通参数：命令行 > configs/config.yaml > 内置默认值；
- 高德 key：--key > 配置文件 key_file（外部 keys.txt）> 配置文件 amap_keys > 环境变量；
- 天地图 tk / CartoDB key：--tianditu-tk / --carto-key > keys.txt（tianditu:/carto: 前缀）
  > 配置文件 tianditu_tk / carto_key > 环境变量 TIANDITU_TK / CARTO_KEY。

外部 key 文件（configs/keys.txt，推荐）统一存放三类 key，每行一个、类型前缀可选（不区分大小写）：
- 无前缀 或 `amap:` 前缀 → 高德 key（可多个、可逗号分隔）；
- `tianditu:` 前缀 → 天地图 tk（一个）；
- `carto:` 前缀 → CartoDB key（一个）。

配置保持「零第三方依赖」：内置极简 YAML 解析器，仅支持本项目所需的
扁平 key:value、块列表（- item）与行内列表（[a, b, c]）、# 注释。
"""

import os
import re
from typing import Any, Dict, List, Optional

# ---------------------------------------------------------------------------
# 内置默认值（与命令行参数 dest 名一一对应）
# ---------------------------------------------------------------------------
DEFAULTS: Dict[str, Any] = {
    "origin": None,
    "destination": None,
    "dest_file": None,
    "encoding": "auto",
    "sleep": 1.0,
    "top_k": 5,
    "keep_raw": False,
    "key": None,
    "simplify": 0.0,
    "cache": "cache.db",
    "no_cache": False,
    "strategy": 10,
    "extensions": "all",
    "ferry": 0,
    "city": None,
    "workers": 1,
    "outdir": "output",
    "basemap": "tianditu",
    "skip_shp": False,
    "skip_html": False,
}

# 默认配置文件路径（相对于运行目录）
DEFAULT_CONFIG_PATH = "configs/config.yaml"

# 默认外部 key 文件路径（相对于运行目录）
DEFAULT_KEY_FILE = "configs/keys.txt"

_KEY_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_\-]*)\s*:\s*(.*)$")


def _parse_scalar(raw: str) -> Any:
    """把 YAML 标量文本解析为 Python 值（字符串/数字/布尔/null/行内列表）。"""
    s = raw.strip()

    # 去行尾注释（简单处理：找到第一个 # 且前面是空白则截断；key 值一般不含 #）
    hash_idx = s.find(" #")
    if hash_idx >= 0:
        s = s[:hash_idx].strip()
    if s == "":
        return None

    # 引号字符串
    if len(s) >= 2 and s[0] in "\"'" and s[-1] == s[0]:
        return s[1:-1]

    # 行内列表 [a, b, c]
    if s.startswith("[") and s.endswith("]"):
        inner = s[1:-1].strip()
        if inner == "":
            return []
        items = [_parse_scalar(x) for x in inner.split(",")]
        return items

    # 布尔
    low = s.lower()
    if low in ("true", "yes", "on"):
        return True
    if low in ("false", "no", "off"):
        return False
    if low in ("null", "none", "~"):
        return None

    # 数字
    try:
        if "." in s or "e" in s.lower():
            return float(s)
        return int(s)
    except ValueError:
        pass

    return s


def _parse_yaml(text: str) -> Dict[str, Any]:
    """极简 YAML 解析器：仅支持扁平 key:value、# 注释、块列表与行内列表。"""
    result: Dict[str, Any] = {}
    lines = text.splitlines()
    n = len(lines)
    i = 0
    while i < n:
        raw = lines[i]
        stripped = raw.strip()
        # 空行 / 注释行
        if not stripped or stripped.startswith("#"):
            i += 1
            continue

        m = _KEY_RE.match(stripped)
        if not m:
            i += 1
            continue
        key = m.group(1)
        rest = m.group(2).strip()

        # 值在下一段缩进的块列表（如 amap_keys:\n  - k1\n  - k2）
        if rest == "" or rest.startswith("#"):
            items: List[Any] = []
            j = i + 1
            while j < n:
                lj = lines[j]
                sj = lj.strip()
                if sj == "" or sj.startswith("#"):
                    j += 1
                    continue
                if sj.startswith("- ") or sj == "-":
                    items.append(_parse_scalar(sj[1:]))
                    j += 1
                    continue
                break
            result[key] = items if items else None
            i = j
            continue

        result[key] = _parse_scalar(rest)
        i += 1
    return result


def load_config(path: Optional[str]) -> Dict[str, Any]:
    """
    加载 YAML 配置文件，返回 dict。文件不存在时返回空 dict（不报错，开箱即用）。
    """
    if not path or not os.path.isfile(path):
        return {}
    with open(path, "r", encoding="utf-8") as f:
        return _parse_yaml(f.read())


_KEY_TYPE_RE = re.compile(
    r"^(amap|gaode|tianditu|carto|cartodb)\s*[:=]\s*(.*)$", re.IGNORECASE
)


def read_keys_file_all(path: str) -> Dict[str, Any]:
    """
    读取外部 key 文件，按类型归类。

    每行一个 key，支持 # 注释、空行、逗号分隔多个。类型前缀可选（不区分大小写）：
    - 无前缀 或 `amap:` / `gaode:` 前缀 → 高德 key（列表，去重保序）；
    - `tianditu:` 前缀 → 天地图 tk（取第一个非空）；
    - `carto:` / `cartodb:` 前缀 → CartoDB key（取第一个非空）。

    返回 {"amap": [..], "tianditu": "..", "carto": ".."}。
    """
    out: Dict[str, Any] = {"amap": [], "tianditu": "", "carto": ""}
    if not path or not os.path.isfile(path):
        return out
    with open(path, "r", encoding="utf-8") as f:
        for raw in f:
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            # 去行内注释（key 值一般不含 #，简单截断）
            if " #" in line:
                line = line.split(" #", 1)[0].strip()
            if not line:
                continue

            kind = "amap"
            value = line
            m = _KEY_TYPE_RE.match(line)
            if m:
                kind = m.group(1).lower()
                value = m.group(2).strip()

            if kind in ("amap", "gaode"):
                for k in value.split(","):
                    k = k.strip()
                    if k and k not in out["amap"]:
                        out["amap"].append(k)
            elif kind == "tianditu":
                v = value.split(",")[0].strip()
                if v and not out["tianditu"]:
                    out["tianditu"] = v
            elif kind in ("carto", "cartodb"):
                v = value.split(",")[0].strip()
                if v and not out["carto"]:
                    out["carto"] = v
    return out


def read_keys_file(path: str) -> List[str]:
    """
    向后兼容：返回 keys.txt 中的高德 key 列表（忽略 tianditu:/carto: 行）。
    """
    return read_keys_file_all(path)["amap"]


def _dedup(keys: List[str]) -> List[str]:
    seen, out = set(), []
    for k in keys:
        k = k.strip()
        if k and k not in seen:
            seen.add(k)
            out.append(k)
    return out


def resolve_keys(cli_key: Optional[str], config: Dict[str, Any]) -> List[str]:
    """
    解析高德 key 列表（去重、保序）。优先级：
    1. --key（命令行，可逗号分隔多个）；
    2. 配置文件 key_file 指定的外部文件（建议方式，key 不进 git）；
    3. 配置文件 amap_keys（直接内联）；
    4. 环境变量 AMAP_KEY / AMAP_KEY_1..N。
    """
    # 1) 命令行
    if cli_key:
        return _dedup([k for k in cli_key.split(",") if k.strip()])

    # 2) 外部 key 文件
    key_file = config.get("key_file") or DEFAULT_KEY_FILE
    file_keys = read_keys_file(key_file)
    if file_keys:
        return file_keys

    # 3) 配置文件内联 amap_keys
    amap = config.get("amap_keys")
    if amap:
        if isinstance(amap, str):
            return _dedup([k for k in amap.split(",") if k.strip()])
        if isinstance(amap, list):
            return _dedup([str(k) for k in amap if str(k).strip()])

    # 4) 环境变量
    env = os.environ.get("AMAP_KEY", "")
    raw = [k.strip() for k in env.split(",") if k.strip()]
    i = 1
    while True:
        k = os.environ.get(f"AMAP_KEY_{i}", "").strip()
        if not k:
            break
        raw.append(k)
        i += 1
    return _dedup(raw)


def _key_file_of(config: Dict[str, Any]) -> str:
    """取外部 key 文件路径：配置文件 key_file，缺省 DEFAULT_KEY_FILE。"""
    return config.get("key_file") or DEFAULT_KEY_FILE


def resolve_tianditu_tk(cli_tk: Optional[str], config: Dict[str, Any]) -> str:
    """
    解析天地图 tk。优先级：
    1. --tianditu-tk（命令行）；
    2. keys.txt 中的 `tianditu:` 行（推荐）；
    3. 配置文件 tianditu_tk；
    4. 环境变量 TIANDITU_TK。
    """
    if cli_tk and cli_tk.strip():
        return cli_tk.strip()
    v = read_keys_file_all(_key_file_of(config)).get("tianditu", "")
    if v:
        return v
    cfg_val = config.get("tianditu_tk")
    if cfg_val:
        return str(cfg_val).strip()
    return os.environ.get("TIANDITU_TK", "")


def resolve_carto_key(cli_key: Optional[str], config: Dict[str, Any]) -> str:
    """
    解析 CartoDB key。优先级：
    1. --carto-key（命令行）；
    2. keys.txt 中的 `carto:` 行（推荐）；
    3. 配置文件 carto_key；
    4. 环境变量 CARTO_KEY。
    """
    if cli_key and cli_key.strip():
        return cli_key.strip()
    v = read_keys_file_all(_key_file_of(config)).get("carto", "")
    if v:
        return v
    cfg_val = config.get("carto_key")
    if cfg_val:
        return str(cfg_val).strip()
    return os.environ.get("CARTO_KEY", "")


def merge_config(args, config: Dict[str, Any]):
    """
    把命令行参数（argparse.Namespace）与配置文件合并：
    命令行非 None → 配置文件 → 内置默认值。返回合并后的 Namespace（就地修改 args）。

    注意：高德 key / 天地图 tk / CartoDB key 不在此处理，分别由
    resolve_keys / resolve_tianditu_tk / resolve_carto_key 负责（可走 keys.txt）。
    """
    for key, default in DEFAULTS.items():
        cli_val = getattr(args, key, None)
        if cli_val is not None:
            continue  # 命令行优先
        cfg_val = config.get(key)
        if cfg_val is not None:
            setattr(args, key, cfg_val)
        else:
            setattr(args, key, default)
    return args
