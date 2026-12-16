# amap-city-circle

高德地图城市间驾车路径工具：输入城市清单（或单对城市），调用高德「驾车路径规划」接口计算城市间**真实驾车时间、距离、直线距离与绕行系数**，并二次聚合出**城市级可达性指标**（等时圈计数、中心度、可达圈紧密度、辐射力指数、最近邻连接）；输出 CSV（汇总 / 时长·距离·直线距离矩阵 / 指标）、GeoJSON、Shapefile（路径线 + 城市点）、JSON 与天地图底图交互 HTML（WGS-84）。

## 特性

- **两种输入方式**：单对模式（`--origin` / `--destination`，支持城市名或 `lng,lat` 坐标）+ CSV 批量模式（`--dest-file`）
- **CSV 城市对自动生成**：第三列城市无向两两匹配（N(N−1)/2 对），或第一列多起点 × 第二列终点笛卡尔积
- **多 key 轮换 + QPS 退避**：key 失效 / 配额耗尽自动切换；QPS 限流指数退避重试，失败原因全记录
- **断点续跑**：SQLite 响应缓存，按请求语义去重，中断后重跑不重复请求
- **轨迹抽稀**：Douglas-Peucker 抽稀（`--simplify`，单位米），控制轨迹 / HTML / SHP 体积
- **只保留最短路线**：每对城市仅保留驾车时长最短的方案（并列取距离更短者）
- **坐标系规范**：接口返回 GCJ-02 自动转 WGS-84 输出，SHP 附 `.prj` / `.cpg`
- **直线距离 + 绕行系数**：Haversine 大圆距离（地球平均半径 6371008.7714 m）+ 绕行系数 = 驾车距离 / 直线距离
- **CSV 编码自动探测**：utf-8 / gb18030 / big5 / utf-16，Excel 导出的 GBK 文件可直接读
- **轻依赖**：核心仅 Python 标准库（含 `sqlite3`）；SHP 导出走可选 `pyshp`

## 安装

```
git clone https://github.com/Urbankernel/amap-city-circle.git
cd amap-city-circle
```

要求 Python ≥ 3.9。核心**零第三方依赖**（仅标准库）。需要生成 Shapefile 时再装可选依赖：

```
pip install pyshp
# 或一次性装好（requirements.txt 仅含 pyshp）
pip install -r requirements.txt
```

可选：以包形式安装，获得 `city_circle` 命令入口（推荐）：

```
pip install -e .          # 核心
pip install -e ".[shp]"   # 含 Shapefile 支持
```

## 准备工作

1. **高德 Web 服务 key**：到 [高德开放平台](https://lbs.amap.com/) 创建「Web 服务」类型应用取 key。基础 LBS 服务（含驾车路径规划 / 地理编码）月配额 150000 次/月，批量跑务必准备多个。
2. **（可选）天地图 tk**：交互地图默认用天地图底图，免费到 [天地图控制台](https://console.tianditu.gov.cn/) 申请。无 tk 时降级 CartoDB Positron 底图。
3. **（可选）CartoDB key**：无 tk 时用的 CartoDB 底图现也需 key，免费申请 [Carto](https://carto.com/basemaps/apikey/)，无 key 时 CartoDB 瓦片带 "API key required" 水印。

## 配置

所有参数均可通过 **配置文件** 设置，也可用 **命令行参数** 覆盖（命令行 > 配置文件 > 默认值）。

首次使用，复制示例配置并填写：

```
cp configs/example.yaml configs/config.yaml
cp configs/keys.txt.example configs/keys.txt
```

然后编辑 `configs/keys.txt`，填入三类 key（每行一个，`#` 注释，类型前缀可选）：

```
# 高德 key（无前缀，或 amap: 前缀，可多个、可逗号分隔）
你的高德key1
你的高德key2

# 天地图 tk
tianditu: 你的天地图tk

# CartoDB key
carto: 你的cartodbkey
```

**高德 key 的四种设置方式**（推荐方式二，key 不进 git）：

| 方式 | 说明 | 优先级 |
|---|---|---|
| 命令行 `--key` | `--key k1,k2,k3` 逗号分隔多个 | 最高 |
| 外部文件 `key_file` | 配置 `key_file: configs/keys.txt`，每行一个 key（推荐） | 次之 |
| 配置文件 `amap_keys` | 直接内联到 config.yaml | 再次 |
| 环境变量 | `AMAP_KEY` / `AMAP_KEY_1..N` | 最低 |

**天地图 tk / CartoDB key** 同样统一放进 `configs/keys.txt`（推荐），优先级：命令行 `--tianditu-tk` / `--carto-key` > keys.txt 的 `tianditu:` / `carto:` 行 > 配置文件 `tianditu_tk` / `carto_key` > 环境变量 `TIANDITU_TK` / `CARTO_KEY`。

配置文件示例（`configs/example.yaml`）：

```yaml
key_file: configs/keys.txt   # 外部 key 文件（推荐，三类 key 都放这里）
# amap_keys: ["k1", "k2"]   # 或直接内联高德 key
tianditu_tk: ""              # 天地图 tk（也可放 keys.txt 的 tianditu: 行）
carto_key: ""                # CartoDB key（也可放 keys.txt 的 carto: 行）
origin: ""                   # 单对模式起点（城市名或 "lng,lat"）
destination: ""              # 单对模式终点
dest_file: ""                # CSV 批量模式输入文件
encoding: auto               # CSV 编码（auto / gbk / utf-8 / gb18030）
sleep: 1.0                   # 每次请求间隔（秒）
strategy: 10                 # 驾车策略编号（0~20）
extensions: all              # 返回信息量（base / all）
ferry: 0                     # 是否使用轮渡（0 使用 / 1 不使用；跨海城市对走海路设 0）
city: ""                     # geocode city 限定（同名歧义时锁定城市）
workers: 1                   # 批量并发线程数（1 串行）
outdir: output               # 结果根目录；每次运行自动建「时间戳_任务标签」子目录
simplify: 0.0                # 轨迹抽稀（米）
top_k: 5                     # HTML 网络图 top-K
keep_raw: false              # 额外保存每对完整原始 JSON
basemap: tianditu            # HTML 底图（tianditu / cartodb）
skip_shp: false              # 跳过 Shapefile
skip_html: false             # 跳过交互 HTML
cache: cache.db              # SQLite 缓存（断点续跑）
no_cache: false              # 禁用缓存
```

## 用法

本工具提供两种运行方式，参数完全一致：

1. **`city_circle` 命令（推荐）**：`pip install .` 安装后获得，全局可用、写法简洁。
2. **主程序入口**：`python -m amap_city_circle`，无需安装，直接以模块方式运行。

下文示例统一使用 `city_circle` 命令；若未安装，把 `city_circle` 换成 `python -m amap_city_circle` 即可。

### 单对模式

```
# 两个城市名（key 已在 configs/keys.txt 中配置，可省略 --key）
city_circle --origin 上海市 --destination 杭州市

# 或显式传 key / 直接给坐标（lng,lat，GCJ-02），并指定驾车策略
city_circle --origin 上海市 --destination 杭州市 --key 你的key
city_circle --origin "121.4737,31.2304" --destination "120.1551,30.2741" --strategy 10
```

### CSV 批量模式

CSV 表头固定为「起点城市,终点城市,两两匹配城市」，两种生成规则：

- **两两匹配**：第三列填城市，这些城市之间无向两两配对；
- **起点 × 终点**：第三列留空，第一列多起点 × 第二列终点做笛卡尔积。

```
# 两两匹配（第三列 5 城 → 10 对）
city_circle --dest-file examples/city_pairs.example.csv

# 多 key 轮换 + 断点续跑 + 轨迹抽稀（全量推荐写法）
city_circle --dest-file examples/city_pairs.example.csv \
  --key k1,k2,k3 --cache cache.db --simplify 10

# 指定自定义配置文件
city_circle --config configs/config.yaml --dest-file examples/city_pairs.example.csv
```

中断后重跑**同一条命令**，已完成的城市对直接命中缓存，不再重复请求。

### 常用参数

| 参数 | 默认 | 说明 |
|---|---|---|
| `--config` | `configs/config.yaml` | 配置文件路径（YAML） |
| `--key` | 读配置/环境变量 | 高德 key，逗号分隔多个以轮换 |
| `--dest-file` | — | CSV 批量模式输入文件 |
| `--rerun` | 关 | 配合 `--dest-file`：把 CSV 当作「显式对列表」精确重跑（消费 `failed_pairs.csv`） |
| `--encoding` | `auto` | CSV 编码（自动探测 utf-8/gb18030/big5/utf-16，也可显式指定 `gbk`） |
| `--city` | — | 地理编码 city 限定：城市名存在同名歧义时锁定到指定城市 |
| `--sleep` | `1.0` | 每次 API 请求间隔（秒）；并发下总 QPS ≈ workers / sleep，触发限流可调大 |
| `--workers` | `1` | 批量模式并发线程数（`1` = 串行；建议对齐 key 的 QPS 配额） |
| `--cache` | `cache.db` | SQLite 响应缓存路径（断点续跑）；`--no-cache` 关闭 |
| `--simplify` | `0` | 轨迹抽稀容差（米）；全量跑建议 10~20 |
| `--top-k` | `5` | HTML 网络图：每个起点保留时长最短的 K 个终点（`0` = 全连） |
| `--strategy` | `10` | 驾车策略编号（0~20，见 `--help` 对照表） |
| `--extensions` | `all` | 返回信息量（`base` / `all`） |
| `--ferry` | `0` | 是否使用轮渡（`0` 使用 / `1` 不使用；跨海城市对如烟台⇄大连走海路设 `0`） |
| `--outdir` | `output` | 结果输出根目录；每次运行在其下自动创建「时间戳_任务标签」子目录 |
| `--basemap` | `tianditu` | HTML 底图（`tianditu` / `cartodb`） |
| `--keep-raw` | 关 | 批量模式额外保存每对完整原始 JSON |
| `--skip-shp` / `--skip-html` | 关 | 跳过对应产物 |

完整参数与驾车策略对照表见 `city_circle --help`。

## 输出

每次运行都会在 `--outdir`（默认 `output`）下自动创建「时间戳_任务标签」子目录，本次结果全部落入该子目录，多次运行互不覆盖：

- 单对模式：`output/20261215_133243_上海-杭州/`
- CSV 批量模式：`output/20261215_134011_city_pairs/`

### 单对模式（以起点→终点命名）

```
output/20261215_133243_上海-杭州/
├── 上海_to_杭州_driving_route.json   # 完整响应（保留接口全部字段）
├── 上海_to_杭州_driving_route.raw.json  # 原始返回文本（审计对照）
├── geocode_上海.json / geocode_杭州.json # 地理编码响应
├── 上海_to_杭州_route.geojson         # 真实路径（WGS-84）
├── 上海_to_杭州_straight_distance.json # 直线距离（Haversine）
├── 上海_to_杭州_route.shp             # 路径线要素（需 pyshp）
└── 上海_to_杭州_map.html              # 天地图底图交互地图
```

### CSV 批量模式（统一命名）

```
output/20261215_134011_city_pairs/
├── summary.csv              # 汇总表（每对一行）
├── duration_matrix.csv      # 驾车时长矩阵（小时）
├── distance_matrix.csv      # 驾车距离矩阵（km）
├── straight_matrix.csv      # 直线距离矩阵（km）
├── routes.geojson           # 合并路线（线 + 起终点）
├── routes.shp               # 路径线要素（需 pyshp）
├── cities.shp               # 城市点要素（需 pyshp）
├── map.html                 # 交互网络图（按驾车时长渐变着色；含「最近邻连接」「辐射力指数」「城市名」图层）
├── metrics.csv              # 城市级指标（等时圈计数/中心度/紧密度/辐射力/最近邻）
├── metrics.json             # 指标结构化数据（含时长矩阵、最近邻列表）
├── failures.csv             # 失败清单（有失败时生成：geocode 失败城市 + 算路失败对及原因）
├── failed_pairs.csv         # 重跑清单（有算路失败时生成；--dest-file 该文件 --rerun 精确重跑）
└── metrics_error.txt        # 指标计算失败详情（指标异常时生成）
```

字段说明详见 [`docs/OUTPUT_FIELDS.md`](docs/OUTPUT_FIELDS.md)；城市级指标定义详见 [`docs/METRICS.md`](docs/METRICS.md)。

## 目录结构

```
amap-city-circle/
├── src/
│   └── amap_city_circle/          # 主包（按功能拆分）
│       ├── __init__.py            # 包元信息
│       ├── __main__.py            # python -m amap_city_circle 入口
│       ├── cli.py                 # 命令行解析 + 主流程
│       ├── config.py              # YAML 配置解析 + keys.txt + 三级合并
│       ├── constants.py           # 常量（接口地址/策略表/瓦片模板/坐标系）
│       ├── http.py                # HTTP 请求 + QPS 退避重试
│       ├── auth.py                # 多 key 轮换（KeyPool）
│       ├── cache.py               # SQLite 响应缓存（断点续跑）
│       ├── geocode.py             # 地理编码 + 坐标解析
│       ├── csv_input.py           # CSV 编码探测 + 城市对读取
│       ├── route.py               # 驾车路径规划请求
│       ├── crs.py                 # GCJ-02 ↔ WGS-84 坐标转换
│       ├── geo.py                 # Haversine 直线距离
│       ├── simplify.py            # Douglas-Peucker 抽稀 + 轨迹提取
│       ├── utils.py               # 通用工具（文件名清洗 / 落盘 / 数值转换）
│       ├── export_geojson.py      # GeoJSON 构建
│       ├── export_shp.py          # Shapefile 导出（线 + 城市点）
│       ├── export_html.py         # 交互 HTML 导出（天地图底图）
│       ├── static/                # Leaflet 本地资源（HTML 内联，离线可开）
│       │   ├── leaflet.js / leaflet.css
│       │   └── images/            # 图层控件小图标（base64 内联）
│       ├── summary.py             # 汇总/矩阵/top-K/摘要
│       ├── metrics.py             # 城市级指标（等时圈/中心度/紧密度/辐射力/最近邻）
│       └── pipeline.py            # 流程编排（单对 + 批量）
├── configs/
│   ├── example.yaml               # 配置文件示例（复制为 config.yaml）
│   └── keys.txt.example           # key 文件示例（复制为 keys.txt）
├── examples/
│   ├── city_pairs.example.csv        # 两两匹配样例（第三列）
│   └── city_pairs_cross.example.csv  # 起点 × 终点样例
├── pyproject.toml                 # 打包与命令入口定义
├── requirements.txt               # 依赖清单（仅 pyshp，核心零第三方依赖）
├── docs/
│   ├── OUTPUT_FIELDS.md        # 输出文件与字段说明
│   └── METRICS.md              # 城市级指标定义与公式
├── .github/                    # issue / PR 模板
├── LICENSE                     # MIT
├── NOTICE                      # 高德 / 天地图服务与数据许可声明
├── CHANGELOG.md
└── CONTRIBUTING.md
```

## 配额估算

经「预地理编码去重」，地理编码对每个**唯一城市**只请求 1 次，驾车规划对每**对城市**请求 1 次。N 城两两匹配 = N(N−1)/2 对，总请求 = 驾车规划（城市对数）+ 地理编码（唯一城市数）≈ N(N−1)/2 + N。

| 城市数 | 城市对数 | 驾车规划 | 地理编码 | 总请求 |
|---|---|---|---|---|
| 10 | 45 | 45 | 10 | ~55 |
| 50 | 1225 | 1225 | 50 | ~1275 |
| 100 | 4950 | 4950 | 100 | ~5050 |

基础 LBS 服务（驾车路径规划 / 地理编码）月配额 150000 次/月，超出需准备多个 key 轮换。

## 常见问题

- **QPS 报错 / 限流**：调大 `--sleep`（如 `--sleep 2.0`），或补充更多 key 轮换。偶发 QPS 超限已内置指数退避自动重试。
- **未安装 pyshp**：脚本提示「未安装 pyshp，跳过 SHP 导出」，`pip install pyshp` 后重跑即可，不影响 CSV / GeoJSON / HTML 产物。
- **CSV 中文乱码 / 读不进**：脚本默认自动探测编码，若仍异常用 `--encoding gbk`（或 `utf-8`）显式指定。
- **某对城市失败**：批量跑完后会打印「失败清单」列出具体原因；重跑同一条命令（带 `--cache`）会自动补跑失败项，已成功的不重复请求。

## 合规声明

- key / tk / CartoDB key 属个人凭证，请通过 `--key` / 环境变量提供，**不要提交到 git**（`.gitignore` 已排除 `cache.db` / `output/` / `.env`）。
- 驾车路径数据获取与使用须遵守[高德开放平台服务条款](https://lbs.amap.com/)，仅供学习与研究用途，**请勿随仓库或网络再分发**。
- 本工具不绘制、不标注任何需审图的自定义边界；HTML 底图由天地图 / CartoDB 提供。

## License

MIT（见 [LICENSE](LICENSE)）。
