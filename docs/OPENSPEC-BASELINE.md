# OpenSpec 现状基线与验证

基准日期：2026-12-23。范围为独立 ERP 的18个模块；不包括旧 Odoo、Saiflow 外部对接或产品规划中尚未实现能力。

## 规格目录

| 模块 | 版本 | 接口入口 | 行为要求 | 后端测试函数索引 | 主规格 |
|---|---|---:|---:|---:|---|
| CORE | 1.0.0 | 32 | 15 | 18 | [规格](../openspec/specs/core/spec.md) |
| MASTER | 1.0.0 | 22 | 10 | 11 | [规格](../openspec/specs/master/spec.md) |
| STOCK | 1.1.0 | 24 | 11 | 18 | [规格](../openspec/specs/stock/spec.md) |
| PURCHASE | 1.0.0 | 16 | 10 | 13 | [规格](../openspec/specs/purchase/spec.md) |
| TRADE | 1.0.0 | 21 | 11 | 10 | [规格](../openspec/specs/trade/spec.md) |
| SETTLE | 1.0.0 | 18 | 11 | 15 | [规格](../openspec/specs/settle/spec.md) |
| ANALYTICS | 1.0.0 | 3 | 8 | 5 | [规格](../openspec/specs/analytics/spec.md) |
| BOM | 1.0.0 | 12 | 12 | 23 | [规格](../openspec/specs/bom/spec.md) |
| PLAN | 1.2.0 | 10 | 12 | 11 | [规格](../openspec/specs/plan/spec.md) |
| MFG | 1.0.0 | 10 | 10 | 15 | [规格](../openspec/specs/mfg/spec.md) |
| ROUTE | 1.0.0 | 16 | 9 | 7 | [规格](../openspec/specs/route/spec.md) |
| RFQ | 1.0.0 | 14 | 10 | 16 | [规格](../openspec/specs/rfq/spec.md) |
| COST | 1.0.0 | 14 | 12 | 22 | [规格](../openspec/specs/cost/spec.md) |
| BOQ | 1.0.0 | 7 | 10 | 14 | [规格](../openspec/specs/boq/spec.md) |
| PROJECT | 1.1.0 | 11 | 11 | 22 | [规格](../openspec/specs/project/spec.md) |
| QUALITY | 1.0.0 | 14 | 10 | 19 | [规格](../openspec/specs/quality/spec.md) |
| CONNECT | 1.0.0 | 15 | 9 | 30 | [规格](../openspec/specs/connect/spec.md) |
| SUBCON | 1.0.0 | 10 | 11 | 15 | [规格](../openspec/specs/subcon/spec.md) |

[完整源码与测试证据](../openspec/changes/baseline-existing-erp/design.md#evidence)。回溯变更保留为活跃状态：完整后端回归仍受数据库连接问题阻塞，不跳过验证归档。

## 证据与限制

- 回溯变更设计的 Evidence 附录按模块包含完整 API 声明、直接权限、显式幂等包装、输入约束、领域/契约/历史保护定位和已有测试函数索引。API 权限表不是完整业务授权表，业务函数中的附加字段和范围检查仍生效。
- 行为正文是本轮阅读代码恢复的现状规则，测试索引是可追溯证据而非逐要求覆盖率证明。没有独立测试的细节不能声称已经测试通过，后续修改必须增加对应测试。
- 前端组件与浏览器测试源码纳入证据；本轮没有修改界面，Vitest 与构建不替代真实浏览器验收，现有 Playwright 浏览器套件未执行。
- 不运行部署、数据播种或服务器升级，不触碰旧 Odoo/Saiflow 数据库；全后端测试仅使用带保护的专用 aibaba_erp_test 数据库。

## 本轮验证

- OpenSpec 严格校验：18份主规格全部通过，回溯变更通过；共192条行为要求。
- 18模块主规格同步与追溯核对：18份主规格与 delta 的 Purpose、要求及193个场景一致，269个 API 声明与1428处源码/测试行号引用已核对。
- 后端首次完整测试：345通过、1失败；ANALYTICS 测试调用 SETTLE 固定日期辅助函数但未导入对应日期夹具，核销日期早于债项确认日期。只补充测试夹具引用，不改领域日期规则；相关 ANALYTICS/SETTLE 22项测试通过。
- 后端第二次完整测试：345通过、1失败；`test_demo_complete_bilingual_flows_and_replay` 遇到数据库连接意外关闭。后续检查专用测试库连接正常、数据库未重启；样例测试单独重跑3项通过，没有修改代码或加入自动重试。
- 后端第三次完整测试：345通过、1失败、1项依赖弃用警告，耗时901.32秒；`test_dashboard_values_have_source_cutoff_completeness_and_drilldown` 在执行首个查询前连接超时。连接问题尚未解决，不声称完整套件通过，不再盲目重复完整运行；任务3.1和最终整体确认保留未完成，待连接稳定后验证并归档。
- 前端组件测试与构建：25个文件、191项测试通过；TypeScript/Vite 构建通过，有大于500kB的块体积警告。
- 发布脚本测试：32项通过，整理后的本地部署帮助路径及忽略规则已核对。
- Git 候选内容审查：285个文件约3.58MB，已检查本地已知秘密及常见密钥/令牌模式，未发现匹配；空配置默认值、测试夹具常量与真实凭证分开审查。异常驱动输出的本地测试日志已脱敏，日志和秘密目录均被忽略，不进入提交；建议轮换被日志暴露的测试账号凭证。此扫描不代表不存在所有可能秘密。
- 目录整理：按用户后续指示直接删除旧 Odoo，产品 PPT/PDF 移至 docs/product，59份历史输出移至忽略的 temp/frontend-history，保留资料摘要一致；本地部署说明仅保留在忽略的 .secrets。
- 提交边界：只提交独立 ERP、OpenSpec、维护工具和产品资料；临时输出与本地秘密不进入 Git。最终提交号和远端核对结果在交付答复中报告。

### 验证命令

- 仓库根目录：`openspec validate --specs --strict`、`openspec validate baseline-existing-erp --strict`（归档前）、`python -m unittest discover -s deploy -p test_update_erp.py -v`。
- `erp/backend`：`python -m pytest tests -q`；日期夹具修正后的针对性验证为 `python -m pytest tests/test_analytics.py tests/test_settle.py -q`；连接中断后的样例确认使用 `python -m pytest tests/test_demo_seed.py -q`。
- `erp/frontend`：`npm test`、`npm run build`。
- 忽略边界使用 `git check-ignore`，候选与最终暂存清单分别审阅；本地已知秘密扫描仅输出位置与类别，不记录凭证值。
