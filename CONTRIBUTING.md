# 贡献指南

感谢你考虑为 amap-city-circle 贡献代码或反馈。请花几分钟阅读本指南，让协作更顺畅。

## 行为准则

请保持尊重、专业、包容的交流氛围。维护者有权移除不友善的互动与内容。

## 我能怎么参与

- **报告 Bug**：使用 [Bug 反馈模板](.github/ISSUE_TEMPLATE/bug_report.yml)，附上环境、复现步骤、期望与实际结果。
- **提功能建议**：使用 [功能建议模板](.github/ISSUE_TEMPLATE/feature_request.yml)，说明动机与期望行为。
- **提交代码**：认领 issue 后按下方流程提交 PR。
- **改进文档**：发现 README / docs 描述与代码不符，欢迎直接提 PR 修正。

## 开发约定

- Python ≥ 3.9，核心仅标准库，新增第三方依赖需充分理由。
- 提交前确认脚本可运行：`python -m amap_city_circle --help`（或 `pip install -e .` 后 `city_circle --help`）。
- 新增参数/功能须同步更新：README、`configs/example.yaml`（若参数可配置）、`docs/OUTPUT_FIELDS.md`（若改字段）、CHANGELOG。
- 涉及地图合规 / key / 坐标系的改动，务必守住红线：key 不落库、输出统一 WGS-84、不绘制需审图边界。

## 首次贡献路径

1. Fork 本仓库并 clone 到本地；
2. 从 `good first issue` 标签挑选任务，先在 issue 下声明认领；
3. 新建分支开发，本地自测通过后提交；
4. 发起 PR，等待维护者评审。

## PR 要求

- 单一职责，小步提交（建议单个 PR 改动不超过 400 行）；
- PR 描述包含：动机、改动摘要、测试方式、关联 issue、风险点；
- 不提交任何高德 key、缓存文件或数据快照（`.gitignore` 已覆盖常见产物）。
