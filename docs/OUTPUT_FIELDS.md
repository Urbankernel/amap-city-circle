# 输出字段说明

本文档说明 `amap-city-circle` 各输出文件的结构与字段含义。

## 1. CSV 批量模式

### 1.1 `summary.csv`（汇总表，每对一行）

| 字段 | 类型 | 说明 |
|---|---|---|
| `origin` | str | 起点城市名 |
| `destination` | str | 终点城市名 |
| `straight_distance_km` | float | 直线距离（Haversine，WGS-84），km |
| `driving_distance_km` | float | 驾车距离（最短方案），km |
| `driving_duration_hour` | float | 驾车时长（最短方案），小时 |
| `tolls` | float | 过路费，元 |
| `toll_distance_km` | float | 收费路段距离，km |
| `detour_ratio` | float | 绕行系数 = 驾车距离 / 直线距离；直线距离为 0 时为空 |
| `strategy` | str | 驾车策略名（高德返回的中文描述，如「速度最快」） |

> 编码 utf-8-sig，Excel 直接打开不乱码。

### 1.2 矩阵 CSV（三个文件结构相同）

- `duration_matrix.csv` — 驾车时长（小时），行 = 起点、列 = 终点；
- `distance_matrix.csv` — 驾车距离（km）；
- `straight_matrix.csv` — 直线距离（km）。

首行首列为空（表头角），其余为城市名。两两匹配（pairwise）模式下矩阵对称填充，对角线为空。

## 2. GeoJSON（`routes.geojson`）

FeatureCollection，坐标系 WGS-84（`crs.name = "WGS84"`）。要素三类：

- **Point（起点）**：`properties.role = "origin"`，`name` 为城市名；
- **Point（终点）**：`properties.role = "destination"`；
- **LineString（路线）**：每对城市一条，`properties` 含：

| 字段 | 说明 |
|---|---|
| `origin` / `destination` | 起终点城市名 |
| `distance_m` | 驾车距离（米） |
| `duration_s` | 驾车时长（秒） |
| `tolls` | 过路费（元） |
| `toll_distance_m` | 收费路段距离（米） |
| `detour_ratio` | 绕行系数（直线距离为 0 时为 `null`） |
| `strategy` | 驾车策略名（高德返回的中文描述，如「速度最快」） |
| `color` | 渐变着色（绿→黄→红，按时长） |

## 3. Shapefile

### 3.1 `routes.shp`（路径线要素，POLYLINE，WGS-84）

| 字段 | 类型 | 说明 |
|---|---|---|
| `origin` | C(60) | 起点城市名 |
| `dest` | C(60) | 终点城市名 |
| `dist_m` | N(15,0) | 驾车距离（米） |
| `dur_s` | N(15,0) | 驾车时长（秒） |
| `tolls` | N(12,2) | 过路费（元） |
| `toll_m` | N(15,0) | 收费路段距离（米） |
| `detour` | N(12,3) | 绕行系数（`-1` 表示无定义，即直线距离为 0） |
| `strategy` | C(60) | 驾车策略名（高德返回的中文描述，如「速度最快」） |

### 3.2 `cities.shp`（城市点要素，POINT，WGS-84）

| 字段 | 类型 | 说明 |
|---|---|---|
| `name` | C(60) | 城市名 |
| `role` | C(20) | 角色：`起点` / `终点` / `起点/终点` / `两两匹配` |
| `lng` | N(15,6) | 经度（WGS-84） |
| `lat` | N(15,6) | 纬度（WGS-84） |

> SHP 附 `.prj`（WGS-84 坐标定义）与 `.cpg`（UTF-8 编码声明），中文城市名不乱码。

## 4. 单对模式附加产物

| 文件 | 说明 |
|---|---|
| `{起}_to_{终}_driving_route.json` | 接口完整响应（保留全部字段，含 steps/cities/tmcs） |
| `{起}_to_{终}_driving_route.raw.json` | 原始返回文本（审计对照） |
| `geocode_{城市}.json` | 地理编码完整响应 |
| `{起}_to_{终}_route.geojson` | 真实路径（可含多条方案） |
| `{起}_to_{终}_straight_distance.json` | 直线距离信息（含 GCJ-02 与 WGS-84 坐标） |
| `{起}_to_{终}_route.shp` | 路径线要素，字段更全（含 `path_idx`、`lights` 红绿灯数） |
| `{起}_to_{终}_map.html` | 天地图底图交互地图 |

## 5. 交互 HTML

自包含单文件，Leaflet 渲染（Leaflet 库与图层图标已内联，双击即可打开，无需联网加载库文件；**底图/注记瓦片仍需联网**）。底图与注记分离：

- **底图**：天地图矢量（vec）/ 影像（img），需 `--tianditu-tk`；缺省降级 CartoDB 浅色；
- **注记**：天地图矢量注记（cva）/ 影像注记（cia）作为独立叠加图层，可单独开关；
- **路线图层**：按驾车时长渐变着色（绿→黄→红），点选弹窗显示距离 / 时长 / 过路费 / 绕行系数等。

> 批量模式 HTML 受 `--top-k` 影响（每个起点保留时长最短 K 个终点），其余数据产物（CSV / 矩阵 / GeoJSON / SHP）均为全量，不受 `--top-k` 影响。

## 6. 失败清单与重跑清单（批量模式，有失败时生成）

| 文件 | 说明 |
|---|---|
| `failures.csv` | 失败清单（utf-8-sig）。列：`type`（`geocode` 地理编码失败 / `route` 算路失败）、`origin`、`destination`、`reason` |
| `failed_pairs.csv` | 显式重跑清单，仅含算路失败对，表头「起点城市,终点城市」，每行一对；用 `--dest-file 该文件 --rerun` 可精确重跑 |
| `metrics_error.txt` | 城市级指标计算失败时的完整堆栈（正常时不生成） |
