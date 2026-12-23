# Design

## Context

动机见 proposal.md 的 Why。当前独立 ERP 已有18模块、公开跨模块契约、真实 PostgreSQL 测试及前端组件/浏览器案例，但主规格尚无行为基线。运行时存在显式授权范围、字段遮罩、不同入口幂等、冻结快照及可选模块集成，不能用统一泛化规则代替真实约束。

用户同时要求整理旧 Odoo 资料、忽略本地敏感与生成文件，并将独立 ERP 正常提交推送；这些是仓库维护，不是产品行为变化。

## Goals / Non-Goals

**Goals:**

- 以18个现有模块 ID 建立可直接用于后续变更的主规格，保持状态、金额、数量、冻结历史及来源契约的区别。
- 保留接口、权限、模型输入约束、领域算法与已有测试的精确定位，明确源码证据和本轮执行结果的区别。
- 将 OpenSpec 作为后续行为变更的统一入口，保留完整提案、设计、任务和归档记录。
- 资料移动前验证目的地不存在并核对文件摘要；旧 Odoo 按用户后续明确指示删除。继承远端初始提交，避免独立根历史和强推。

**Non-Goals:**

- 不新增、重构或修正任何产品业务行为；不将 PRD、静态原型和未来功能改写为现有 SHALL。
- 不发布服务器，不执行样例导入，不对旧 Odoo 或 Saiflow 数据库进行操作。
- 不声称每一条规格都有独立测试覆盖，也不将组件测试和构建当成浏览器验收。

## Decisions

### 1. 按模块建立主规格

采用18份模块级规格而非单一巨大文件或按早期开发阶段拆分。模块 ID 与 manifest 一致，跨模块规则记在事实所属模块并引用公开契约；这样后续修改可以定位受影响能力，不需要重新解释开发阶段。

### 2. 规则正文与证据分开

规范正文只包含现有行为、SHALL 与 WHEN/THEN 场景。接口清单、直接权限、幂等包装、输入约束、函数定位和已有测试索引集中到本设计的 Evidence 附录；主规格通过验证索引追溯本归档设计。采用此方式而非额外 delta 二级章节，是因为 OpenSpec 归档仅合并规范块，独立证据章节会触发严格校验警告且无法自动携带。

测试名称只说明测试源码存在；本轮完整测试与构建结果写入 docs/OPENSPEC-BASELINE.md。未测试细节保留实现证据及限制，不伪造覆盖率。接口直接权限表不能替代业务内部来源访问、字段权限和状态检查。

### 3. 同步基于实际 delta 清单

使用 status 的 artifactPaths.specs.existingOutputPaths 作为唯一同步集合，确认18项均属于已解析项目根，获取有效 specs instructions 后再创建主规格。初始主规格为空，仅应用 ADDED，保留 Purpose 正文，将操作标题转换为主规格 Requirements。严格校验后归档，不新增运行时迁移。

### 4. 最小整理并保护秘密

用户最初要求将旧 Odoo 移至 temp，后续明确要求直接删除。因此只删除旧 odoo-ref 参考目录，不删除独立 ERP 或其他 temp 资料；部署脚本仍需的本地 notes 先单独保留至被忽略的 erp/.secrets/deployment-notes.txt，脚本仅调整定位，不打印或提交内容。产品 PPT/PDF 移至 docs/product，59份历史浏览器截图及测试输出移至 temp/frontend-history，移动前后核对 SHA-256。

忽略 temp、secret/env 文件、虚拟环境、依赖、构建、缓存、数据库、备份、测试输出和本地工具锁。保留可复现依赖清单、锁文件、业务源码及测试。提交前审查候选文件和敏感内容，只报告文件位置与类别，不输出凭证值。

### 5. 后续开发使用 OpenSpec

在 AGENTS.md 和项目说明中规定：读取主规格，建立独立变更和 delta，完成设计/任务与严格校验，实施针对性测试，验证实际功能后同步主规格和归档。只读调研不改规格；运行时行为改变不能直接修改主规格绕过变更。纯目录维护须说明非行为变化并验证相关路径。

## Risks / Trade-offs

- [回溯规则不能证明完整覆盖率] → 逐一索引接口和现有测试，明确实现证据与执行证据，后续变更补独立测试。
- [可选集成被误写成必选依赖] → manifest 依赖和运行条件集成分开记录，以公开 contracts 与插件组合测试为证据。
- [历史文档包含未来目标] → 只纳入实际代码行为，产品资料继续作为参考而非可执行现状。
- [目录移动破坏部署辅助路径] → 只修改已确认的 notes 定位，运行发布安全测试及路径核对，不连接服务器。
- [秘密或本地状态进入首轮提交] → 忽略规则加候选内容扫描，并核对最终暂存清单与敏感路径。
- [远端已有提交而本地没有历史] → 用非破坏性方式接续 origin/main，正常新增提交和推送；若远端已变化则停止并核实，不强推。

## Migration Plan

本变更没有数据库或运行时迁移。按证据回填、校验、主规格同步、目录整理、回归验证、归档和提交推送的顺序交付。资料移动可通过移回恢复；用户明确授权的旧 Odoo 删除不可当作可回退移动。Git 采用新提交保留原远端历史，不 amend 或强制推送。

完整回归首次结果为345通过、1失败；失败的 ANALYTICS 案例调用 SETTLE 固定日期辅助函数，但没有导入对应的 autouse 日期夹具，导致核销日期早于当前债项确认日期。只补充测试夹具引用，保持领域日期校验不变；相关22项测试随后通过。第二次完整回归为345通过、1失败，双语样例测试遇到数据库连接意外关闭；专用测试库随后检查连接正常且未重启，样例3项单独重跑通过，没有产品代码修改或自动重试。第三次完整回归仍为345通过、1失败，首个 ANALYTICS 测试在查询前连接超时；该外部连接问题尚未解决，保留验证任务未完成，不归档或声称全套通过。提交只保留已完成基线与真实限制，待连接稳定后完成验证和归档。驱动异常输出的本地日志已脱敏且被 Git 忽略，不记录或上传凭证值。

## Evidence

### ANALYTICS
以下为本轮源码核对索引，不是新增运行时要求。测试名称证明已有测试案例及断言，不表示每一条 SHALL 都有独立测试；本轮执行结果统一记录在 `docs/OPENSPEC-BASELINE.md`。未单独测试的细节以源码证据为基线，后续修改必须补充针对性验证。
#### Module contract
- 声明证据：`erp/backend/app/modules/analytics/manifest.py:5`；版本 `1.0.0`；依赖 `{'CORE': '>=1.0,<2.0'}`。
- 模块权限：`analytics.read`。敏感字段权限由 CORE 单独授予。
#### API surface
此表逐一列出声明入口和直接依赖权限；业务函数还可能要求字段权限、来源范围及状态。幂等列仅代表入口是否直接调用平台幂等包装；没有包装的接口不能套用统一幂等承诺。
| 方法 | 路径 | 直接权限 | 幂等包装 | 证据 |
|---|---|---|---|---|
| GET | `/api/v1/analytics/themes` | analytics.read | 否 | `erp/backend/app/modules/analytics/api.py:41` |
| GET | `/api/v1/analytics/overview` | analytics.read | 否 | `erp/backend/app/modules/analytics/api.py:49` |
| GET | `/api/v1/analytics/export` | analytics.read, data.export | 否 | `erp/backend/app/modules/analytics/api.py:54` |

#### Input constraints
以下为 API 请求模型声明的字段范围、长度、精度和枚举索引；仅列显式声明约束，跨字段及状态规则见 Requirements 和领域源码。

#### Source index
服务、算法、公开契约、指标及历史保护的函数定位，供核对状态、精度、范围、跨模块条件和不可变事实。

#### Existing tests
以下逐一列出已有领域/接口案例及断言数量。参数化案例运行数可能大于函数数；读取代码不等同执行通过。
- `test_dashboard_values_have_source_cutoff_completeness_and_drilldown`：`erp/backend/tests/test_analytics.py:15`；显式断言 5 条。
- `test_cash_metrics_separate_currencies_and_payments_do_not_add_cost`：`erp/backend/tests/test_analytics.py:27`；显式断言 3 条。
- `test_warehouse_dashboard_never_exposes_prices_cost_or_cash`：`erp/backend/tests/test_analytics.py:40`；显式断言 3 条。
- `test_sales_dashboard_respects_own_scope`：`erp/backend/tests/test_analytics.py:49`；显式断言 3 条。
- `test_dashboard_export_uses_the_same_authorized_providers`：`erp/backend/tests/test_analytics.py:62`；显式断言 3 条。

#### Frontend evidence
- `erp/frontend/src/Home.test.tsx:1`；组件或浏览器行为案例，浏览器测试是否执行以验证记录为准。
- `erp/frontend/e2e.spec.ts:1`；组件或浏览器行为案例，浏览器测试是否执行以验证记录为准。

### BOM
以下为本轮源码核对索引，不是新增运行时要求。测试名称证明已有测试案例及断言，不表示每一条 SHALL 都有独立测试；本轮执行结果统一记录在 `docs/OPENSPEC-BASELINE.md`。未单独测试的细节以源码证据为基线，后续修改必须补充针对性验证。
#### Module contract
- 声明证据：`erp/backend/app/modules/bom/manifest.py:40`；版本 `1.0.0`；依赖 `{'MASTER': '>=1.0,<2.0'}`。
- 模块权限：`bom.read`, `bom.write`, `bom.publish`。敏感字段权限由 CORE 单独授予。
#### API surface
此表逐一列出声明入口和直接依赖权限；业务函数还可能要求字段权限、来源范围及状态。幂等列仅代表入口是否直接调用平台幂等包装；没有包装的接口不能套用统一幂等承诺。
| 方法 | 路径 | 直接权限 | 幂等包装 | 证据 |
|---|---|---|---|---|
| GET | `/api/v1/bom` | bom.read | 否 | `erp/backend/app/modules/bom/api.py:74` |
| GET | `/api/v1/bom/activity` | analytics.read, bom.read | 否 | `erp/backend/app/modules/bom/api.py:114` |
| GET | `/api/v1/bom/activity/export` | analytics.read, bom.read, data.export | 否 | `erp/backend/app/modules/bom/api.py:120` |
| GET | `/api/v1/bom/where-used` | bom.read | 否 | `erp/backend/app/modules/bom/api.py:129` |
| POST | `/api/v1/bom` | bom.read, bom.write | 是 | `erp/backend/app/modules/bom/api.py:141` |
| GET | `/api/v1/bom/revisions/{ident}` | bom.read | 否 | `erp/backend/app/modules/bom/api.py:146` |
| PUT | `/api/v1/bom/revisions/{ident}` | bom.read, bom.write | 是 | `erp/backend/app/modules/bom/api.py:151` |
| POST | `/api/v1/bom/revisions/{ident}/submit` | bom.read, bom.write | 是 | `erp/backend/app/modules/bom/api.py:157` |
| POST | `/api/v1/bom/revisions/{ident}/derive` | bom.read, bom.write | 是 | `erp/backend/app/modules/bom/api.py:163` |
| POST | `/api/v1/bom/revisions/{ident}/retire` | bom.read, bom.publish | 是 | `erp/backend/app/modules/bom/api.py:169` |
| GET | `/api/v1/bom/revisions/{ident}/expand` | bom.read | 否 | `erp/backend/app/modules/bom/api.py:175` |
| GET | `/api/v1/bom/revisions/{ident}/compare` | bom.read | 否 | `erp/backend/app/modules/bom/api.py:181` |

#### Input constraints
以下为 API 请求模型声明的字段范围、长度、精度和枚举索引；仅列显式声明约束，跨字段及状态规则见 Requirements 和领域源码。
- `LineIn`：key: min_length=1, max_length=60；product_id: gt=0；child_revision_id: gt=0；qty: gt=0, max_digits=20, decimal_places=6；loss_type: Literal['none', 'addition', 'yield']；loss_rate: ge=0, le=1, max_digits=8, decimal_places=6；fixed_qty: ge=0, max_digits=20, decimal_places=6；`erp/backend/app/modules/bom/api.py:23`。
- `RevisionIn`：base_qty: gt=0, max_digits=20, decimal_places=6；uom_id: gt=0；note: max_length=2000；lines: max_length=500；`erp/backend/app/modules/bom/api.py:43`。
- `CreateIn`：code: min_length=1, max_length=60；product_id: gt=0；`erp/backend/app/modules/bom/api.py:50`。
- `UpdateIn`：version: ge=1；`erp/backend/app/modules/bom/api.py:55`。
- `VersionIn`：version: ge=1；`erp/backend/app/modules/bom/api.py:59`。
- `ActionIn`：reason: min_length=1, max_length=1000；`erp/backend/app/modules/bom/api.py:63`。
- `ActivityIn`：q: max_length=100；bom_id: gt=0；revision_id: gt=0；other_id: gt=0；status: Literal['', 'draft', 'pending', 'published', 'inactive', 'rejected']；location_id: gt=0；qty: ge=0, max_digits=20, decimal_places=6；batches: ge=1, le=1000000；offset: ge=0；activity_offset: ge=0；production_offset: ge=0；risk_offset: ge=0；`erp/backend/app/modules/bom/api.py:90`。

#### Source index
服务、算法、公开契约、指标及历史保护的函数定位，供核对状态、精度、范围、跨模块条件和不可变事实。
- `erp/backend/app/modules/bom/contracts.py`：`technical_snapshot` (`erp/backend/app/modules/bom/contracts.py:10`)，`material_requirements` (`erp/backend/app/modules/bom/contracts.py:27`)，`create_import_draft` (`erp/backend/app/modules/bom/contracts.py:31`)，`validate_import_draft` (`erp/backend/app/modules/bom/contracts.py:38`)，`imported_draft` (`erp/backend/app/modules/bom/contracts.py:44`)。
- `erp/backend/app/modules/bom/dashboard.py`：`metrics` (`erp/backend/app/modules/bom/dashboard.py:23`)，`revision_row` (`erp/backend/app/modules/bom/dashboard.py:34`)，`simulate` (`erp/backend/app/modules/bom/dashboard.py:40`)，`mrp` (`erp/backend/app/modules/bom/dashboard.py:68`)，`collect` (`erp/backend/app/modules/bom/dashboard.py:80`)，`export_rows` (`erp/backend/app/modules/bom/dashboard.py:151`)。
- `erp/backend/app/modules/bom/engine.py`：`validate_tree` (`erp/backend/app/modules/bom/engine.py:10`)，`explode` (`erp/backend/app/modules/bom/engine.py:31`)。
- `erp/backend/app/modules/bom/manifest.py`：`protect_history` (`erp/backend/app/modules/bom/manifest.py:8`)。
- `erp/backend/app/modules/bom/service.py`：`material_snapshot` (`erp/backend/app/modules/bom/service.py:19`)，`revision_doc` (`erp/backend/app/modules/bom/service.py:26`)，`lines_for` (`erp/backend/app/modules/bom/service.py:32`)，`revision_out` (`erp/backend/app/modules/bom/service.py:36`)，`build_tree` (`erp/backend/app/modules/bom/service.py:51`)，`save_revision` (`erp/backend/app/modules/bom/service.py:73`)，`create_bom` (`erp/backend/app/modules/bom/service.py:94`)，`update_revision` (`erp/backend/app/modules/bom/service.py:107`)，`submit_revision` (`erp/backend/app/modules/bom/service.py:113`)，`approve_revision` (`erp/backend/app/modules/bom/service.py:132`)，`reject_revision` (`erp/backend/app/modules/bom/service.py:149`)，`derive_revision` (`erp/backend/app/modules/bom/service.py:155`)，`retire_revision` (`erp/backend/app/modules/bom/service.py:178`)，`expansion` (`erp/backend/app/modules/bom/service.py:188`)，`comparison` (`erp/backend/app/modules/bom/service.py:201`)，`attachment_owner` (`erp/backend/app/modules/bom/service.py:213`)。

#### Existing tests
以下逐一列出已有领域/接口案例及断言数量。参数化案例运行数可能大于函数数；读取代码不等同执行通过。
- `test_bom_activity_snapshot_counts_simulation_comparison_and_export`：`erp/backend/tests/test_bom.py:28`；显式断言 12 条。
- `test_bom_activity_cost_permissions_and_period_do_not_change_current_state`：`erp/backend/tests/test_bom.py:52`；显式断言 4 条。
- `test_bom_activity_mrp_matching_freshness_and_locked_production`：`erp/backend/tests/test_bom.py:67`；显式断言 7 条。
- `test_bom_activity_own_scope_excludes_versions_activity_and_comparisons`：`erp/backend/tests/test_bom.py:90`；显式断言 1 条。
- `test_bom_create_publish_and_exact_base_quantity`：`erp/backend/tests/test_bom.py:106`；显式断言 4 条。
- `test_bom_loss_models_and_explicit_batch_assumption`：`erp/backend/tests/test_bom.py:117`；显式断言 3 条。
- `test_bom_multilevel_reuse_and_frozen_child_versions`：`erp/backend/tests/test_bom.py:127`；显式断言 3 条。
- `test_bom_published_history_and_stable_line_comparison`：`erp/backend/tests/test_bom.py:143`；显式断言 3 条。
- `test_bom_historical_labels_and_missing_cost_stay_explicit`：`erp/backend/tests/test_bom.py:158`；显式断言 3 条。
- `test_bom_permissions_scopes_and_cost_masking`：`erp/backend/tests/test_bom.py:168`；显式断言 5 条。
- `test_bom_self_reference_cycle_and_invalid_child_are_rejected`：`erp/backend/tests/test_bom.py:189`；显式断言 0 条。
- `test_bom_invalid_quantities_never_persist`：`erp/backend/tests/test_bom.py:201`；显式断言 1 条。
- `test_bom_empty_draft_and_duplicate_keys`：`erp/backend/tests/test_bom.py:208`；显式断言 0 条。
- `test_bom_idempotency_and_optimistic_concurrency`：`erp/backend/tests/test_bom.py:217`；显式断言 1 条。
- `test_bom_parallel_revision_numbers_are_unique`：`erp/backend/tests/test_bom.py:229`；显式断言 1 条。
- `test_bom_independent_approval_revalidates_and_locks_attachments`：`erp/backend/tests/test_bom.py:251`；显式断言 2 条。
- `test_bom_json_null_draft_remains_editable_and_not_where_used`：`erp/backend/tests/test_bom.py:270`；显式断言 1 条。
- `test_bom_database_rejects_published_history_mutation`：`erp/backend/tests/test_bom.py:286`；显式断言 1 条。
- `test_bom_zero_cost_is_complete_and_base_unit_conversion_is_exact`：`erp/backend/tests/test_bom.py:297`；显式断言 2 条。
- `test_bom_base_does_not_depend_on_business_plugins`：`erp/backend/tests/test_bom.py:306`；显式断言 3 条。
- `test_bom_depth_limit_includes_leaf_materials`：`erp/backend/tests/test_bom_engine.py:15`；显式断言 0 条。
- `test_bom_cost_total_retains_all_six_decimal_places`：`erp/backend/tests/test_bom_engine.py:24`；显式断言 1 条。
- `test_bom_node_limit_counts_reused_and_leaf_nodes`：`erp/backend/tests/test_bom_engine.py:34`；显式断言 0 条。

#### Frontend evidence
- `erp/frontend/src/Bom.test.tsx:1`；组件或浏览器行为案例，浏览器测试是否执行以验证记录为准。
- `erp/frontend/bom.e2e.spec.ts:1`；组件或浏览器行为案例，浏览器测试是否执行以验证记录为准。

### BOQ
以下为本轮源码核对索引，不是新增运行时要求。测试名称证明已有测试案例及断言，不表示每一条 SHALL 都有独立测试；本轮执行结果统一记录在 `docs/OPENSPEC-BASELINE.md`。未单独测试的细节以源码证据为基线，后续修改必须补充针对性验证。
#### Module contract
- 声明证据：`erp/backend/app/modules/boq/manifest.py:39`；版本 `1.0.0`；依赖 `{'MASTER': '>=1.0,<2.0'}`。
- 模块权限：`boq.read`, `boq.write`, `boq.approve`。敏感字段权限由 CORE 单独授予。
#### API surface
此表逐一列出声明入口和直接依赖权限；业务函数还可能要求字段权限、来源范围及状态。幂等列仅代表入口是否直接调用平台幂等包装；没有包装的接口不能套用统一幂等承诺。
| 方法 | 路径 | 直接权限 | 幂等包装 | 证据 |
|---|---|---|---|---|
| GET | `/api/v1/boq` | boq.read | 否 | `erp/backend/app/modules/boq/api.py:70` |
| POST | `/api/v1/boq` | boq.read, boq.write, field.cost | 是 | `erp/backend/app/modules/boq/api.py:84` |
| GET | `/api/v1/boq/revisions/{ident}` | boq.read | 否 | `erp/backend/app/modules/boq/api.py:89` |
| PUT | `/api/v1/boq/revisions/{ident}` | boq.read, boq.write, field.cost | 是 | `erp/backend/app/modules/boq/api.py:94` |
| POST | `/api/v1/boq/revisions/{ident}/submit` | boq.read, boq.write, field.cost | 是 | `erp/backend/app/modules/boq/api.py:100` |
| POST | `/api/v1/boq/revisions/{ident}/derive` | boq.read, boq.write, field.cost | 是 | `erp/backend/app/modules/boq/api.py:106` |
| GET | `/api/v1/boq/revisions/{ident}/compare` | boq.read | 否 | `erp/backend/app/modules/boq/api.py:112` |

#### Input constraints
以下为 API 请求模型声明的字段范围、长度、精度和枚举索引；仅列显式声明约束，跨字段及状态规则见 Requirements 和领域源码。
- `LineIn`：key: min_length=1, max_length=60, pattern='\\S'；parent_key: min_length=1, max_length=60, pattern='\\S'；kind: Literal['group', 'item']；name: min_length=1, max_length=200, pattern='\\S'；spec: max_length=2000；uom_id: gt=0；qty: ge=0, max_digits=20, decimal_places=6；budget_unit_price: ge=0, max_digits=20, decimal_places=6；contract_unit_price: ge=0, max_digits=20, decimal_places=6；estimate_unit_price: ge=0, max_digits=20, decimal_places=6；`erp/backend/app/modules/boq/api.py:21`。
- `ScopeIn`：title: min_length=1, max_length=200, pattern='\\S'；note: max_length=2000；lines: min_length=1, max_length=500；`erp/backend/app/modules/boq/api.py:43`。
- `CreateIn`：code: min_length=1, max_length=60, pattern='\\S'；project_ref: min_length=1, max_length=120, pattern='\\S'；direction: Literal['expense', 'income']；currency_code: min_length=3, max_length=3；tax_basis: Literal['exclusive', 'inclusive']；`erp/backend/app/modules/boq/api.py:49`。
- `UpdateIn`：version: ge=1；`erp/backend/app/modules/boq/api.py:57`。
- `VersionIn`：version: ge=1；`erp/backend/app/modules/boq/api.py:61`。
- `ReasonIn`：reason: min_length=1, max_length=1000, pattern='\\S'；`erp/backend/app/modules/boq/api.py:65`。

#### Source index
服务、算法、公开契约、指标及历史保护的函数定位，供核对状态、精度、范围、跨模块条件和不可变事实。
- `erp/backend/app/modules/boq/contracts.py`：`create_import_draft` (`erp/backend/app/modules/boq/contracts.py:12`)，`validate_import_draft` (`erp/backend/app/modules/boq/contracts.py:19`)，`imported_draft` (`erp/backend/app/modules/boq/contracts.py:25`)，`published_snapshot` (`erp/backend/app/modules/boq/contracts.py:33`)，`reserve_scope` (`erp/backend/app/modules/boq/contracts.py:41`)。
- `erp/backend/app/modules/boq/engine.py`：`validate` (`erp/backend/app/modules/boq/engine.py:11`)，`amounts` (`erp/backend/app/modules/boq/engine.py:28`)，`summarize` (`erp/backend/app/modules/boq/engine.py:41`)，`compare` (`erp/backend/app/modules/boq/engine.py:56`)，`check_reduction` (`erp/backend/app/modules/boq/engine.py:64`)。
- `erp/backend/app/modules/boq/manifest.py`：`protect_history` (`erp/backend/app/modules/boq/manifest.py:8`)，`protect_scope_use` (`erp/backend/app/modules/boq/manifest.py:32`)。
- `erp/backend/app/modules/boq/service.py`：`revision_doc` (`erp/backend/app/modules/boq/service.py:20`)，`locked_revision` (`erp/backend/app/modules/boq/service.py:26`)，`revision_out` (`erp/backend/app/modules/boq/service.py:35`)，`save_scope` (`erp/backend/app/modules/boq/service.py:52`)，`create` (`erp/backend/app/modules/boq/service.py:69`)，`update` (`erp/backend/app/modules/boq/service.py:83`)，`check_baseline` (`erp/backend/app/modules/boq/service.py:89`)，`check_obligations` (`erp/backend/app/modules/boq/service.py:94`)，`submit` (`erp/backend/app/modules/boq/service.py:105`)，`approve` (`erp/backend/app/modules/boq/service.py:128`)，`reject` (`erp/backend/app/modules/boq/service.py:146`)，`derive` (`erp/backend/app/modules/boq/service.py:155`)，`comparison` (`erp/backend/app/modules/boq/service.py:172`)，`attachment_owner` (`erp/backend/app/modules/boq/service.py:182`)。

#### Existing tests
以下逐一列出已有领域/接口案例及断言数量。参数化案例运行数可能大于函数数；读取代码不等同执行通过。
- `test_boq_direction_scope_and_three_price_bases_remain_separate`：`erp/backend/tests/test_boq.py:27`；显式断言 7 条。
- `test_boq_published_baseline_and_stable_line_revision_comparison`：`erp/backend/tests/test_boq.py:38`；显式断言 6 条。
- `test_boq_idempotency_stale_version_and_invalid_scope`：`erp/backend/tests/test_boq.py:57`；显式断言 1 条。
- `test_boq_item_shape_and_currency_are_validated`：`erp/backend/tests/test_boq.py:75`；显式断言 0 条。
- `test_boq_read_permissions_and_prices_are_enforced`：`erp/backend/tests/test_boq.py:85`；显式断言 2 条。
- `test_boq_price_only_comparison_does_not_disclose_masked_changes`：`erp/backend/tests/test_boq.py:95`；显式断言 3 条。
- `test_boq_published_scope_has_database_history_guard`：`erp/backend/tests/test_boq.py:110`；显式断言 1 条。
- `test_boq_pending_changes_recheck_effective_baseline_at_decision`：`erp/backend/tests/test_boq.py:120`；显式断言 3 条。
- `test_boq_separates_budget_contract_estimate_and_mixed_unit_quantities`：`erp/backend/tests/test_boq_engine.py:14`；显式断言 5 条。
- `test_boq_group_amounts_roll_up_without_counting_groups_as_work`：`erp/backend/tests/test_boq_engine.py:24`；显式断言 3 条。
- `test_boq_rejects_ambiguous_or_cyclic_scope`：`erp/backend/tests/test_boq_engine.py:40`；显式断言 0 条。
- `test_boq_revision_comparison_preserves_identity_and_distinguishes_replacements`：`erp/backend/tests/test_boq_engine.py:46`；显式断言 5 条。
- `test_boq_reduction_cannot_discard_signed_or_recognized_scope`：`erp/backend/tests/test_boq_engine.py:57`；显式断言 0 条。
- `test_boq_zero_price_is_known_and_missing_price_is_not_zero`：`erp/backend/tests/test_boq_engine.py:69`；显式断言 3 条。

#### Frontend evidence
- `erp/frontend/src/Boq.test.tsx:1`；组件或浏览器行为案例，浏览器测试是否执行以验证记录为准。

### CONNECT
以下为本轮源码核对索引，不是新增运行时要求。测试名称证明已有测试案例及断言，不表示每一条 SHALL 都有独立测试；本轮执行结果统一记录在 `docs/OPENSPEC-BASELINE.md`。未单独测试的细节以源码证据为基线，后续修改必须补充针对性验证。
#### Module contract
- 声明证据：`erp/backend/app/modules/connect/manifest.py:25`；版本 `1.0.0`；依赖 `{'CORE': '>=1.0,<2.0'}`。
- 模块权限：`connect.read`, `connect.manage`, `connect.receive`, `connect.payload`, `connect.transform`。敏感字段权限由 CORE 单独授予。
#### API surface
此表逐一列出声明入口和直接依赖权限；业务函数还可能要求字段权限、来源范围及状态。幂等列仅代表入口是否直接调用平台幂等包装；没有包装的接口不能套用统一幂等承诺。
| 方法 | 路径 | 直接权限 | 幂等包装 | 证据 |
|---|---|---|---|---|
| POST | `/api/v1/connect/inbox/{ident}/mapping` | connect.read, connect.payload, connect.transform | 是 | `erp/backend/app/modules/connect/api.py:87` |
| POST | `/api/v1/connect/inbox/{ident}/validate` | connect.read, connect.payload, connect.transform | 是 | `erp/backend/app/modules/connect/api.py:93` |
| POST | `/api/v1/connect/inbox/{ident}/import` | connect.read, connect.payload, connect.transform | 是 | `erp/backend/app/modules/connect/api.py:99` |
| GET | `/api/v1/connect/sources` | connect.read | 否 | `erp/backend/app/modules/connect/api.py:105` |
| POST | `/api/v1/connect/sources` | connect.read, connect.manage | 是 | `erp/backend/app/modules/connect/api.py:114` |
| POST | `/api/v1/connect/sources/{ident}/pause` | connect.read, connect.manage | 是 | `erp/backend/app/modules/connect/api.py:119` |
| POST | `/api/v1/connect/sources/{ident}/resume` | connect.read, connect.manage | 是 | `erp/backend/app/modules/connect/api.py:125` |
| POST | `/api/v1/connect/sources/{ident}/receive` | connect.read, connect.receive | 否 | `erp/backend/app/modules/connect/api.py:131` |
| GET | `/api/v1/connect/inbox` | connect.read | 否 | `erp/backend/app/modules/connect/api.py:137` |
| GET | `/api/v1/connect/stats` | connect.read | 否 | `erp/backend/app/modules/connect/api.py:151` |
| GET | `/api/v1/connect/inbox/{ident}/versions` | connect.read | 否 | `erp/backend/app/modules/connect/api.py:166` |
| GET | `/api/v1/connect/inbox/{ident}/conflicts` | connect.read | 否 | `erp/backend/app/modules/connect/api.py:174` |
| GET | `/api/v1/connect/inbox/{ident}/conflicts/{conflict_id}/payload` | connect.read, connect.payload | 否 | `erp/backend/app/modules/connect/api.py:183` |
| GET | `/api/v1/connect/inbox/{ident}` | connect.read | 否 | `erp/backend/app/modules/connect/api.py:193` |
| GET | `/api/v1/connect/inbox/{ident}/payload` | connect.read, connect.payload | 否 | `erp/backend/app/modules/connect/api.py:198` |

#### Input constraints
以下为 API 请求模型声明的字段范围、长度、精度和枚举索引；仅列显式声明约束，跨字段及状态规则见 Requirements 和领域源码。
- `SourceIn`：code: min_length=1, max_length=60, pattern='\\S'；name: min_length=1, max_length=200, pattern='\\S'；source_system: min_length=1, max_length=100, pattern='\\S'；source_org_id: min_length=1, max_length=100, pattern='\\S'；reason: min_length=1, max_length=2000, pattern='\\S'；`erp/backend/app/modules/connect/api.py:23`。
- `ReviewIn`：version: ge=1；reason: min_length=1, max_length=2000, pattern='\\S'；`erp/backend/app/modules/connect/api.py:31`。
- `MessageIn`：source_system: min_length=1, max_length=100, pattern='\\S'；source_org_id: min_length=1, max_length=100, pattern='\\S'；source_document_id: min_length=1, max_length=200, pattern='\\S'；source_revision: min_length=1, max_length=100, pattern='\\S'；document_sequence: gt=0, le=2147483647；document_type: min_length=1, max_length=60, pattern='\\S'；event_type: Literal['create', 'update', 'withdraw', 'delete']；schema_version: Literal['1.0']；changed_at: min_length=1, max_length=60；event_id: min_length=1, max_length=200, pattern='\\S'；trace_id: min_length=1, max_length=200, pattern='\\S'；lines: max_length=1000；attachment_refs: max_length=200；`erp/backend/app/modules/connect/api.py:36`。
- `MappingLineIn`：source_line_id: min_length=1, max_length=200；`erp/backend/app/modules/connect/api.py:66`。
- `MappingIn`：target: Literal['bom', 'boq']；lines: min_length=1, max_length=1000；`erp/backend/app/modules/connect/api.py:71`。
- `VersionIn`：version: ge=1；`erp/backend/app/modules/connect/api.py:82`。

#### Source index
服务、算法、公开契约、指标及历史保护的函数定位，供核对状态、精度、范围、跨模块条件和不可变事实。
- `erp/backend/app/modules/connect/engine.py`：`payload_hash` (`erp/backend/app/modules/connect/engine.py:7`)，`map_document` (`erp/backend/app/modules/connect/engine.py:26`)。
- `erp/backend/app/modules/connect/manifest.py`：`protect_history` (`erp/backend/app/modules/connect/manifest.py:8`)。
- `erp/backend/app/modules/connect/service.py`：`source_doc` (`erp/backend/app/modules/connect/service.py:18`)，`source_out` (`erp/backend/app/modules/connect/service.py:28`)，`create_source` (`erp/backend/app/modules/connect/service.py:32`)，`pause_source` (`erp/backend/app/modules/connect/service.py:40`)，`inbox_doc` (`erp/backend/app/modules/connect/service.py:49`)，`inbox_out` (`erp/backend/app/modules/connect/service.py:56`)，`payload_out` (`erp/backend/app/modules/connect/service.py:65`)，`acknowledge` (`erp/backend/app/modules/connect/service.py:71`)，`record_conflict` (`erp/backend/app/modules/connect/service.py:77`)，`transform_preflight` (`erp/backend/app/modules/connect/service.py:88`)，`transform_doc` (`erp/backend/app/modules/connect/service.py:94`)，`save_mapping` (`erp/backend/app/modules/connect/service.py:107`)，`require_target` (`erp/backend/app/modules/connect/service.py:128`)，`target_preflight` (`erp/backend/app/modules/connect/service.py:136`)，`validate_mapping` (`erp/backend/app/modules/connect/service.py:149`)，`import_document` (`erp/backend/app/modules/connect/service.py:177`)，`receive` (`erp/backend/app/modules/connect/service.py:198`)。

#### Existing tests
以下逐一列出已有领域/接口案例及断言数量。参数化案例运行数可能大于函数数；读取代码不等同执行通过。
- `test_connect_receipt_is_durable_and_transport_replay_preserves_exact_payload`：`erp/backend/tests/test_connect.py:32`；显式断言 5 条。
- `test_connect_same_revision_content_conflict_is_retained_without_overwriting_source`：`erp/backend/tests/test_connect.py:49`；显式断言 4 条。
- `test_connect_sequence_order_not_machine_time_controls_late_versions`：`erp/backend/tests/test_connect.py:63`；显式断言 3 条。
- `test_connect_withdrawal_is_retained_as_evidence_not_a_business_delete`：`erp/backend/tests/test_connect.py:77`；显式断言 3 条。
- `test_connect_source_binding_pause_and_versions_are_authoritative`：`erp/backend/tests/test_connect.py:89`；显式断言 3 条。
- `test_connect_sensitive_payload_and_receive_permissions_are_separate`：`erp/backend/tests/test_connect.py:101`；显式断言 1 条。
- `test_connect_own_source_scope_cannot_be_bypassed_by_replay`：`erp/backend/tests/test_connect.py:118`；显式断言 1 条。
- `test_connect_concurrent_duplicate_delivery_creates_one_persistent_receipt`：`erp/backend/tests/test_connect.py:135`；显式断言 2 条。
- `test_connect_invalid_messages_never_receive_a_success_ack`：`erp/backend/tests/test_connect.py:150`；显式断言 1 条。
- `test_connect_commit_failure_never_returns_a_successful_receipt`：`erp/backend/tests/test_connect.py:156`；显式断言 2 条。
- `test_connect_mapping_validation_and_import_create_one_real_bom_draft`：`erp/backend/tests/test_connect.py:180`；显式断言 8 条。
- `test_connect_invalid_target_mapping_retains_localized_error_paths_and_no_business_draft`：`erp/backend/tests/test_connect.py:205`；显式断言 2 条。
- `test_connect_blocked_source_evidence_cannot_generate_business_drafts`：`erp/backend/tests/test_connect.py:216`；显式断言 0 条。
- `test_connect_mapping_requires_sensitive_payload_scope_and_explicit_transform_permission`：`erp/backend/tests/test_connect.py:232`；显式断言 0 条。
- `test_connect_boq_mapping_preserves_hierarchy_and_exact_costs_without_publishing`：`erp/backend/tests/test_connect.py:246`；显式断言 7 条。
- `test_connect_conflict_investigation_keeps_metadata_separate_from_sensitive_attempts`：`erp/backend/tests/test_connect.py:275`；显式断言 3 条。
- `test_connect_ordered_version_history_and_statistics_preserve_original_evidence`：`erp/backend/tests/test_connect.py:300`；显式断言 5 条。
- `test_connect_cached_transform_rechecks_revoked_target_permission`：`erp/backend/tests/test_connect.py:319`；显式断言 0 条。
- `test_connect_cached_import_rechecks_current_target_scope`：`erp/backend/tests/test_connect.py:347`；显式断言 0 条。
- `test_connect_boq_parent_mapping_rejects_structured_identity_without_server_error`：`erp/backend/tests/test_connect.py:378`；显式断言 3 条。
- `test_connect_persistent_source_snapshot_is_sql_immutable`：`erp/backend/tests/test_connect.py:392`；显式断言 0 条。
- `test_connect_hash_is_canonical_and_ignores_transport_ids`：`erp/backend/tests/test_connect_engine.py:16`；显式断言 2 条。
- `test_connect_hash_preserves_exact_decimal_content_and_source_identity`：`erp/backend/tests/test_connect_engine.py:25`；显式断言 2 条。
- `test_connect_hash_preserves_line_order_and_does_not_mutate_input`：`erp/backend/tests/test_connect_engine.py:35`；显式断言 2 条。
- `test_connect_hash_rejects_approximate_numbers`：`erp/backend/tests/test_connect_engine.py:45`；显式断言 1 条。
- `test_connect_hash_limits_document_size_and_nesting`：`erp/backend/tests/test_connect_engine.py:53`；显式断言 2 条。
- `test_connect_mapping_preserves_exact_values_and_source_evidence`：`erp/backend/tests/test_connect_engine.py:72`；显式断言 2 条。
- `test_connect_mapping_identifies_missing_source_field`：`erp/backend/tests/test_connect_engine.py:80`；显式断言 2 条。
- `test_connect_mapping_requires_one_mapping_for_every_unique_source_line`：`erp/backend/tests/test_connect_engine.py:90`；显式断言 1 条。
- `test_connect_mapping_rejects_ambiguous_or_executable_rules`：`erp/backend/tests/test_connect_engine.py:106`；显式断言 1 条。

#### Frontend evidence
- `erp/frontend/src/Connect.test.tsx:1`；组件或浏览器行为案例，浏览器测试是否执行以验证记录为准。
- `erp/frontend/connect.e2e.spec.ts:1`；组件或浏览器行为案例，浏览器测试是否执行以验证记录为准。

### CORE
以下为本轮源码核对索引，不是新增运行时要求。测试名称证明已有测试案例及断言，不表示每一条 SHALL 都有独立测试；本轮执行结果统一记录在 `docs/OPENSPEC-BASELINE.md`。未单独测试的细节以源码证据为基线，后续修改必须补充针对性验证。
#### Module contract
- 声明证据：`erp/backend/app/modules/core/manifest.py:38`；版本 `1.0.0`；依赖 `{}`。
- 模块权限：`system.admin`, `system.audit`, `system.ops`, `data.export`, `attachment.download`, `field.cost`, `field.margin`, `field.quote`, `field.sales_price`, `field.payment`。敏感字段权限由 CORE 单独授予。
#### API surface
此表逐一列出声明入口和直接依赖权限；业务函数还可能要求字段权限、来源范围及状态。幂等列仅代表入口是否直接调用平台幂等包装；没有包装的接口不能套用统一幂等承诺。
| 方法 | 路径 | 直接权限 | 幂等包装 | 证据 |
|---|---|---|---|---|
| POST | `/api/v1/auth/login` | 入口内部检查/开放入口，见源码 | 否 | `erp/backend/app/modules/core/api.py:68` |
| POST | `/api/v1/auth/logout` | 入口内部检查/开放入口，见源码 | 否 | `erp/backend/app/modules/core/api.py:97` |
| GET | `/api/v1/auth/me` | authed | 否 | `erp/backend/app/modules/core/api.py:108` |
| POST | `/api/v1/auth/password` | authed | 否 | `erp/backend/app/modules/core/api.py:118` |
| PATCH | `/api/v1/auth/preferences` | authed | 否 | `erp/backend/app/modules/core/api.py:135` |
| GET | `/api/v1/core/users` | system.admin | 否 | `erp/backend/app/modules/core/api.py:191` |
| POST | `/api/v1/core/users` | system.admin | 是 | `erp/backend/app/modules/core/api.py:203` |
| PATCH | `/api/v1/core/users/{user_id}` | system.admin | 否 | `erp/backend/app/modules/core/api.py:225` |
| POST | `/api/v1/core/users/{user_id}/reset-password` | system.admin | 否 | `erp/backend/app/modules/core/api.py:255` |
| GET | `/api/v1/core/departments` | authed | 否 | `erp/backend/app/modules/core/api.py:283` |
| POST | `/api/v1/core/departments` | system.admin | 否 | `erp/backend/app/modules/core/api.py:289` |
| PUT | `/api/v1/core/departments/{dept_id}` | system.admin | 否 | `erp/backend/app/modules/core/api.py:298` |
| GET | `/api/v1/core/permissions` | system.admin | 否 | `erp/backend/app/modules/core/api.py:315` |
| GET | `/api/v1/core/roles` | system.admin | 否 | `erp/backend/app/modules/core/api.py:321` |
| POST | `/api/v1/core/roles` | system.admin | 否 | `erp/backend/app/modules/core/api.py:351` |
| PUT | `/api/v1/core/roles/{role_id}` | system.admin | 否 | `erp/backend/app/modules/core/api.py:363` |
| GET | `/api/v1/core/approvals` | authed | 否 | `erp/backend/app/modules/core/api.py:398` |
| GET | `/api/v1/core/approvals/{request_id}` | authed | 否 | `erp/backend/app/modules/core/api.py:414` |
| POST | `/api/v1/core/approvals/{request_id}/decide` | authed | 是 | `erp/backend/app/modules/core/api.py:430` |
| GET | `/api/v1/core/approval-policies` | system.admin | 否 | `erp/backend/app/modules/core/api.py:435` |
| PUT | `/api/v1/core/approval-policies/{doc_type}` | system.admin | 否 | `erp/backend/app/modules/core/api.py:459` |
| GET | `/api/v1/core/audit` | system.audit | 否 | `erp/backend/app/modules/core/api.py:484` |
| GET | `/api/v1/core/attachments` | authed | 否 | `erp/backend/app/modules/core/api.py:520` |
| POST | `/api/v1/core/attachments` | authed | 否 | `erp/backend/app/modules/core/api.py:528` |
| GET | `/api/v1/core/attachments/{attachment_id}/download` | attachment.download | 否 | `erp/backend/app/modules/core/api.py:556` |
| DELETE | `/api/v1/core/attachments/{attachment_id}` | authed | 否 | `erp/backend/app/modules/core/api.py:567` |
| GET | `/api/v1/core/settings` | system.admin | 否 | `erp/backend/app/modules/core/api.py:578` |
| PUT | `/api/v1/core/settings` | system.admin | 否 | `erp/backend/app/modules/core/api.py:588` |
| GET | `/api/v1/core/modules` | system.admin | 否 | `erp/backend/app/modules/core/api.py:617` |
| GET | `/api/v1/core/ops/health` | system.ops | 否 | `erp/backend/app/modules/core/api.py:626` |
| POST | `/api/v1/core/ops/events/{event_id}/replay` | system.ops | 否 | `erp/backend/app/modules/core/api.py:639` |
| GET | `/api/v1/health` | 入口内部检查/开放入口，见源码 | 否 | `erp/backend/app/modules/core/api.py:650` |

#### Input constraints
以下为 API 请求模型声明的字段范围、长度、精度和枚举索引；仅列显式声明约束，跨字段及状态规则见 Requirements 和领域源码。
- `LoginIn`：login: min_length=1, max_length=60；password: min_length=1, max_length=200；`erp/backend/app/modules/core/api.py:62`。
- `PasswordIn`：new_password: max_length=200；`erp/backend/app/modules/core/api.py:112`。
- `PreferencesIn`：language: pattern='^(zh|en|th)$'；theme: pattern='^(light|dark)$'；`erp/backend/app/modules/core/api.py:129`。
- `UserIn`：login: pattern='^[A-Za-z0-9._-]{3,40}$'；name: min_length=1, max_length=120；email: max_length=160；role_ids: min_length=1；reason: min_length=1, max_length=500；`erp/backend/app/modules/core/api.py:146`。
- `UserPatch`：name: min_length=1, max_length=120；reason: min_length=1, max_length=500；`erp/backend/app/modules/core/api.py:158`。
- `ReasonIn`：reason: min_length=1, max_length=500；`erp/backend/app/modules/core/api.py:250`。
- `DepartmentIn`：code: pattern='^[A-Za-z0-9._-]{2,40}$'；name: min_length=1, max_length=120；`erp/backend/app/modules/core/api.py:268`。
- `RoleIn`：code: pattern='^[a-z0-9_]{2,60}$'；scope: pattern='^(own|department|all)$'；reason: min_length=1, max_length=500；`erp/backend/app/modules/core/api.py:326`。
- `DecisionIn`：decision: pattern='^(approved|rejected)$'；reason: max_length=1000；`erp/backend/app/modules/core/api.py:423`。
- `LevelIn`：min_amount: pattern='^\\d+(\\.\\d+)?$'；`erp/backend/app/modules/core/api.py:445`。
- `PolicyIn`：reason: min_length=1, max_length=500；`erp/backend/app/modules/core/api.py:450`。
- `SettingsIn`：reason: min_length=1, max_length=500；`erp/backend/app/modules/core/api.py:582`。

#### Source index
服务、算法、公开契约、指标及历史保护的函数定位，供核对状态、精度、范围、跨模块条件和不可变事实。
- `erp/backend/app/modules/core/manifest.py`：`bootstrap_admin` (`erp/backend/app/modules/core/manifest.py:18`)。
- `erp/backend/app/kernel/context.py`：`Principal` (`erp/backend/app/kernel/context.py:18`)，`Ctx` (`erp/backend/app/kernel/context.py:37`)，`check_version` (`erp/backend/app/kernel/context.py:87`)，`scoped` (`erp/backend/app/kernel/context.py:93`)，`check_scope` (`erp/backend/app/kernel/context.py:104`)，`mask` (`erp/backend/app/kernel/context.py:117`)。
- `erp/backend/app/kernel/http.py`：`load_principal` (`erp/backend/app/kernel/http.py:18`)，`user_usable` (`erp/backend/app/kernel/http.py:29`)，`_principal` (`erp/backend/app/kernel/http.py:33`)，`get_ctx` (`erp/backend/app/kernel/http.py:44`)，`need` (`erp/backend/app/kernel/http.py:66`)，`authed` (`erp/backend/app/kernel/http.py:73`)。
- `erp/backend/app/kernel/approvals.py`：`_handler` (`erp/backend/app/kernel/approvals.py:13`)，`submit` (`erp/backend/app/kernel/approvals.py:20`)，`cancel_pending` (`erp/backend/app/kernel/approvals.py:36`)，`decide` (`erp/backend/app/kernel/approvals.py:45`)。
- `erp/backend/app/kernel/events.py`：`process_events` (`erp/backend/app/kernel/events.py:17`)，`wake` (`erp/backend/app/kernel/events.py:55`)，`run_dispatcher` (`erp/backend/app/kernel/events.py:59`)。
- `erp/backend/app/kernel/services.py`：`audit` (`erp/backend/app/kernel/services.py:12`)，`next_number` (`erp/backend/app/kernel/services.py:18`)，`emit` (`erp/backend/app/kernel/services.py:27`)，`get_setting` (`erp/backend/app/kernel/services.py:47`)，`all_settings` (`erp/backend/app/kernel/services.py:52`)。
- `erp/backend/app/kernel/plugin.py`：`PluginError` (`erp/backend/app/kernel/plugin.py:15`)，`PermissionDef` (`erp/backend/app/kernel/plugin.py:20`)，`AppDef` (`erp/backend/app/kernel/plugin.py:27`)，`ApprovalHandler` (`erp/backend/app/kernel/plugin.py:38`)，`Metric` (`erp/backend/app/kernel/plugin.py:48`)，`DashboardProvider` (`erp/backend/app/kernel/plugin.py:61`)，`Manifest` (`erp/backend/app/kernel/plugin.py:69`)，`_ver` (`erp/backend/app/kernel/plugin.py:88`)，`satisfies` (`erp/backend/app/kernel/plugin.py:92`)，`create_tables` (`erp/backend/app/kernel/plugin.py:108`)，`grant_roles` (`erp/backend/app/kernel/plugin.py:115`)，`Registry` (`erp/backend/app/kernel/plugin.py:125`)。
- `erp/backend/app/kernel/csvio.py`：`safe_cell` (`erp/backend/app/kernel/csvio.py:12`)，`csv_response` (`erp/backend/app/kernel/csvio.py:17`)，`read_csv` (`erp/backend/app/kernel/csvio.py:27`)。
- `erp/backend/app/kernel/query.py`：`paginate` (`erp/backend/app/kernel/query.py:4`)，`like` (`erp/backend/app/kernel/query.py:10`)。

#### Existing tests
以下逐一列出已有领域/接口案例及断言数量。参数化案例运行数可能大于函数数；读取代码不等同执行通过。
- `test_login_and_me`：`erp/backend/tests/test_core.py:6`；显式断言 5 条。
- `test_plugin_install_refreshes_only_sysadmin_and_audits_once`：`erp/backend/tests/test_core.py:17`；显式断言 8 条。
- `test_sysadmin_role_cannot_lose_full_access`：`erp/backend/tests/test_core.py:48`；显式断言 2 条。
- `test_new_accounts_and_company_default_to_chinese`：`erp/backend/tests/test_core.py:71`；显式断言 2 条。
- `test_unauthenticated_and_csrf`：`erp/backend/tests/test_core.py:76`；显式断言 2 条。
- `test_wrong_password_is_generic`：`erp/backend/tests/test_core.py:83`；显式断言 1 条。
- `test_price_tolerance_setting_rejects_invalid_numbers`：`erp/backend/tests/test_core.py:91`；显式断言 0 条。
- `test_version_spec`：`erp/backend/tests/test_core.py:95`；显式断言 2 条。
- `test_missing_dependency_blocks`：`erp/backend/tests/test_core.py:109`；显式断言 0 条。
- `test_incompatible_version_blocks`：`erp/backend/tests/test_core.py:115`；显式断言 0 条。
- `test_dependency_cycle_blocks`：`erp/backend/tests/test_core.py:121`；显式断言 0 条。
- `test_standard_compositions_have_exact_dependencies_and_no_implicit_plugins`：`erp/backend/tests/test_plugins.py:11`；显式断言 5 条。
- `test_modules_use_only_public_cross_module_contracts`：`erp/backend/tests/test_plugins.py:24`；显式断言 1 条。
- `test_additive_manufacturing_upgrade_supports_previous_module_metadata_and_optional_runtime`：`erp/backend/tests/test_plugins.py:48`；显式断言 7 条。
- `test_schema_reset_refuses_non_test_database`：`erp/backend/tests/test_database_guard.py:6`；显式断言 0 条。
- `test_demo_database_guard`：`erp/backend/tests/test_demo_seed.py:18`；显式断言 0 条。
- `test_demo_complete_bilingual_flows_and_replay`：`erp/backend/tests/test_demo_seed.py:28`；显式断言 16 条。
- `test_demo_changed_checkpoint_payload_is_rejected`：`erp/backend/tests/test_demo_seed.py:59`；显式断言 0 条。

#### Frontend evidence
- `erp/frontend/src/Core.test.tsx:1`；组件或浏览器行为案例，浏览器测试是否执行以验证记录为准。
- `erp/frontend/src/Auth.test.tsx:1`；组件或浏览器行为案例，浏览器测试是否执行以验证记录为准。
- `erp/frontend/src/api.test.ts:1`；组件或浏览器行为案例，浏览器测试是否执行以验证记录为准。
- `erp/frontend/e2e.spec.ts:1`；组件或浏览器行为案例，浏览器测试是否执行以验证记录为准。

### COST
以下为本轮源码核对索引，不是新增运行时要求。测试名称证明已有测试案例及断言，不表示每一条 SHALL 都有独立测试；本轮执行结果统一记录在 `docs/OPENSPEC-BASELINE.md`。未单独测试的细节以源码证据为基线，后续修改必须补充针对性验证。
#### Module contract
- 声明证据：`erp/backend/app/modules/cost/manifest.py:30`；版本 `1.0.0`；依赖 `{'MASTER': '>=1.0,<2.0'}`。
- 模块权限：`cost.read`, `cost.write`, `cost.approve`。敏感字段权限由 CORE 单独授予。
#### API surface
此表逐一列出声明入口和直接依赖权限；业务函数还可能要求字段权限、来源范围及状态。幂等列仅代表入口是否直接调用平台幂等包装；没有包装的接口不能套用统一幂等承诺。
| 方法 | 路径 | 直接权限 | 幂等包装 | 证据 |
|---|---|---|---|---|
| GET | `/api/v1/cost/objects` | cost.read, field.cost | 否 | `erp/backend/app/modules/cost/api.py:134` |
| POST | `/api/v1/cost/objects` | cost.read, cost.write, field.cost | 是 | `erp/backend/app/modules/cost/api.py:143` |
| POST | `/api/v1/cost/from-bom` | cost.read, cost.write, field.cost, bom.read | 是 | `erp/backend/app/modules/cost/api.py:148` |
| GET | `/api/v1/cost/objects/{ident}` | cost.read, field.cost | 否 | `erp/backend/app/modules/cost/api.py:155` |
| POST | `/api/v1/cost/objects/{ident}/snapshots` | cost.read, cost.write, field.cost | 否 | `erp/backend/app/modules/cost/api.py:165` |
| GET | `/api/v1/cost/snapshots/{ident}` | cost.read, field.cost | 否 | `erp/backend/app/modules/cost/api.py:170` |
| POST | `/api/v1/cost/snapshots/{ident}/submit` | cost.read, cost.write, field.cost | 是 | `erp/backend/app/modules/cost/api.py:175` |
| POST | `/api/v1/cost/objects/{ident}/facts` | cost.read, cost.write, field.cost | 否 | `erp/backend/app/modules/cost/api.py:181` |
| POST | `/api/v1/cost/facts/{ident}/reverse` | cost.read, cost.write, field.cost | 是 | `erp/backend/app/modules/cost/api.py:186` |
| POST | `/api/v1/cost/facts/{ident}/allocate` | cost.read, cost.write, field.cost | 是 | `erp/backend/app/modules/cost/api.py:192` |
| POST | `/api/v1/cost/objects/{ident}/forecasts` | cost.read, cost.write, field.cost | 否 | `erp/backend/app/modules/cost/api.py:198` |
| POST | `/api/v1/cost/objects/{ident}/import-manufacturing` | cost.read, cost.write, field.cost, mfg.read | 否 | `erp/backend/app/modules/cost/api.py:203` |
| POST | `/api/v1/cost/objects/{ident}/import-labor` | cost.read, cost.write, field.cost, route.read | 否 | `erp/backend/app/modules/cost/api.py:208` |
| POST | `/api/v1/cost/objects/{ident}/import-subcontract` | cost.read, cost.write, field.cost, subcon.read | 是 | `erp/backend/app/modules/cost/api.py:213` |

#### Input constraints
以下为 API 请求模型声明的字段范围、长度、精度和枚举索引；仅列显式声明约束，跨字段及状态规则见 Requirements 和领域源码。
- `VersionIn`：version: ge=1；`erp/backend/app/modules/cost/api.py:23`。
- `ReasonIn`：reason: min_length=1, max_length=1000, pattern='\\S'；`erp/backend/app/modules/cost/api.py:27`。
- `ScopeLine`：key: min_length=1, max_length=60, pattern='\\S'；name: min_length=1, max_length=200, pattern='\\S'；qty: gt=0, max_digits=20, decimal_places=6；product_id: gt=0；`erp/backend/app/modules/cost/api.py:31`。
- `ObjectIn`：code: min_length=1, max_length=60, pattern='\\S'；title: min_length=1, max_length=200, pattern='\\S'；lines: min_length=1, max_length=200；`erp/backend/app/modules/cost/api.py:39`。
- `BomIn`：code: min_length=1, max_length=60, pattern='\\S'；title: min_length=1, max_length=200, pattern='\\S'；revision_id: gt=0；route_revision_id: gt=0；qty: gt=0, max_digits=20, decimal_places=6；batches: ge=1, le=1000000；reason: min_length=1, max_length=1000, pattern='\\S'；`erp/backend/app/modules/cost/api.py:45`。
- `Tier`：min_qty: ge=0, max_digits=20, decimal_places=6；unit_price: ge=0, max_digits=20, decimal_places=6；`erp/backend/app/modules/cost/api.py:55`。
- `PriceLine`：key: min_length=1, max_length=60；unit_price: ge=0, max_digits=20, decimal_places=6；currency_code: min_length=3, max_length=3；exchange_rate: gt=0, max_digits=20, decimal_places=10；tax_id: gt=0；loss_percent: ge=0, le=1000, decimal_places=6；fixed_fee: ge=0, max_digits=20, decimal_places=6；tiers: max_length=50；price_source: min_length=1, max_length=160；price_version: max_length=60；`erp/backend/app/modules/cost/api.py:60`。
- `SnapshotIn`：kind: Literal['estimate', 'budget', 'change']；direction: Literal['increase', 'decrease']；lines: min_length=1, max_length=200；`erp/backend/app/modules/cost/api.py:75`。
- `FactIn`：key: min_length=1, max_length=60；source_key: min_length=1, max_length=120, pattern='\\S'；kind: Literal['accrual', 'adjustment', 'expense']；qty: ge=0, max_digits=20, decimal_places=6；amount: max_digits=20, decimal_places=6；adjusts_id: gt=0；`erp/backend/app/modules/cost/api.py:81`。
- `Remaining`：key: min_length=1, max_length=60；source_key: min_length=1, max_length=160；kind: Literal['committed', 'acquired', 'uncommitted']；qty: gt=0, max_digits=20, decimal_places=6；amount: ge=0, max_digits=20, decimal_places=6；`erp/backend/app/modules/cost/api.py:90`。
- `ForecastIn`：remaining: max_length=600；`erp/backend/app/modules/cost/api.py:98`。
- `Driver`：key: min_length=1, max_length=60；weight: gt=0, max_digits=20, decimal_places=6；`erp/backend/app/modules/cost/api.py:102`。
- `AllocationIn`：method: Literal['quantity', 'value', 'hours', 'manual']；drivers: min_length=1, max_length=200；`erp/backend/app/modules/cost/api.py:107`。
- `MaterialMapping`：material_id: gt=0；key: min_length=1, max_length=60；`erp/backend/app/modules/cost/api.py:112`。
- `ManufacturingIn`：order_id: gt=0；mappings: min_length=1, max_length=200；`erp/backend/app/modules/cost/api.py:117`。
- `LaborIn`：order_id: gt=0；key: min_length=1, max_length=60；`erp/backend/app/modules/cost/api.py:122`。
- `SubcontractIn`：task_id: gt=0；processing_key: min_length=1, max_length=60；mappings: min_length=1, max_length=200；`erp/backend/app/modules/cost/api.py:127`。

#### Source index
服务、算法、公开契约、指标及历史保护的函数定位，供核对状态、精度、范围、跨模块条件和不可变事实。
- `erp/backend/app/modules/cost/engine.py`：`estimate` (`erp/backend/app/modules/cost/engine.py:9`)，`forecast` (`erp/backend/app/modules/cost/engine.py:32`)。
- `erp/backend/app/modules/cost/manifest.py`：`protect_history` (`erp/backend/app/modules/cost/manifest.py:8`)。
- `erp/backend/app/modules/cost/service.py`：`lock` (`erp/backend/app/modules/cost/service.py:19`)，`unique` (`erp/backend/app/modules/cost/service.py:23`)，`object_doc` (`erp/backend/app/modules/cost/service.py:28`)，`writing` (`erp/backend/app/modules/cost/service.py:34`)，`object_summary` (`erp/backend/app/modules/cost/service.py:42`)，`fact_out` (`erp/backend/app/modules/cost/service.py:46`)，`snapshot_out` (`erp/backend/app/modules/cost/service.py:51`)，`forecast_out` (`erp/backend/app/modules/cost/service.py:55`)，`facts` (`erp/backend/app/modules/cost/service.py:59`)，`snapshots` (`erp/backend/app/modules/cost/service.py:63`)，`budgets` (`erp/backend/app/modules/cost/service.py:67`)，`object_out` (`erp/backend/app/modules/cost/service.py:73`)，`create` (`erp/backend/app/modules/cost/service.py:88`)，`from_bom` (`erp/backend/app/modules/cost/service.py:103`)，`save_snapshot` (`erp/backend/app/modules/cost/service.py:151`)，`snapshot_doc` (`erp/backend/app/modules/cost/service.py:193`)，`submit` (`erp/backend/app/modules/cost/service.py:199`)，`approve` (`erp/backend/app/modules/cost/service.py:218`)，`reject` (`erp/backend/app/modules/cost/service.py:231`)，`fact_doc` (`erp/backend/app/modules/cost/service.py:236`)，`scope_key` (`erp/backend/app/modules/cost/service.py:242`)，`save_fact` (`erp/backend/app/modules/cost/service.py:247`)，`reverse` (`erp/backend/app/modules/cost/service.py:274`)，`allocate` (`erp/backend/app/modules/cost/service.py:291`)，`save_forecast` (`erp/backend/app/modules/cost/service.py:319`)，`import_manufacturing` (`erp/backend/app/modules/cost/service.py:338`)，`import_labor` (`erp/backend/app/modules/cost/service.py:375`)，`subcontract_source` (`erp/backend/app/modules/cost/service.py:407`)，`import_subcontract` (`erp/backend/app/modules/cost/service.py:414`)。

#### Existing tests
以下逐一列出已有领域/接口案例及断言数量。参数化案例运行数可能大于函数数；读取代码不等同执行通过。
- `test_cost_snapshots_preserve_original_budget_and_approved_changes`：`erp/backend/tests/test_cost.py:28`；显式断言 3 条。
- `test_cost_actuals_are_append_only_idempotent_and_adjust_only_differences`：`erp/backend/tests/test_cost.py:42`；显式断言 3 条。
- `test_cost_forecast_freezes_exclusive_remaining_scope_and_missing_data`：`erp/backend/tests/test_cost.py:61`；显式断言 4 条。
- `test_cost_permissions_scope_stale_versions_and_sensitive_amounts`：`erp/backend/tests/test_cost.py:79`；显式断言 1 条。
- `test_cost_quote_estimate_preserves_unknown_price_and_exact_foreign_basis`：`erp/backend/tests/test_cost.py:94`；显式断言 1 条。
- `test_cost_allocation_drivers_leave_no_lost_fee_and_reject_duplicate_recipients`：`erp/backend/tests/test_cost.py:102`；显式断言 3 条。
- `test_cost_mfg_import_counts_net_issues_not_completion_capitalization`：`erp/backend/tests/test_cost.py:115`；显式断言 2 条。
- `test_cost_budget_decrease_preserves_original_and_cannot_make_budget_negative`：`erp/backend/tests/test_cost.py:133`；显式断言 2 条。
- `test_cost_fee_rounding_never_creates_negative_allocation_and_allows_full_reversal`：`erp/backend/tests/test_cost.py:147`；显式断言 3 条。
- `test_cost_approval_link_resolves_snapshot_to_its_actual_object`：`erp/backend/tests/test_cost.py:166`；显式断言 3 条。
- `test_cost_labor_import_applies_signed_reversals_and_minutes_once`：`erp/backend/tests/test_cost.py:178`；显式断言 4 条。
- `test_cost_bom_order_estimate_freezes_losses_prices_and_source_version`：`erp/backend/tests/test_cost.py:200`；显式断言 6 条。
- `test_cost_bom_estimate_includes_frozen_routing_setup_per_batch`：`erp/backend/tests/test_cost.py:222`；显式断言 4 条。
- `test_cost_pending_decreases_recheck_budget_at_approval`：`erp/backend/tests/test_cost.py:246`；显式断言 2 条。
- `test_estimate_freezes_quantity_tiers_losses_fixed_fees_and_tax_basis`：`erp/backend/tests/test_cost_engine.py:8`；显式断言 3 条。
- `test_missing_estimate_price_or_tax_never_becomes_zero`：`erp/backend/tests/test_cost_engine.py:17`；显式断言 2 条。
- `test_forecast_partitions_actual_commitment_acquired_and_uncommitted`：`erp/backend/tests/test_cost_engine.py:25`；显式断言 2 条。
- `test_forecast_rejects_double_coverage_and_duplicate_source_buckets`：`erp/backend/tests/test_cost_engine.py:35`；显式断言 0 条。
- `test_forecast_missing_scope_or_rate_is_partial_not_final`：`erp/backend/tests/test_cost_engine.py:45`；显式断言 2 条。
- `test_forecast_preserves_signed_returns_and_price_adjustments_without_recounting_quantity`：`erp/backend/tests/test_cost_engine.py:53`；显式断言 1 条。
- `test_estimate_rejects_amounts_beyond_supported_precision`：`erp/backend/tests/test_cost_engine.py:61`；显式断言 0 条。
- `test_forecast_without_execution_is_only_an_estimate`：`erp/backend/tests/test_cost_engine.py:68`；显式断言 1 条。

#### Frontend evidence
- `erp/frontend/src/Cost.test.tsx:1`；组件或浏览器行为案例，浏览器测试是否执行以验证记录为准。

### MASTER
以下为本轮源码核对索引，不是新增运行时要求。测试名称证明已有测试案例及断言，不表示每一条 SHALL 都有独立测试；本轮执行结果统一记录在 `docs/OPENSPEC-BASELINE.md`。未单独测试的细节以源码证据为基线，后续修改必须补充针对性验证。
#### Module contract
- 声明证据：`erp/backend/app/modules/master/manifest.py:37`；版本 `1.0.0`；依赖 `{'CORE': '>=1.0,<2.0'}`。
- 模块权限：`master.read`, `master.write`。敏感字段权限由 CORE 单独授予。
#### API surface
此表逐一列出声明入口和直接依赖权限；业务函数还可能要求字段权限、来源范围及状态。幂等列仅代表入口是否直接调用平台幂等包装；没有包装的接口不能套用统一幂等承诺。
| 方法 | 路径 | 直接权限 | 幂等包装 | 证据 |
|---|---|---|---|---|
| GET | `/api/v1/master/currencies` | authed | 否 | `erp/backend/app/modules/master/api.py:38` |
| PUT | `/api/v1/master/currencies/{code}` | master.write | 否 | `erp/backend/app/modules/master/api.py:43` |
| GET | `/api/v1/master/uoms` | authed | 否 | `erp/backend/app/modules/master/api.py:73` |
| POST | `/api/v1/master/uoms` | master.write | 否 | `erp/backend/app/modules/master/api.py:80` |
| PUT | `/api/v1/master/uoms/{uom_id}` | master.write | 否 | `erp/backend/app/modules/master/api.py:90` |
| GET | `/api/v1/master/taxes` | authed | 否 | `erp/backend/app/modules/master/api.py:116` |
| POST | `/api/v1/master/taxes` | master.write | 否 | `erp/backend/app/modules/master/api.py:121` |
| PUT | `/api/v1/master/taxes/{tax_id}` | master.write | 否 | `erp/backend/app/modules/master/api.py:130` |
| GET | `/api/v1/master/partners` | master.read | 否 | `erp/backend/app/modules/master/api.py:199` |
| GET | `/api/v1/master/partners/export` | master.read, data.export | 否 | `erp/backend/app/modules/master/api.py:213` |
| GET | `/api/v1/master/partners/{partner_id}` | master.read | 否 | `erp/backend/app/modules/master/api.py:221` |
| POST | `/api/v1/master/partners` | master.write | 是 | `erp/backend/app/modules/master/api.py:226` |
| PUT | `/api/v1/master/partners/{partner_id}` | master.write | 否 | `erp/backend/app/modules/master/api.py:242` |
| GET | `/api/v1/master/products` | master.read | 否 | `erp/backend/app/modules/master/api.py:305` |
| GET | `/api/v1/master/products/export` | master.read, data.export | 否 | `erp/backend/app/modules/master/api.py:320` |
| GET | `/api/v1/master/products/{product_id}` | master.read | 否 | `erp/backend/app/modules/master/api.py:332` |
| POST | `/api/v1/master/products` | master.write | 是 | `erp/backend/app/modules/master/api.py:337` |
| PUT | `/api/v1/master/products/{product_id}` | master.write | 否 | `erp/backend/app/modules/master/api.py:354` |
| POST | `/api/v1/master/products/{product_id}/codes` | master.write | 否 | `erp/backend/app/modules/master/api.py:372` |
| DELETE | `/api/v1/master/products/{product_id}/codes/{code_id}` | master.write | 否 | `erp/backend/app/modules/master/api.py:383` |
| POST | `/api/v1/master/import/{kind}/preview` | master.write | 否 | `erp/backend/app/modules/master/api.py:499` |
| POST | `/api/v1/master/import/{kind}/commit` | master.write | 是 | `erp/backend/app/modules/master/api.py:505` |

#### Input constraints
以下为 API 请求模型声明的字段范围、长度、精度和枚举索引；仅列显式声明约束，跨字段及状态规则见 Requirements 和领域源码。
- `CurrencyIn`：decimals: ge=0, le=4；`erp/backend/app/modules/master/api.py:31`。
- `UomIn`：code: min_length=1, max_length=20；factor: gt=0；decimals: ge=0, le=6；`erp/backend/app/modules/master/api.py:58`。
- `TaxIn`：code: min_length=1, max_length=20；rate: ge=0, le=100；scope: Literal['sale', 'purchase', 'both']；`erp/backend/app/modules/master/api.py:102`。
- `ContactIn`：name: min_length=1, max_length=120；title: max_length=80；phone: max_length=60；email: max_length=160；`erp/backend/app/modules/master/api.py:142`。
- `PartnerIn`：code: max_length=40；name: min_length=1, max_length=200；tax_id: max_length=40；phone: max_length=60；email: max_length=160；country: max_length=2；payment_terms_days: ge=0, le=365；credit_limit: ge=0；bank_name: max_length=120；bank_account: max_length=60；bank_account_name: max_length=160；contacts: max_length=50；`erp/backend/app/modules/master/api.py:149`。
- `ProductIn`：code: min_length=1, max_length=60；name: min_length=1, max_length=200；spec: max_length=400；kind: Literal['raw', 'part', 'semi', 'finished', 'auxiliary', 'service']；procurement: Literal['buy', 'make', 'subcontract']；tracking: Literal['none', 'lot']；barcode: max_length=60；min_qty: ge=0；max_qty: ge=0；multiple_qty: gt=0；lead_time_days: ge=0, le=3650；`erp/backend/app/modules/master/api.py:254`。
- `CodeIn`：code: min_length=1, max_length=80；description: max_length=200；`erp/backend/app/modules/master/api.py:365`。
- `ImportIn`：csv: max_length=5000000；`erp/backend/app/modules/master/api.py:394`。

#### Source index
服务、算法、公开契约、指标及历史保护的函数定位，供核对状态、精度、范围、跨模块条件和不可变事实。
- `erp/backend/app/modules/master/contracts.py`：`product_snapshot` (`erp/backend/app/modules/master/contracts.py:12`)，`partner_snapshot` (`erp/backend/app/modules/master/contracts.py:27`)，`partner_names` (`erp/backend/app/modules/master/contracts.py:39`)，`product_labels` (`erp/backend/app/modules/master/contracts.py:44`)，`stock_targets` (`erp/backend/app/modules/master/contracts.py:52`)，`uom_snapshot` (`erp/backend/app/modules/master/contracts.py:58`)，`currency_decimals` (`erp/backend/app/modules/master/contracts.py:68`)，`round_amount` (`erp/backend/app/modules/master/contracts.py:75`)，`round_qty` (`erp/backend/app/modules/master/contracts.py:79`)，`convert_qty` (`erp/backend/app/modules/master/contracts.py:83`)，`tax_rate` (`erp/backend/app/modules/master/contracts.py:94`)。
- `erp/backend/app/modules/master/manifest.py`：`seed_reference` (`erp/backend/app/modules/master/manifest.py:23`)。

#### Existing tests
以下逐一列出已有领域/接口案例及断言数量。参数化案例运行数可能大于函数数；读取代码不等同执行通过。
- `test_reference_seeded`：`erp/backend/tests/test_master.py:26`；显式断言 2 条。
- `test_sensitive_fields_masked_and_guarded`：`erp/backend/tests/test_master.py:31`；显式断言 6 条。
- `test_version_conflict_and_idempotency`：`erp/backend/tests/test_master.py:46`；显式断言 3 条。
- `test_partner_requires_role_and_masks_bank`：`erp/backend/tests/test_master.py:58`；显式断言 3 条。
- `test_import_is_all_or_nothing`：`erp/backend/tests/test_master.py:66`；显式断言 4 条。
- `test_import_rejects_malformed_csv`：`erp/backend/tests/test_master.py:84`；显式断言 1 条。
- `test_csv_row_limit_never_silently_truncates`：`erp/backend/tests/test_master.py:90`；显式断言 2 条。
- `test_import_products_enforces_creation_rules`：`erp/backend/tests/test_master.py:105`；显式断言 2 条。
- `test_import_partners_enforces_payment_term_limit`：`erp/backend/tests/test_master.py:114`；显式断言 2 条。
- `test_export_escapes_formulas`：`erp/backend/tests/test_master.py:122`；显式断言 1 条。
- `test_uom_conversion_contract`：`erp/backend/tests/test_master.py:128`；显式断言 2 条。

#### Frontend evidence
- `erp/frontend/src/Master.test.tsx:1`；组件或浏览器行为案例，浏览器测试是否执行以验证记录为准。
- `erp/frontend/src/Imports.test.tsx:1`；组件或浏览器行为案例，浏览器测试是否执行以验证记录为准。
- `erp/frontend/e2e.spec.ts:1`；组件或浏览器行为案例，浏览器测试是否执行以验证记录为准。

### MFG
以下为本轮源码核对索引，不是新增运行时要求。测试名称证明已有测试案例及断言，不表示每一条 SHALL 都有独立测试；本轮执行结果统一记录在 `docs/OPENSPEC-BASELINE.md`。未单独测试的细节以源码证据为基线，后续修改必须补充针对性验证。
#### Module contract
- 声明证据：`erp/backend/app/modules/mfg/manifest.py:24`；版本 `1.0.0`；依赖 `{'BOM': '>=1.0,<2.0', 'STOCK': '>=1.0,<2.0'}`。
- 模块权限：`mfg.read`, `mfg.write`, `mfg.execute`。敏感字段权限由 CORE 单独授予。
#### API surface
此表逐一列出声明入口和直接依赖权限；业务函数还可能要求字段权限、来源范围及状态。幂等列仅代表入口是否直接调用平台幂等包装；没有包装的接口不能套用统一幂等承诺。
| 方法 | 路径 | 直接权限 | 幂等包装 | 证据 |
|---|---|---|---|---|
| GET | `/api/v1/mfg/orders` | mfg.read | 否 | `erp/backend/app/modules/mfg/api.py:63` |
| GET | `/api/v1/mfg/orders/{ident}` | mfg.read | 否 | `erp/backend/app/modules/mfg/api.py:74` |
| POST | `/api/v1/mfg/orders` | mfg.write, bom.read | 是 | `erp/backend/app/modules/mfg/api.py:79` |
| POST | `/api/v1/mfg/orders/{ident}/submit` | mfg.write | 否 | `erp/backend/app/modules/mfg/api.py:89` |
| POST | `/api/v1/mfg/orders/{ident}/reserve` | mfg.execute | 否 | `erp/backend/app/modules/mfg/api.py:94` |
| POST | `/api/v1/mfg/orders/{ident}/issue` | mfg.execute | 否 | `erp/backend/app/modules/mfg/api.py:99` |
| POST | `/api/v1/mfg/orders/{ident}/return` | mfg.execute | 否 | `erp/backend/app/modules/mfg/api.py:104` |
| POST | `/api/v1/mfg/orders/{ident}/finish` | mfg.execute | 否 | `erp/backend/app/modules/mfg/api.py:109` |
| POST | `/api/v1/mfg/orders/{ident}/cancel` | mfg.write | 否 | `erp/backend/app/modules/mfg/api.py:114` |
| POST | `/api/v1/mfg/orders/{ident}/close` | mfg.execute | 否 | `erp/backend/app/modules/mfg/api.py:119` |

#### Input constraints
以下为 API 请求模型声明的字段范围、长度、精度和枚举索引；仅列显式声明约束，跨字段及状态规则见 Requirements 和领域源码。
- `OrderIn`：bom_revision_id: gt=0；qty: gt=0, max_digits=20, decimal_places=6；batches: ge=1, le=1000000；location_id: gt=0；note: max_length=1000；`erp/backend/app/modules/mfg/api.py:17`。
- `VersionIn`：version: ge=1；`erp/backend/app/modules/mfg/api.py:34`。
- `ReasonIn`：reason: min_length=1, max_length=1000, pattern='\\S'；`erp/backend/app/modules/mfg/api.py:39`。
- `IssueIn`：material_id: gt=0；qty: gt=0, max_digits=20, decimal_places=6；lot_code: min_length=1, max_length=100, pattern='\\S'；reason: max_length=1000；`erp/backend/app/modules/mfg/api.py:43`。
- `ReturnIn`：issue_id: gt=0；qty: gt=0, max_digits=20, decimal_places=6；`erp/backend/app/modules/mfg/api.py:51`。
- `FinishIn`：qty: gt=0, max_digits=20, decimal_places=6；to_location_id: gt=0；lot_code: min_length=1, max_length=100, pattern='\\S'；`erp/backend/app/modules/mfg/api.py:56`。

#### Source index
服务、算法、公开契约、指标及历史保护的函数定位，供核对状态、精度、范围、跨模块条件和不可变事实。
- `erp/backend/app/modules/mfg/contracts.py`：`create_planned_order` (`erp/backend/app/modules/mfg/contracts.py:14`)，`planned_order` (`erp/backend/app/modules/mfg/contracts.py:20`)，`quality_receipt` (`erp/backend/app/modules/mfg/contracts.py:25`)，`execution_basis` (`erp/backend/app/modules/mfg/contracts.py:34`)，`planning_inputs` (`erp/backend/app/modules/mfg/contracts.py:42`)，`bom_activity_orders` (`erp/backend/app/modules/mfg/contracts.py:65`)。
- `erp/backend/app/modules/mfg/manifest.py`：`protect_history` (`erp/backend/app/modules/mfg/manifest.py:8`)。
- `erp/backend/app/modules/mfg/service.py`：`lock` (`erp/backend/app/modules/mfg/service.py:22`)，`order_doc` (`erp/backend/app/modules/mfg/service.py:26`)，`materials` (`erp/backend/app/modules/mfg/service.py:32`)，`movements` (`erp/backend/app/modules/mfg/service.py:36`)，`allocations` (`erp/backend/app/modules/mfg/service.py:40`)，`issued` (`erp/backend/app/modules/mfg/service.py:44`)，`tree_out` (`erp/backend/app/modules/mfg/service.py:48`)，`order_out` (`erp/backend/app/modules/mfg/service.py:61`)，`rounded_need` (`erp/backend/app/modules/mfg/service.py:81`)，`create_order` (`erp/backend/app/modules/mfg/service.py:85`)，`approve_order` (`erp/backend/app/modules/mfg/service.py:108`)，`reject_order` (`erp/backend/app/modules/mfg/service.py:120`)，`prepare` (`erp/backend/app/modules/mfg/service.py:127`)，`submit` (`erp/backend/app/modules/mfg/service.py:134`)，`execute_doc` (`erp/backend/app/modules/mfg/service.py:143`)，`reserve` (`erp/backend/app/modules/mfg/service.py:150`)，`issue` (`erp/backend/app/modules/mfg/service.py:164`)，`return_material` (`erp/backend/app/modules/mfg/service.py:184`)，`finish` (`erp/backend/app/modules/mfg/service.py:208`)，`cancel` (`erp/backend/app/modules/mfg/service.py:266`)，`close` (`erp/backend/app/modules/mfg/service.py:277`)。

#### Existing tests
以下逐一列出已有领域/接口案例及断言数量。参数化案例运行数可能大于函数数；读取代码不等同执行通过。
- `test_mfg_partial_receipts_returns_and_exact_material_valuation`：`erp/backend/tests/test_mfg.py:30`；显式断言 15 条。
- `test_mfg_uses_direct_semifinished_components_and_frozen_tree`：`erp/backend/tests/test_mfg.py:59`；显式断言 2 条。
- `test_mfg_retries_and_parallel_finish_never_duplicate_stock`：`erp/backend/tests/test_mfg.py:73`；显式断言 3 条。
- `test_mfg_return_cannot_undo_allocated_material_and_supplement_is_explicit`：`erp/backend/tests/test_mfg.py:90`；显式断言 1 条。
- `test_mfg_lot_tracking_and_atomic_failed_receipt`：`erp/backend/tests/test_mfg.py:104`；显式断言 2 条。
- `test_mfg_permissions_masking_scope_and_admin_new_app`：`erp/backend/tests/test_mfg.py:119`；显式断言 3 条。
- `test_mfg_pending_approval_cannot_issue_and_cancel_releases_reservations`：`erp/backend/tests/test_mfg.py:137`；显式断言 4 条。
- `test_mfg_history_sql_guards`：`erp/backend/tests/test_mfg.py:157`；显式断言 0 条。
- `test_plan_manufacture_conversion_pending_components_and_execution_feedback`：`erp/backend/tests/test_mfg.py:171`；显式断言 6 条。
- `test_plan_manufacturing_cancel_release_and_stale_conversion`：`erp/backend/tests/test_mfg.py:197`；显式断言 3 条。
- `test_mfg_cancel_after_full_material_return_preserves_history`：`erp/backend/tests/test_mfg_edges.py:10`；显式断言 2 条。
- `test_mfg_partial_close_requires_returning_surplus`：`erp/backend/tests/test_mfg_edges.py:21`；显式断言 2 条。
- `test_mfg_fractional_receipts_carry_exact_value_without_rounding_residue`：`erp/backend/tests/test_mfg_edges.py:35`；显式断言 4 条。
- `test_plan_partial_production_is_remaining_supply_not_original_quantity`：`erp/backend/tests/test_mfg_edges.py:50`；显式断言 2 条。
- `test_mfg_requires_finite_quantities_and_current_version`：`erp/backend/tests/test_mfg_edges.py:63`；显式断言 1 条。

#### Frontend evidence
- `erp/frontend/src/Mfg.test.tsx:1`；组件或浏览器行为案例，浏览器测试是否执行以验证记录为准。

### PLAN
以下为本轮源码核对索引，不是新增运行时要求。测试名称证明已有测试案例及断言，不表示每一条 SHALL 都有独立测试；本轮执行结果统一记录在 `docs/OPENSPEC-BASELINE.md`。未单独测试的细节以源码证据为基线，后续修改必须补充针对性验证。
#### Module contract
- 声明证据：`erp/backend/app/modules/plan/manifest.py:28`；版本 `1.2.0`；依赖 `{'BOM': '>=1.0,<2.0', 'STOCK': '>=1.0,<2.0'}`。
- 模块权限：`plan.read`, `plan.write`, `plan.run`, `plan.convert`。敏感字段权限由 CORE 单独授予。
#### API surface
此表逐一列出声明入口和直接依赖权限；业务函数还可能要求字段权限、来源范围及状态。幂等列仅代表入口是否直接调用平台幂等包装；没有包装的接口不能套用统一幂等承诺。
| 方法 | 路径 | 直接权限 | 幂等包装 | 证据 |
|---|---|---|---|---|
| GET | `/api/v1/plan/demands` | plan.read | 否 | `erp/backend/app/modules/plan/api.py:96` |
| POST | `/api/v1/plan/demands` | plan.write | 是 | `erp/backend/app/modules/plan/api.py:105` |
| GET | `/api/v1/plan/policies` | plan.read | 否 | `erp/backend/app/modules/plan/api.py:113` |
| POST | `/api/v1/plan/policies` | plan.write | 是 | `erp/backend/app/modules/plan/api.py:119` |
| GET | `/api/v1/plan/runs` | plan.read | 否 | `erp/backend/app/modules/plan/api.py:127` |
| POST | `/api/v1/plan/runs` | plan.run, plan.read | 是 | `erp/backend/app/modules/plan/api.py:133` |
| GET | `/api/v1/plan/runs/{ident}` | plan.read | 否 | `erp/backend/app/modules/plan/api.py:141` |
| POST | `/api/v1/plan/suggestions/{ident}/convert` | plan.convert, purchase.write, field.quote | 是 | `erp/backend/app/modules/plan/api.py:148` |
| POST | `/api/v1/plan/suggestions/{ident}/manufacture` | plan.convert, mfg.write, bom.read | 是 | `erp/backend/app/modules/plan/api.py:159` |
| POST | `/api/v1/plan/suggestions/{ident}/release` | plan.convert | 是 | `erp/backend/app/modules/plan/api.py:165` |

#### Input constraints
以下为 API 请求模型声明的字段范围、长度、精度和枚举索引；仅列显式声明约束，跨字段及状态规则见 Requirements 和领域源码。
- `DemandIn`：source_key: min_length=1, max_length=100, pattern='\\S'；source_version: ge=1；kind: Literal['forecast', 'schedule', 'firm', 'project']；product_id: gt=0；location_id: gt=0；qty: gt=0, max_digits=20, decimal_places=6；delivered_qty: ge=0, max_digits=20, decimal_places=6；customer_key: max_length=100；forecast_group: max_length=100；business_key: max_length=100；`erp/backend/app/modules/plan/api.py:18`。
- `PolicyIn`：product_id: gt=0；location_id: gt=0；supply_kind: Literal['purchase', 'manufacture']；strategy: Literal['MTS', 'MTO', 'ATO', 'ETO', 'CTO']；bom_revision_id: gt=0；min_qty: ge=0, max_digits=20, decimal_places=6；max_qty: ge=0, max_digits=20, decimal_places=6；min_lot_qty: ge=0, max_digits=20, decimal_places=6；multiple_qty: ge=0, max_digits=20, decimal_places=6；batch_qty: ge=0, max_digits=20, decimal_places=6；lead_days: ge=0, le=365；weekdays: min_length=1, max_length=7；version: ge=1；`erp/backend/app/modules/plan/api.py:40`。
- `RunIn`：location_id: gt=0；`erp/backend/app/modules/plan/api.py:66`。
- `ConvertIn`：version: ge=1；partner_id: gt=0；currency_code: min_length=3, max_length=3；exchange_rate: gt=0, max_digits=20, decimal_places=10；unit_price: ge=0, max_digits=20, decimal_places=6；tax_id: gt=0；`erp/backend/app/modules/plan/api.py:81`。
- `ReleaseIn`：version: ge=1；reason: min_length=1, max_length=1000, pattern='\\S'；`erp/backend/app/modules/plan/api.py:90`。
- `ManufactureIn`：version: ge=1；`erp/backend/app/modules/plan/api.py:153`。

#### Source index
服务、算法、公开契约、指标及历史保护的函数定位，供核对状态、精度、范围、跨模块条件和不可变事实。
- `erp/backend/app/modules/plan/contracts.py`：`bom_activity_risks` (`erp/backend/app/modules/plan/contracts.py:11`)。
- `erp/backend/app/modules/plan/engine.py`：`working_date` (`erp/backend/app/modules/plan/engine.py:12`)，`effective_demands` (`erp/backend/app/modules/plan/engine.py:23`)，`calculate` (`erp/backend/app/modules/plan/engine.py:59`)，`_calculate` (`erp/backend/app/modules/plan/engine.py:65`)。
- `erp/backend/app/modules/plan/manifest.py`：`protect_runs` (`erp/backend/app/modules/plan/manifest.py:8`)，`manufacturing_links` (`erp/backend/app/modules/plan/manifest.py:20`)，`project_sources` (`erp/backend/app/modules/plan/manifest.py:24`)。
- `erp/backend/app/modules/plan/service.py`：`lock` (`erp/backend/app/modules/plan/service.py:24`)，`digest` (`erp/backend/app/modules/plan/service.py:28`)，`physical` (`erp/backend/app/modules/plan/service.py:32`)，`demand_out` (`erp/backend/app/modules/plan/service.py:40`)，`save_demand` (`erp/backend/app/modules/plan/service.py:44`)，`policy_out` (`erp/backend/app/modules/plan/service.py:74`)，`save_policy` (`erp/backend/app/modules/plan/service.py:78`)，`inputs` (`erp/backend/app/modules/plan/service.py:101`)，`suggestion_out` (`erp/backend/app/modules/plan/service.py:191`)，`check_project_sources` (`erp/backend/app/modules/plan/service.py:196`)，`run_out` (`erp/backend/app/modules/plan/service.py:204`)，`create_run` (`erp/backend/app/modules/plan/service.py:212`)，`conversion_scope` (`erp/backend/app/modules/plan/service.py:232`)，`convert` (`erp/backend/app/modules/plan/service.py:239`)，`manufacture` (`erp/backend/app/modules/plan/service.py:264`)，`release` (`erp/backend/app/modules/plan/service.py:292`)。

#### Existing tests
以下逐一列出已有领域/接口案例及断言数量。参数化案例运行数可能大于函数数；读取代码不等同执行通过。
- `test_plan_forecast_consumption_keeps_delivered_basis`：`erp/backend/tests/test_plan.py:27`；显式断言 2 条。
- `test_plan_semifinished_stock_is_netted_before_child_expansion`：`erp/backend/tests/test_plan.py:36`；显式断言 4 条。
- `test_plan_minmax_multiple_has_explained_excess`：`erp/backend/tests/test_plan.py:50`；显式断言 2 条。
- `test_plan_source_versions_and_deduplication`：`erp/backend/tests/test_plan.py:60`；显式断言 3 条。
- `test_plan_stale_input_and_superseded_runs_block_conversion`：`erp/backend/tests/test_plan.py:73`；显式断言 3 条。
- `test_plan_read_and_write_roles_remain_separate`：`erp/backend/tests/test_plan.py:87`；显式断言 2 条。
- `test_plan_rejects_invalid_sources`：`erp/backend/tests/test_plan.py:98`；显式断言 0 条。
- `test_plan_purchase_conversion_replay_pending_and_cancelled_relationship`：`erp/backend/tests/test_plan.py:104`；显式断言 6 条。
- `test_plan_future_confirmed_supply_cannot_fill_an_earlier_shortage`：`erp/backend/tests/test_plan.py:126`；显式断言 2 条。
- `test_plan_selected_sales_reservations_are_paired_not_double_deducted`：`erp/backend/tests/test_plan.py:139`；显式断言 3 条。
- `test_plan_run_snapshot_cannot_be_rewritten`：`erp/backend/tests/test_plan.py:152`；显式断言 1 条。

#### Frontend evidence
- `erp/frontend/src/Plan.test.tsx:1`；组件或浏览器行为案例，浏览器测试是否执行以验证记录为准。

### PROJECT
以下为本轮源码核对索引，不是新增运行时要求。测试名称证明已有测试案例及断言，不表示每一条 SHALL 都有独立测试；本轮执行结果统一记录在 `docs/OPENSPEC-BASELINE.md`。未单独测试的细节以源码证据为基线，后续修改必须补充针对性验证。
#### Module contract
- 声明证据：`erp/backend/app/modules/project/manifest.py:40`；版本 `1.1.0`；依赖 `{'BOQ': '>=1.0,<2.0', 'TRADE': '>=1.0,<2.0'}`。
- 模块权限：`project.read`, `project.write`, `project.approve`。敏感字段权限由 CORE 单独授予。
#### API surface
此表逐一列出声明入口和直接依赖权限；业务函数还可能要求字段权限、来源范围及状态。幂等列仅代表入口是否直接调用平台幂等包装；没有包装的接口不能套用统一幂等承诺。
| 方法 | 路径 | 直接权限 | 幂等包装 | 证据 |
|---|---|---|---|---|
| GET | `/api/v1/project/projects` | project.read | 否 | `erp/backend/app/modules/project/api.py:105` |
| POST | `/api/v1/project/projects` | project.read, project.write, field.cost | 是 | `erp/backend/app/modules/project/api.py:114` |
| GET | `/api/v1/project/projects/{ident}` | project.read | 否 | `erp/backend/app/modules/project/api.py:119` |
| PUT | `/api/v1/project/projects/{ident}` | project.read, project.write, field.cost | 是 | `erp/backend/app/modules/project/api.py:124` |
| POST | `/api/v1/project/projects/{ident}/submit` | project.read, project.write, field.cost | 是 | `erp/backend/app/modules/project/api.py:130` |
| GET | `/api/v1/project/projects/{ident}/measurements` | project.read | 否 | `erp/backend/app/modules/project/api.py:136` |
| POST | `/api/v1/project/projects/{ident}/measurements` | project.read, project.write, field.cost | 是 | `erp/backend/app/modules/project/api.py:144` |
| GET | `/api/v1/project/measurements/{ident}` | project.read | 否 | `erp/backend/app/modules/project/api.py:150` |
| POST | `/api/v1/project/measurements/{ident}/submit` | project.read, project.write, field.cost | 是 | `erp/backend/app/modules/project/api.py:155` |
| POST | `/api/v1/project/measurements/{ident}/approve` | project.read, project.approve, field.cost | 是 | `erp/backend/app/modules/project/api.py:161` |
| POST | `/api/v1/project/measurements/{ident}/reject` | project.read, project.approve | 是 | `erp/backend/app/modules/project/api.py:167` |

#### Input constraints
以下为 API 请求模型声明的字段范围、长度、精度和枚举索引；仅列显式声明约束，跨字段及状态规则见 Requirements 和领域源码。
- `MaterialIn`：key: min_length=1, max_length=60, pattern='\\S'；product_id: gt=0；location_id: gt=0；qty: gt=0, max_digits=20, decimal_places=6；business_key: min_length=1, max_length=100, pattern='\\S'；`erp/backend/app/modules/project/api.py:22`。
- `TaskIn`：key: min_length=1, max_length=60, pattern='\\S'；qty: gt=0, max_digits=20, decimal_places=6；materials: max_length=1000；`erp/backend/app/modules/project/api.py:31`。
- `ProjectIn`：code: min_length=1, max_length=60, pattern='\\S'；title: min_length=1, max_length=200, pattern='\\S'；boq_revision_id: gt=0；contract_id: gt=0；tasks: min_length=1, max_length=500；retention_percent: ge=0, le=100, max_digits=8, decimal_places=4；advance_recovery_percent: ge=0, le=100, max_digits=8, decimal_places=4；advance_cap_amount: ge=0, max_digits=20, decimal_places=4；tax_id: gt=0；note: max_length=2000；`erp/backend/app/modules/project/api.py:45`。
- `UpdateIn`：version: ge=1；title: min_length=1, max_length=200, pattern='\\S'；tasks: min_length=1, max_length=500；note: max_length=2000；`erp/backend/app/modules/project/api.py:64`。
- `VersionIn`：version: ge=1；`erp/backend/app/modules/project/api.py:71`。
- `ClaimLineIn`：key: min_length=1, max_length=60, pattern='\\S'；declared_qty: ge=0, max_digits=20, decimal_places=6；mode: Literal['incremental', 'cumulative']；`erp/backend/app/modules/project/api.py:75`。
- `ClaimIn`：period: pattern='^\\d{4}-(0[1-9]|1[0-2])$'；location: min_length=1, max_length=200, pattern='\\S'；reason: min_length=1, max_length=2000, pattern='\\S'；lines: min_length=1, max_length=500；deduction_amount: ge=0, max_digits=20, decimal_places=4；correction_of_id: gt=0；`erp/backend/app/modules/project/api.py:81`。
- `RecognizedIn`：key: min_length=1, max_length=60, pattern='\\S'；recognized_qty: ge=0, max_digits=20, decimal_places=6；`erp/backend/app/modules/project/api.py:90`。
- `ReviewIn`：reason: min_length=1, max_length=2000, pattern='\\S'；lines: min_length=1, max_length=500；`erp/backend/app/modules/project/api.py:95`。
- `RejectIn`：reason: min_length=1, max_length=2000, pattern='\\S'；`erp/backend/app/modules/project/api.py:100`。

#### Source index
服务、算法、公开契约、指标及历史保护的函数定位，供核对状态、精度、范围、跨模块条件和不可变事实。
- `erp/backend/app/modules/project/contracts.py`：`check_planning_access` (`erp/backend/app/modules/project/contracts.py:8`)，`planning_demands` (`erp/backend/app/modules/project/contracts.py:17`)。
- `erp/backend/app/modules/project/manifest.py`：`protect_history` (`erp/backend/app/modules/project/manifest.py:8`)。
- `erp/backend/app/modules/project/service.py`：`project_doc` (`erp/backend/app/modules/project/service.py:21`)，`measurement_doc` (`erp/backend/app/modules/project/service.py:29`)，`approved` (`erp/backend/app/modules/project/service.py:38`)，`progress` (`erp/backend/app/modules/project/service.py:42`)，`project_out` (`erp/backend/app/modules/project/service.py:51`)，`measurement_out` (`erp/backend/app/modules/project/service.py:62`)，`tasks` (`erp/backend/app/modules/project/service.py:74`)，`create` (`erp/backend/app/modules/project/service.py:102`)，`update` (`erp/backend/app/modules/project/service.py:117`)，`submit` (`erp/backend/app/modules/project/service.py:129`)，`approve` (`erp/backend/app/modules/project/service.py:144`)，`reject` (`erp/backend/app/modules/project/service.py:156`)，`correction_target` (`erp/backend/app/modules/project/service.py:165`)，`create_measurement` (`erp/backend/app/modules/project/service.py:175`)，`submit_measurement` (`erp/backend/app/modules/project/service.py:209`)，`approve_measurement` (`erp/backend/app/modules/project/service.py:220`)，`correction_target_for_review` (`erp/backend/app/modules/project/service.py:282`)，`emit_source` (`erp/backend/app/modules/project/service.py:291`)，`reject_measurement` (`erp/backend/app/modules/project/service.py:309`)，`project_attachment` (`erp/backend/app/modules/project/service.py:320`)，`measurement_attachment` (`erp/backend/app/modules/project/service.py:328`)。

#### Existing tests
以下逐一列出已有领域/接口案例及断言数量。参数化案例运行数可能大于函数数；读取代码不等同执行通过。
- `test_project_materials_enter_mrp_only_after_approval_and_never_follow_measurements`：`erp/backend/tests/test_project.py:38`；显式断言 10 条。
- `test_project_material_mapping_validates_physical_scope_and_unique_identities`：`erp/backend/tests/test_project.py:65`；显式断言 1 条。
- `test_project_mrp_source_cannot_be_forged_or_read_without_project_access`：`erp/backend/tests/test_project.py:77`；显式断言 1 条。
- `test_project_scoped_sources_cannot_leak_through_saved_mrp_runs`：`erp/backend/tests/test_project.py:91`；显式断言 1 条。
- `test_project_mrp_replay_rechecks_original_source_scope`：`erp/backend/tests/test_project.py:108`；显式断言 2 条。
- `test_project_mrp_order_replay_rechecks_original_source_scope`：`erp/backend/tests/test_project.py:135`；显式断言 2 条。
- `test_project_material_window_and_precise_unit_are_not_silently_rounded`：`erp/backend/tests/test_project.py:171`；显式断言 2 条。
- `test_project_approval_invalidates_previous_mrp_conversion`：`erp/backend/tests/test_project.py:187`；显式断言 2 条。
- `test_project_adapter_is_optional_to_planning`：`erp/backend/tests/test_project.py:201`；显式断言 1 条。
- `test_project_contract_scope_is_approved_and_frozen`：`erp/backend/tests/test_project.py:210`；显式断言 4 条。
- `test_project_declared_recognized_disputed_and_settlement_basis_are_separate`：`erp/backend/tests/test_project.py:220`；显式断言 9 条。
- `test_project_cumulative_limits_and_historical_corrections`：`erp/backend/tests/test_project.py:239`；显式断言 5 条。
- `test_project_contract_obligations_block_boq_reduction_at_publication`：`erp/backend/tests/test_project.py:258`；显式断言 1 条。
- `test_project_permission_masking_idempotency_and_versions`：`erp/backend/tests/test_project.py:269`；显式断言 2 条。
- `test_project_reviewer_cannot_recognize_undeclared_work`：`erp/backend/tests/test_project.py:285`；显式断言 1 条。
- `test_project_corrections_release_only_the_recomputed_advance_cap`：`erp/backend/tests/test_project.py:295`；显式断言 5 条。
- `test_project_competing_corrections_recheck_history_on_recognition`：`erp/backend/tests/test_project.py:308`；显式断言 1 条。
- `test_project_pending_measurement_declared_basis_is_database_immutable`：`erp/backend/tests/test_project.py:329`；显式断言 1 条。
- `test_project_cumulative_claim_uses_recognized_baseline_only_once`：`erp/backend/tests/test_project.py:340`；显式断言 5 条。
- `test_project_stale_cumulative_baseline_cannot_double_recognize`：`erp/backend/tests/test_project.py:355`；显式断言 1 条。
- `test_project_invalid_cumulative_declaration_cannot_reinterpret_history`：`erp/backend/tests/test_project.py:368`；显式断言 1 条。
- `test_project_approved_measurement_has_database_history_guard`：`erp/backend/tests/test_project.py:377`；显式断言 1 条。

#### Frontend evidence
- `erp/frontend/src/Project.test.tsx:1`；组件或浏览器行为案例，浏览器测试是否执行以验证记录为准。

### PURCHASE
以下为本轮源码核对索引，不是新增运行时要求。测试名称证明已有测试案例及断言，不表示每一条 SHALL 都有独立测试；本轮执行结果统一记录在 `docs/OPENSPEC-BASELINE.md`。未单独测试的细节以源码证据为基线，后续修改必须补充针对性验证。
#### Module contract
- 声明证据：`erp/backend/app/modules/purchase/manifest.py:6`；版本 `1.0.0`；依赖 `{'MASTER': '>=1.0,<2.0', 'TRADE': '>=1.0,<2.0', 'STOCK': '>=1.0,<2.0'}`。
- 模块权限：`purchase.read`, `purchase.write`, `purchase.receive`。敏感字段权限由 CORE 单独授予。
#### API surface
此表逐一列出声明入口和直接依赖权限；业务函数还可能要求字段权限、来源范围及状态。幂等列仅代表入口是否直接调用平台幂等包装；没有包装的接口不能套用统一幂等承诺。
| 方法 | 路径 | 直接权限 | 幂等包装 | 证据 |
|---|---|---|---|---|
| GET | `/api/v1/purchase/orders` | purchase.read | 否 | `erp/backend/app/modules/purchase/api.py:50` |
| GET | `/api/v1/purchase/orders/export` | purchase.read, data.export | 否 | `erp/backend/app/modules/purchase/api.py:62` |
| GET | `/api/v1/purchase/orders/{ident}` | purchase.read | 否 | `erp/backend/app/modules/purchase/api.py:72` |
| POST | `/api/v1/purchase/orders` | purchase.write | 是 | `erp/backend/app/modules/purchase/api.py:77` |
| PUT | `/api/v1/purchase/orders/{ident}` | purchase.write | 否 | `erp/backend/app/modules/purchase/api.py:82` |
| POST | `/api/v1/purchase/orders/{ident}/submit` | purchase.write | 是 | `erp/backend/app/modules/purchase/api.py:89` |
| POST | `/api/v1/purchase/orders/{ident}/close-balance` | purchase.write | 是 | `erp/backend/app/modules/purchase/api.py:94` |
| POST | `/api/v1/purchase/orders/{ident}/cancel` | purchase.write | 是 | `erp/backend/app/modules/purchase/api.py:99` |
| POST | `/api/v1/purchase/orders/{ident}/receipts` | purchase.receive | 是 | `erp/backend/app/modules/purchase/api.py:125` |
| GET | `/api/v1/purchase/receipts` | purchase.read | 否 | `erp/backend/app/modules/purchase/api.py:130` |
| GET | `/api/v1/purchase/receipts/{ident}` | purchase.read | 否 | `erp/backend/app/modules/purchase/api.py:140` |
| POST | `/api/v1/purchase/receipts/{ident}/returns` | purchase.receive | 是 | `erp/backend/app/modules/purchase/api.py:157` |
| GET | `/api/v1/purchase/returns` | purchase.read | 否 | `erp/backend/app/modules/purchase/api.py:162` |
| POST | `/api/v1/purchase/orders/{ident}/supplier-confirmation` | purchase.write | 是 | `erp/backend/app/modules/purchase/api.py:178` |
| POST | `/api/v1/purchase/orders/{ident}/revise` | purchase.write | 是 | `erp/backend/app/modules/purchase/api.py:207` |
| GET | `/api/v1/purchase/orders/{ident}/revisions` | purchase.read, field.quote | 否 | `erp/backend/app/modules/purchase/api.py:212` |

#### Input constraints
以下为 API 请求模型声明的字段范围、长度、精度和枚举索引；仅列显式声明约束，跨字段及状态规则见 Requirements 和领域源码。
- `LineIn`：qty: gt=0, max_digits=20, decimal_places=6；unit_price: ge=0, max_digits=20, decimal_places=6；`erp/backend/app/modules/purchase/api.py:21`。
- `OrderIn`：currency_code: min_length=3, max_length=3；exchange_rate: gt=0, max_digits=20, decimal_places=10；payment_terms_days: ge=0, le=365；supplier_reference: max_length=80；note: max_length=2000；lines: min_length=1, max_length=500；`erp/backend/app/modules/purchase/api.py:28`。
- `ActionIn`：version: ge=1；`erp/backend/app/modules/purchase/api.py:41`。
- `ReasonIn`：reason: min_length=1, max_length=1000, pattern='\\S'；`erp/backend/app/modules/purchase/api.py:45`。
- `ReceiptLineIn`：qty: gt=0, max_digits=20, decimal_places=6；lot_code: max_length=60；`erp/backend/app/modules/purchase/api.py:112`。
- `ReceiptIn`：note: max_length=2000；lines: min_length=1, max_length=500；`erp/backend/app/modules/purchase/api.py:118`。
- `ReturnLineIn`：qty: gt=0, max_digits=20, decimal_places=6；`erp/backend/app/modules/purchase/api.py:146`。
- `ReturnIn`：reason: min_length=1, max_length=1000, pattern='\\S'；lines: min_length=1, max_length=500；`erp/backend/app/modules/purchase/api.py:151`。
- `PromiseIn`：lines: min_length=1, max_length=500；`erp/backend/app/modules/purchase/api.py:173`。
- `RevisionLineIn`：qty: gt=0, max_digits=20, decimal_places=6；unit_price: ge=0, max_digits=20, decimal_places=6；`erp/backend/app/modules/purchase/api.py:195`。
- `RevisionIn`：lines: min_length=1, max_length=500；`erp/backend/app/modules/purchase/api.py:201`。

#### Source index
服务、算法、公开契约、指标及历史保护的函数定位，供核对状态、精度、范围、跨模块条件和不可变事实。
- `erp/backend/app/modules/purchase/contracts.py`：`planning_supplies` (`erp/backend/app/modules/purchase/contracts.py:10`)，`create_planned_order` (`erp/backend/app/modules/purchase/contracts.py:28`)，`create_awarded_order` (`erp/backend/app/modules/purchase/contracts.py:34`)，`planned_order` (`erp/backend/app/modules/purchase/contracts.py:40`)，`service_order` (`erp/backend/app/modules/purchase/contracts.py:45`)，`receive_service` (`erp/backend/app/modules/purchase/contracts.py:60`)，`quality_receipt` (`erp/backend/app/modules/purchase/contracts.py:74`)，`quality_return` (`erp/backend/app/modules/purchase/contracts.py:85`)。
- `erp/backend/app/modules/purchase/dashboard.py`：`collect` (`erp/backend/app/modules/purchase/dashboard.py:14`)。
- `erp/backend/app/modules/purchase/service.py`：`order_lines` (`erp/backend/app/modules/purchase/service.py:19`)，`open_qty` (`erp/backend/app/modules/purchase/service.py:23`)，`order_doc` (`erp/backend/app/modules/purchase/service.py:27`)，`order_out` (`erp/backend/app/modules/purchase/service.py:33`)，`prices` (`erp/backend/app/modules/purchase/service.py:46`)，`save_order` (`erp/backend/app/modules/purchase/service.py:52`)，`approve_order` (`erp/backend/app/modules/purchase/service.py:102`)，`reject_order` (`erp/backend/app/modules/purchase/service.py:114`)，`submit_order` (`erp/backend/app/modules/purchase/service.py:120`)，`refresh_status` (`erp/backend/app/modules/purchase/service.py:130`)，`receipt_out` (`erp/backend/app/modules/purchase/service.py:138`)，`source_line` (`erp/backend/app/modules/purchase/service.py:150`)，`emit_source` (`erp/backend/app/modules/purchase/service.py:158`)，`receive` (`erp/backend/app/modules/purchase/service.py:165`)，`return_out` (`erp/backend/app/modules/purchase/service.py:209`)，`return_receipt` (`erp/backend/app/modules/purchase/service.py:216`)，`close_balance` (`erp/backend/app/modules/purchase/service.py:260`)，`revise` (`erp/backend/app/modules/purchase/service.py:272`)，`attachment_owner` (`erp/backend/app/modules/purchase/service.py:302`)。

#### Existing tests
以下逐一列出已有领域/接口案例及断言数量。参数化案例运行数可能大于函数数；读取代码不等同执行通过。
- `test_purchase_receive_60_return_10_receive_50`：`erp/backend/tests/test_purchase.py:31`；显式断言 7 条。
- `test_purchase_service_receipt_creates_no_stock`：`erp/backend/tests/test_purchase.py:54`；显式断言 2 条。
- `test_purchase_masks_prices_for_receiver`：`erp/backend/tests/test_purchase.py:62`；显式断言 2 条。
- `test_purchase_overreceipt_version_and_replay`：`erp/backend/tests/test_purchase.py:74`；显式断言 2 条。
- `test_purchase_close_balance_preserves_receipt`：`erp/backend/tests/test_purchase.py:86`；显式断言 3 条。
- `test_purchase_partial_service_receipts_keep_rounding`：`erp/backend/tests/test_purchase.py:97`；显式断言 1 条。
- `test_purchase_exchange_rate_values_stock_in_base_currency`：`erp/backend/tests/test_purchase.py:107`；显式断言 2 条。
- `test_purchase_revision_uses_old_receipt_price_on_return`：`erp/backend/tests/test_purchase.py:117`；显式断言 4 条。
- `test_rejected_purchase_revision_can_be_corrected_but_not_bypass_approval`：`erp/backend/tests/test_purchase.py:133`；显式断言 2 条。
- `test_purchase_service_contract_posts_actual_partial_receipts_and_single_ap_evidence`：`erp/backend/tests/test_purchase_contracts.py:30`；显式断言 12 条。
- `test_purchase_service_contract_rejects_mismatched_basis_without_mutation`：`erp/backend/tests/test_purchase_contracts.py:62`；显式断言 3 条。
- `test_purchase_service_contract_rechecks_version_and_cumulative_quantity`：`erp/backend/tests/test_purchase_contracts.py:83`；显式断言 3 条。
- `test_purchase_service_contract_enforces_current_source_permission_and_scope`：`erp/backend/tests/test_purchase_contracts.py:103`；显式断言 1 条。

#### Frontend evidence
- `erp/frontend/src/Orders.test.tsx:1`；组件或浏览器行为案例，浏览器测试是否执行以验证记录为准。
- `erp/frontend/e2e.spec.ts:1`；组件或浏览器行为案例，浏览器测试是否执行以验证记录为准。

### QUALITY
以下为本轮源码核对索引，不是新增运行时要求。测试名称证明已有测试案例及断言，不表示每一条 SHALL 都有独立测试；本轮执行结果统一记录在 `docs/OPENSPEC-BASELINE.md`。未单独测试的细节以源码证据为基线，后续修改必须补充针对性验证。
#### Module contract
- 声明证据：`erp/backend/app/modules/quality/manifest.py:29`；版本 `1.0.0`；依赖 `{'MASTER': '>=1.0,<2.0'}`。
- 模块权限：`quality.read`, `quality.write`, `quality.approve`, `quality.concession`。敏感字段权限由 CORE 单独授予。
#### API surface
此表逐一列出声明入口和直接依赖权限；业务函数还可能要求字段权限、来源范围及状态。幂等列仅代表入口是否直接调用平台幂等包装；没有包装的接口不能套用统一幂等承诺。
| 方法 | 路径 | 直接权限 | 幂等包装 | 证据 |
|---|---|---|---|---|
| GET | `/api/v1/quality/standards` | quality.read | 否 | `erp/backend/app/modules/quality/api.py:40` |
| GET | `/api/v1/quality/standards/{ident}` | quality.read | 否 | `erp/backend/app/modules/quality/api.py:49` |
| POST | `/api/v1/quality/standards` | quality.read, quality.write | 是 | `erp/backend/app/modules/quality/api.py:54` |
| POST | `/api/v1/quality/standards/{ident}/publish` | quality.read, quality.approve | 是 | `erp/backend/app/modules/quality/api.py:59` |
| GET | `/api/v1/quality/inspections` | quality.read | 否 | `erp/backend/app/modules/quality/api.py:90` |
| GET | `/api/v1/quality/inspections/{ident}` | quality.read | 否 | `erp/backend/app/modules/quality/api.py:99` |
| POST | `/api/v1/quality/inspections` | quality.read, quality.write | 是 | `erp/backend/app/modules/quality/api.py:104` |
| POST | `/api/v1/quality/inspections/{ident}/submit` | quality.read, quality.write | 是 | `erp/backend/app/modules/quality/api.py:110` |
| POST | `/api/v1/quality/inspections/{ident}/approve` | quality.read, quality.approve | 是 | `erp/backend/app/modules/quality/api.py:116` |
| POST | `/api/v1/quality/inspections/{ident}/reject` | quality.read, quality.approve | 是 | `erp/backend/app/modules/quality/api.py:122` |
| GET | `/api/v1/quality/inspections/{ident}/dispositions` | quality.read | 否 | `erp/backend/app/modules/quality/api.py:128` |
| POST | `/api/v1/quality/inspections/{ident}/dispositions` | quality.read, quality.write | 是 | `erp/backend/app/modules/quality/api.py:136` |
| GET | `/api/v1/quality/dispositions/{ident}` | quality.read | 否 | `erp/backend/app/modules/quality/api.py:145` |
| POST | `/api/v1/quality/dispositions/{ident}/submit` | quality.read, quality.write | 是 | `erp/backend/app/modules/quality/api.py:150` |

#### Input constraints
以下为 API 请求模型声明的字段范围、长度、精度和枚举索引；仅列显式声明约束，跨字段及状态规则见 Requirements 和领域源码。
- `CheckIn`：key: min_length=1, max_length=60, pattern='\\S'；name: min_length=1, max_length=200, pattern='\\S'；minimum: max_digits=20, decimal_places=6；maximum: max_digits=20, decimal_places=6；`erp/backend/app/modules/quality/api.py:21`。
- `StandardIn`：code: min_length=1, max_length=60, pattern='\\S'；name: min_length=1, max_length=200, pattern='\\S'；checks: min_length=1, max_length=100；`erp/backend/app/modules/quality/api.py:28`。
- `ReviewIn`：version: ge=1；reason: min_length=1, max_length=2000, pattern='\\S'；`erp/backend/app/modules/quality/api.py:34`。
- `SampleIn`：key: min_length=1, max_length=60, pattern='\\S'；value: max_digits=20, decimal_places=6；`erp/backend/app/modules/quality/api.py:64`。
- `InspectionIn`：standard_id: gt=0；source_move_id: gt=0；product_id: gt=0；qty: gt=0, max_digits=20, decimal_places=6；samples: min_length=1, max_length=100；reason: min_length=1, max_length=2000, pattern='\\S'；`erp/backend/app/modules/quality/api.py:69`。
- `ActionIn`：version: ge=1；`erp/backend/app/modules/quality/api.py:78`。
- `DispositionIn`：kind: Literal['release', 'concession', 'return', 'scrap', 'rework']；qty: gt=0, max_digits=20, decimal_places=6；to_location_id: gt=0；reason: min_length=1, max_length=2000, pattern='\\S'；`erp/backend/app/modules/quality/api.py:82`。

#### Source index
服务、算法、公开契约、指标及历史保护的函数定位，供核对状态、精度、范围、跨模块条件和不可变事实。
- `erp/backend/app/modules/quality/contracts.py`：`reinspection_source` (`erp/backend/app/modules/quality/contracts.py:5`)，`authorize_movement` (`erp/backend/app/modules/quality/contracts.py:14`)。
- `erp/backend/app/modules/quality/engine.py`：`number` (`erp/backend/app/modules/quality/engine.py:6`)，`validate_standard` (`erp/backend/app/modules/quality/engine.py:16`)，`evaluate` (`erp/backend/app/modules/quality/engine.py:26`)。
- `erp/backend/app/modules/quality/manifest.py`：`protect_history` (`erp/backend/app/modules/quality/manifest.py:8`)。
- `erp/backend/app/modules/quality/service.py`：`standard_doc` (`erp/backend/app/modules/quality/service.py:19`)，`standard_out` (`erp/backend/app/modules/quality/service.py:25`)，`create_standard` (`erp/backend/app/modules/quality/service.py:29`)，`publish_standard` (`erp/backend/app/modules/quality/service.py:40`)，`inspection_doc` (`erp/backend/app/modules/quality/service.py:52`)，`remaining` (`erp/backend/app/modules/quality/service.py:66`)，`inspection_out` (`erp/backend/app/modules/quality/service.py:74`)，`inspection_preflight` (`erp/backend/app/modules/quality/service.py:83`)，`create_inspection` (`erp/backend/app/modules/quality/service.py:92`)，`submit_inspection` (`erp/backend/app/modules/quality/service.py:129`)，`approve_inspection` (`erp/backend/app/modules/quality/service.py:140`)，`reject_inspection` (`erp/backend/app/modules/quality/service.py:160`)，`disposition_doc` (`erp/backend/app/modules/quality/service.py:172`)，`disposition_out` (`erp/backend/app/modules/quality/service.py:182`)，`create_disposition` (`erp/backend/app/modules/quality/service.py:187`)，`destination` (`erp/backend/app/modules/quality/service.py:213`)，`submit_disposition` (`erp/backend/app/modules/quality/service.py:236`)，`approve_disposition` (`erp/backend/app/modules/quality/service.py:250`)，`reject_disposition` (`erp/backend/app/modules/quality/service.py:283`)，`attachment_owner` (`erp/backend/app/modules/quality/service.py:293`)。

#### Existing tests
以下逐一列出已有领域/接口案例及断言数量。参数化案例运行数可能大于函数数；读取代码不等同执行通过。
- `test_quality_failed_stock_remains_quarantined_and_cannot_bypass_inspection`：`erp/backend/tests/test_quality.py:27`；显式断言 5 条。
- `test_quality_concession_requires_explicit_authorization_without_rewriting_failed_values`：`erp/backend/tests/test_quality.py:42`；显式断言 7 条。
- `test_quality_pass_releases_only_approved_qty_with_immutable_frozen_standard`：`erp/backend/tests/test_quality.py:65`；显式断言 4 条。
- `test_quality_source_claim_cannot_be_duplicated_or_overclaimed`：`erp/backend/tests/test_quality.py:81`；显式断言 1 条。
- `test_quality_pending_inspection_values_and_idempotency_are_guarded`：`erp/backend/tests/test_quality.py:90`；显式断言 1 条。
- `test_quality_rejected_inspection_evidence_is_immutable`：`erp/backend/tests/test_quality.py:104`；显式断言 2 条。
- `test_quality_supplier_return_updates_authoritative_receipt_and_settlement`：`erp/backend/tests/test_quality.py:118`；显式断言 4 条。
- `test_quality_policy_requires_independent_disposition_approval`：`erp/backend/tests/test_quality.py:138`；显式断言 4 条。
- `test_quality_manual_evidence_cannot_create_stock`：`erp/backend/tests/test_quality.py:160`；显式断言 2 条。
- `test_quality_concession_creation_respects_sensitive_scope`：`erp/backend/tests/test_quality.py:184`；显式断言 1 条。
- `test_quality_source_scope_cannot_be_bypassed_by_broad_quality_access`：`erp/backend/tests/test_quality.py:195`；显式断言 0 条。
- `test_quality_parallel_dispositions_never_overallocate`：`erp/backend/tests/test_quality.py:203`；显式断言 3 条。
- `test_quality_rework_requires_new_inspection_and_preserves_failed_parent`：`erp/backend/tests/test_quality.py:219`；显式断言 4 条。
- `test_quality_master_only_runtime_supports_manual_evidence`：`erp/backend/tests/test_quality.py:239`；显式断言 1 条。
- `test_quality_manufacturing_completion_remains_quarantined_until_approved`：`erp/backend/tests/test_quality.py:276`；显式断言 11 条。
- `test_quality_manufacturing_completion_rejects_invalid_destination_atomically`：`erp/backend/tests/test_quality.py:303`；显式断言 3 条。
- `test_quality_manufacturing_source_enforces_partial_receipt_quantity_and_order_scope`：`erp/backend/tests/test_quality.py:318`；显式断言 2 条。
- `test_quality_cached_manufacturing_inspection_rechecks_revoked_source_permission`：`erp/backend/tests/test_quality.py:332`；显式断言 1 条。
- `test_quality_manufacturing_origin_requires_a_real_matching_receipt`：`erp/backend/tests/test_quality.py:356`；显式断言 1 条。

#### Frontend evidence
- `erp/frontend/src/Quality.test.tsx:1`；组件或浏览器行为案例，浏览器测试是否执行以验证记录为准。
- `erp/frontend/quality.e2e.spec.ts:1`；组件或浏览器行为案例，浏览器测试是否执行以验证记录为准。

### RFQ
以下为本轮源码核对索引，不是新增运行时要求。测试名称证明已有测试案例及断言，不表示每一条 SHALL 都有独立测试；本轮执行结果统一记录在 `docs/OPENSPEC-BASELINE.md`。未单独测试的细节以源码证据为基线，后续修改必须补充针对性验证。
#### Module contract
- 声明证据：`erp/backend/app/modules/rfq/manifest.py:50`；版本 `1.0.0`；依赖 `{'MASTER': '>=1.0,<2.0'}`。
- 模块权限：`rfq.read`, `rfq.write`, `rfq.approve`。敏感字段权限由 CORE 单独授予。
#### API surface
此表逐一列出声明入口和直接依赖权限；业务函数还可能要求字段权限、来源范围及状态。幂等列仅代表入口是否直接调用平台幂等包装；没有包装的接口不能套用统一幂等承诺。
| 方法 | 路径 | 直接权限 | 幂等包装 | 证据 |
|---|---|---|---|---|
| POST | `/api/v1/rfq/packages/{ident}/estimates` | rfq.read, rfq.write, field.quote | 否 | `erp/backend/app/modules/rfq/api.py:108` |
| POST | `/api/v1/rfq/estimates/{ident}/submit` | rfq.read, rfq.write, field.quote | 是 | `erp/backend/app/modules/rfq/api.py:113` |
| GET | `/api/v1/rfq/packages` | rfq.read | 否 | `erp/backend/app/modules/rfq/api.py:119` |
| POST | `/api/v1/rfq/packages` | rfq.read, rfq.write | 是 | `erp/backend/app/modules/rfq/api.py:130` |
| GET | `/api/v1/rfq/packages/{ident}` | rfq.read | 否 | `erp/backend/app/modules/rfq/api.py:135` |
| PUT | `/api/v1/rfq/packages/{ident}` | rfq.read, rfq.write | 是 | `erp/backend/app/modules/rfq/api.py:140` |
| POST | `/api/v1/rfq/packages/{ident}/publish` | rfq.read, rfq.write | 否 | `erp/backend/app/modules/rfq/api.py:151` |
| POST | `/api/v1/rfq/packages/{ident}/derive` | rfq.read, rfq.write | 否 | `erp/backend/app/modules/rfq/api.py:156` |
| POST | `/api/v1/rfq/packages/{ident}/quotes` | rfq.read, rfq.write, field.quote | 否 | `erp/backend/app/modules/rfq/api.py:161` |
| GET | `/api/v1/rfq/packages/{ident}/comparison` | rfq.read, field.quote | 否 | `erp/backend/app/modules/rfq/api.py:166` |
| POST | `/api/v1/rfq/packages/{ident}/awards` | rfq.read, rfq.write, field.quote | 否 | `erp/backend/app/modules/rfq/api.py:171` |
| GET | `/api/v1/rfq/awards/{ident}` | rfq.read, field.quote | 否 | `erp/backend/app/modules/rfq/api.py:176` |
| POST | `/api/v1/rfq/awards/{ident}/submit` | rfq.read, rfq.write, field.quote | 是 | `erp/backend/app/modules/rfq/api.py:181` |
| POST | `/api/v1/rfq/awards/{ident}/convert` | rfq.read, rfq.write, field.quote, purchase.write, trade.write | 是 | `erp/backend/app/modules/rfq/api.py:187` |

#### Input constraints
以下为 API 请求模型声明的字段范围、长度、精度和枚举索引；仅列显式声明约束，跨字段及状态规则见 Requirements 和领域源码。
- `VersionIn`：version: ge=1；`erp/backend/app/modules/rfq/api.py:21`。
- `ReasonIn`：reason: min_length=1, max_length=1000, pattern='\\S'；`erp/backend/app/modules/rfq/api.py:25`。
- `ScopeLine`：key: min_length=1, max_length=60, pattern='\\S'；product_id: gt=0；qty: gt=0, max_digits=20, decimal_places=6；specification: max_length=2000；`erp/backend/app/modules/rfq/api.py:29`。
- `ScopeIn`：title: min_length=1, max_length=200, pattern='\\S'；lines: min_length=1, max_length=200；note: max_length=2000；`erp/backend/app/modules/rfq/api.py:36`。
- `CreateIn`：code: min_length=1, max_length=60, pattern='\\S'；`erp/backend/app/modules/rfq/api.py:42`。
- `UpdateIn`：version: ge=1；`erp/backend/app/modules/rfq/api.py:46`。
- `TargetIn`：key: min_length=1, max_length=60；qty: gt=0, max_digits=20, decimal_places=6；`erp/backend/app/modules/rfq/api.py:50`。
- `QuoteLine`：source_key: min_length=1, max_length=60, pattern='\\S'；targets: min_length=1, max_length=200；uom_id: gt=0；unit_price: ge=0, max_digits=20, decimal_places=6；tax_id: gt=0；alternative: max_length=2000；`erp/backend/app/modules/rfq/api.py:55`。
- `FeeIn`：key: min_length=1, max_length=60, pattern='\\S'；name: min_length=1, max_length=200, pattern='\\S'；amount: ge=0, max_digits=20, decimal_places=6；product_id: gt=0；`erp/backend/app/modules/rfq/api.py:65`。
- `QuoteIn`：package_version: ge=1；partner_id: gt=0；currency_code: min_length=3, max_length=3；exchange_rate: gt=0, max_digits=20, decimal_places=10；payment_terms_days: ge=0, le=365；delivery_days: ge=0, le=3650；warranty: max_length=1000；deviations: max_length=2000；reference: max_length=80；lines: max_length=200；fees: max_length=50；`erp/backend/app/modules/rfq/api.py:72`。
- `AwardIn`：package_version: ge=1；quote_id: gt=0；reason: max_length=1000；lines: min_length=1, max_length=200；`erp/backend/app/modules/rfq/api.py:87`。
- `EstimateLine`：key: min_length=1, max_length=60；unit_amount: ge=0, max_digits=20, decimal_places=6；`erp/backend/app/modules/rfq/api.py:94`。
- `EstimateIn`：package_version: ge=1；currency_code: min_length=3, max_length=3；exchange_rate: gt=0, max_digits=20, decimal_places=10；reason: min_length=1, max_length=1000, pattern='\\S'；lines: min_length=1, max_length=200；`erp/backend/app/modules/rfq/api.py:99`。

#### Source index
服务、算法、公开契约、指标及历史保护的函数定位，供核对状态、精度、范围、跨模块条件和不可变事实。
- `erp/backend/app/modules/rfq/manifest.py`：`protect_history` (`erp/backend/app/modules/rfq/manifest.py:8`)，`protect_estimates` (`erp/backend/app/modules/rfq/manifest.py:36`)。
- `erp/backend/app/modules/rfq/service.py`：`lock` (`erp/backend/app/modules/rfq/service.py:19`)，`package_doc` (`erp/backend/app/modules/rfq/service.py:23`)，`package_out` (`erp/backend/app/modules/rfq/service.py:29`)，`require_version` (`erp/backend/app/modules/rfq/service.py:35`)，`unique` (`erp/backend/app/modules/rfq/service.py:40`)，`save_package` (`erp/backend/app/modules/rfq/service.py:45`)，`publish` (`erp/backend/app/modules/rfq/service.py:71`)，`derive` (`erp/backend/app/modules/rfq/service.py:83`)，`normalize` (`erp/backend/app/modules/rfq/service.py:98`)，`save_quote` (`erp/backend/app/modules/rfq/service.py:151`)，`quote_out` (`erp/backend/app/modules/rfq/service.py:168`)，`quote_rows` (`erp/backend/app/modules/rfq/service.py:172`)，`comparison` (`erp/backend/app/modules/rfq/service.py:180`)，`save_estimate` (`erp/backend/app/modules/rfq/service.py:206`)，`estimate_doc` (`erp/backend/app/modules/rfq/service.py:234`)，`estimate_out` (`erp/backend/app/modules/rfq/service.py:241`)，`submit_estimate` (`erp/backend/app/modules/rfq/service.py:245`)，`approve_estimate` (`erp/backend/app/modules/rfq/service.py:259`)，`reject_estimate` (`erp/backend/app/modules/rfq/service.py:268`)，`attachment_owner` (`erp/backend/app/modules/rfq/service.py:273`)，`qualified` (`erp/backend/app/modules/rfq/service.py:283`)，`save_award` (`erp/backend/app/modules/rfq/service.py:294`)，`award_doc` (`erp/backend/app/modules/rfq/service.py:336`)，`award_out` (`erp/backend/app/modules/rfq/service.py:343`)，`reserve` (`erp/backend/app/modules/rfq/service.py:349`)，`submit_award` (`erp/backend/app/modules/rfq/service.py:363`)，`approve` (`erp/backend/app/modules/rfq/service.py:376`)，`reject` (`erp/backend/app/modules/rfq/service.py:387`)，`convert_award` (`erp/backend/app/modules/rfq/service.py:393`)。

#### Existing tests
以下逐一列出已有领域/接口案例及断言数量。参数化案例运行数可能大于函数数；读取代码不等同执行通过。
- `test_rfq_keeps_missing_quotes_distinct_from_zero_and_retains_rounds`：`erp/backend/tests/test_rfq.py:32`；显式断言 5 条。
- `test_rfq_normalizes_units_currency_tax_and_unique_fees`：`erp/backend/tests/test_rfq.py:48`；显式断言 5 条。
- `test_rfq_unknown_tax_currency_and_deviations_block_unqualified_awards`：`erp/backend/tests/test_rfq.py:65`；显式断言 2 条。
- `test_rfq_rejects_inconsistent_base_currency_exchange_rate`：`erp/backend/tests/test_rfq.py:77`；显式断言 0 条。
- `test_rfq_conversion_does_not_reinterpret_a_frozen_currency_basis`：`erp/backend/tests/test_rfq.py:86`；显式断言 1 条。
- `test_rfq_published_scope_and_original_quotes_are_immutable`：`erp/backend/tests/test_rfq.py:96`；显式断言 2 条。
- `test_rfq_split_awards_reserve_scope_and_require_non_lowest_reason`：`erp/backend/tests/test_rfq.py:110`；显式断言 1 条。
- `test_rfq_award_replay_conversion_is_draft_only_and_scope_guarded`：`erp/backend/tests/test_rfq.py:124`；显式断言 3 条。
- `test_rfq_concurrent_awards_cannot_commit_the_same_scope_twice`：`erp/backend/tests/test_rfq.py:144`；显式断言 1 条。
- `test_rfq_approval_uses_approver_scope_without_requiring_writer_permission`：`erp/backend/tests/test_rfq.py:154`；显式断言 1 条。
- `test_rfq_expiry_invalid_mappings_and_stale_versions_are_guarded`：`erp/backend/tests/test_rfq.py:171`；显式断言 1 条。
- `test_rfq_fee_conversion_requires_mapping_and_never_loses_allocations`：`erp/backend/tests/test_rfq.py:185`；显式断言 2 条。
- `test_rfq_estimate_fill_is_approved_comparison_only_not_supplier_commitment`：`erp/backend/tests/test_rfq.py:197`；显式断言 4 条。
- `test_rfq_scope_attachments_freeze_at_publication_and_sensitive_quotes_are_guarded`：`erp/backend/tests/test_rfq.py:211`；显式断言 2 条。
- `test_rfq_awards_do_not_leak_hidden_product_costs_to_buyers`：`erp/backend/tests/test_rfq.py:223`；显式断言 3 条。
- `test_rfq_split_and_merged_supplier_lines_preserve_scope_allocations`：`erp/backend/tests/test_rfq.py:235`；显式断言 4 条。

#### Frontend evidence
- `erp/frontend/src/Rfq.test.tsx:1`；组件或浏览器行为案例，浏览器测试是否执行以验证记录为准。

### ROUTE
以下为本轮源码核对索引，不是新增运行时要求。测试名称证明已有测试案例及断言，不表示每一条 SHALL 都有独立测试；本轮执行结果统一记录在 `docs/OPENSPEC-BASELINE.md`。未单独测试的细节以源码证据为基线，后续修改必须补充针对性验证。
#### Module contract
- 声明证据：`erp/backend/app/modules/route/manifest.py:36`；版本 `1.0.0`；依赖 `{'MASTER': '>=1.0,<2.0'}`。
- 模块权限：`route.read`, `route.write`, `route.publish`, `route.execute`。敏感字段权限由 CORE 单独授予。
#### API surface
此表逐一列出声明入口和直接依赖权限；业务函数还可能要求字段权限、来源范围及状态。幂等列仅代表入口是否直接调用平台幂等包装；没有包装的接口不能套用统一幂等承诺。
| 方法 | 路径 | 直接权限 | 幂等包装 | 证据 |
|---|---|---|---|---|
| GET | `/api/v1/route/resources` | route.read | 否 | `erp/backend/app/modules/route/api.py:90` |
| POST | `/api/v1/route/resources` | route.read, route.write | 是 | `erp/backend/app/modules/route/api.py:101` |
| PUT | `/api/v1/route/resources/{ident}` | route.read, route.write | 是 | `erp/backend/app/modules/route/api.py:108` |
| GET | `/api/v1/route/revisions` | route.read | 否 | `erp/backend/app/modules/route/api.py:115` |
| POST | `/api/v1/route/revisions` | route.read, route.write | 是 | `erp/backend/app/modules/route/api.py:128` |
| GET | `/api/v1/route/revisions/{ident}` | route.read | 否 | `erp/backend/app/modules/route/api.py:133` |
| PUT | `/api/v1/route/revisions/{ident}` | route.read, route.write | 是 | `erp/backend/app/modules/route/api.py:138` |
| POST | `/api/v1/route/revisions/{ident}/submit` | route.read, route.write | 否 | `erp/backend/app/modules/route/api.py:149` |
| POST | `/api/v1/route/revisions/{ident}/derive` | route.read, route.write | 否 | `erp/backend/app/modules/route/api.py:154` |
| POST | `/api/v1/route/revisions/{ident}/retire` | route.read, route.publish | 否 | `erp/backend/app/modules/route/api.py:159` |
| GET | `/api/v1/route/executions` | route.read, mfg.read | 否 | `erp/backend/app/modules/route/api.py:164` |
| GET | `/api/v1/route/executions/{ident}` | route.read, mfg.read | 否 | `erp/backend/app/modules/route/api.py:174` |
| POST | `/api/v1/route/executions/{ident}/bind` | route.read, route.write, mfg.write | 是 | `erp/backend/app/modules/route/api.py:180` |
| POST | `/api/v1/route/executions/{ident}/report` | route.read, route.execute, mfg.execute | 否 | `erp/backend/app/modules/route/api.py:192` |
| POST | `/api/v1/route/executions/{ident}/reverse` | route.read, route.execute, mfg.execute | 否 | `erp/backend/app/modules/route/api.py:197` |
| GET | `/api/v1/route/load` | route.read, mfg.read | 否 | `erp/backend/app/modules/route/api.py:202` |

#### Input constraints
以下为 API 请求模型声明的字段范围、长度、精度和枚举索引；仅列显式声明约束，跨字段及状态规则见 Requirements 和领域源码。
- `VersionIn`：version: ge=1；`erp/backend/app/modules/route/api.py:21`。
- `ReasonIn`：reason: min_length=1, max_length=1000, pattern='\\S'；`erp/backend/app/modules/route/api.py:25`。
- `ResourceIn`：code: min_length=1, max_length=60, pattern='\\S'；name: min_length=1, max_length=200, pattern='\\S'；daily_minutes: gt=0, le=1440, max_digits=20, decimal_places=6；hourly_rate: ge=0, max_digits=20, decimal_places=6；`erp/backend/app/modules/route/api.py:29`。
- `ResourceUpdate`：version: ge=1；`erp/backend/app/modules/route/api.py:37`。
- `OperationIn`：key: min_length=1, max_length=60, pattern='\\S'；name: min_length=1, max_length=200, pattern='\\S'；resource_id: gt=0；setup_minutes: ge=0, max_digits=20, decimal_places=6；unit_minutes: ge=0, max_digits=20, decimal_places=6；`erp/backend/app/modules/route/api.py:41`。
- `RevisionIn`：operations: max_length=100；note: max_length=1000；`erp/backend/app/modules/route/api.py:49`。
- `CreateIn`：code: min_length=1, max_length=60, pattern='\\S'；product_id: gt=0；`erp/backend/app/modules/route/api.py:54`。
- `UpdateIn`：version: ge=1；`erp/backend/app/modules/route/api.py:59`。
- `BindIn`：revision_id: gt=0；order_version: ge=1；`erp/backend/app/modules/route/api.py:63`。
- `ReportIn`：operation_key: min_length=1, max_length=60；good_qty: ge=0, max_digits=20, decimal_places=6；scrap_qty: ge=0, max_digits=20, decimal_places=6；minutes: ge=0, max_digits=20, decimal_places=6；reason: max_length=1000；`erp/backend/app/modules/route/api.py:68`。
- `ReverseIn`：report_id: gt=0；`erp/backend/app/modules/route/api.py:85`。

#### Source index
服务、算法、公开契约、指标及历史保护的函数定位，供核对状态、精度、范围、跨模块条件和不可变事实。
- `erp/backend/app/modules/route/contracts.py`：`check_completion` (`erp/backend/app/modules/route/contracts.py:8`)，`technical_snapshot` (`erp/backend/app/modules/route/contracts.py:14`)，`labor_facts` (`erp/backend/app/modules/route/contracts.py:22`)。
- `erp/backend/app/modules/route/manifest.py`：`protect_history` (`erp/backend/app/modules/route/manifest.py:8`)。
- `erp/backend/app/modules/route/service.py`：`lock` (`erp/backend/app/modules/route/service.py:18`)，`revision_doc` (`erp/backend/app/modules/route/service.py:22`)，`revision_out` (`erp/backend/app/modules/route/service.py:28`)，`resource_out` (`erp/backend/app/modules/route/service.py:35`)，`save_resource` (`erp/backend/app/modules/route/service.py:39`)，`operations` (`erp/backend/app/modules/route/service.py:54`)，`save_revision` (`erp/backend/app/modules/route/service.py:69`)，`submit` (`erp/backend/app/modules/route/service.py:89`)，`approve` (`erp/backend/app/modules/route/service.py:99`)，`reject` (`erp/backend/app/modules/route/service.py:111`)，`derive` (`erp/backend/app/modules/route/service.py:116`)，`retire` (`erp/backend/app/modules/route/service.py:132`)，`basis` (`erp/backend/app/modules/route/service.py:142`)，`bind` (`erp/backend/app/modules/route/service.py:150`)，`execution_doc` (`erp/backend/app/modules/route/service.py:173`)，`facts` (`erp/backend/app/modules/route/service.py:179`)，`totals` (`erp/backend/app/modules/route/service.py:183`)，`execution_out` (`erp/backend/app/modules/route/service.py:196`)，`report` (`erp/backend/app/modules/route/service.py:206`)，`reverse` (`erp/backend/app/modules/route/service.py:236`)，`load` (`erp/backend/app/modules/route/service.py:256`)。

#### Existing tests
以下逐一列出已有领域/接口案例及断言数量。参数化案例运行数可能大于函数数；读取代码不等同执行通过。
- `test_route_publication_derivation_and_immutable_history`：`erp/backend/tests/test_route.py:28`；显式断言 3 条。
- `test_route_frozen_execution_sequence_and_completion_gate`：`erp/backend/tests/test_route.py:42`；显式断言 4 条。
- `test_route_report_replay_parallel_reversal_and_capacity`：`erp/backend/tests/test_route.py:67`；显式断言 5 条。
- `test_route_scrap_rework_permission_and_cost_masking`：`erp/backend/tests/test_route.py:93`；显式断言 3 条。
- `test_route_downstream_rework_replaces_scrap_without_erasing_scrap_history`：`erp/backend/tests/test_route.py:111`；显式断言 2 条。
- `test_route_rate_changes_do_not_reprice_published_or_bound_history`：`erp/backend/tests/test_route.py:125`；显式断言 2 条。
- `test_route_rejects_invalid_resources_and_product_mismatch`：`erp/backend/tests/test_route.py:141`；显式断言 0 条。

#### Frontend evidence
- `erp/frontend/src/Route.test.tsx:1`；组件或浏览器行为案例，浏览器测试是否执行以验证记录为准。

### SETTLE
以下为本轮源码核对索引，不是新增运行时要求。测试名称证明已有测试案例及断言，不表示每一条 SHALL 都有独立测试；本轮执行结果统一记录在 `docs/OPENSPEC-BASELINE.md`。未单独测试的细节以源码证据为基线，后续修改必须补充针对性验证。
#### Module contract
- 声明证据：`erp/backend/app/modules/settle/manifest.py:49`；版本 `1.0.0`；依赖 `{'MASTER': '>=1.0,<2.0'}`。
- 模块权限：`settle.read`, `settle.write`。敏感字段权限由 CORE 单独授予。
#### API surface
此表逐一列出声明入口和直接依赖权限；业务函数还可能要求字段权限、来源范围及状态。幂等列仅代表入口是否直接调用平台幂等包装；没有包装的接口不能套用统一幂等承诺。
| 方法 | 路径 | 直接权限 | 幂等包装 | 证据 |
|---|---|---|---|---|
| POST | `/api/v1/settle/manual` | settle.write, field.payment | 是 | `erp/backend/app/modules/settle/api.py:80` |
| POST | `/api/v1/settle/documents/{ident}/adjustments` | settle.write, field.payment | 是 | `erp/backend/app/modules/settle/api.py:85` |
| PUT | `/api/v1/settle/documents/{ident}/invoice` | settle.write, field.payment | 否 | `erp/backend/app/modules/settle/api.py:103` |
| GET | `/api/v1/settle/aging` | settle.read, field.payment | 否 | `erp/backend/app/modules/settle/api.py:108` |
| GET | `/api/v1/settle/sources` | settle.read | 否 | `erp/backend/app/modules/settle/api.py:115` |
| GET | `/api/v1/settle/documents` | settle.read | 否 | `erp/backend/app/modules/settle/api.py:126` |
| GET | `/api/v1/settle/documents/{ident}` | settle.read | 否 | `erp/backend/app/modules/settle/api.py:137` |
| POST | `/api/v1/settle/documents` | settle.write | 是 | `erp/backend/app/modules/settle/api.py:142` |
| POST | `/api/v1/settle/documents/{ident}/submit` | settle.write | 是 | `erp/backend/app/modules/settle/api.py:147` |
| POST | `/api/v1/settle/documents/{ident}/cancel` | settle.write, field.payment | 是 | `erp/backend/app/modules/settle/api.py:156` |
| GET | `/api/v1/settle/debts` | settle.read | 否 | `erp/backend/app/modules/settle/api.py:171` |
| GET | `/api/v1/settle/debts/{ident}` | settle.read | 否 | `erp/backend/app/modules/settle/api.py:185` |
| GET | `/api/v1/settle/payments` | settle.read | 否 | `erp/backend/app/modules/settle/api.py:192` |
| GET | `/api/v1/settle/payments/{ident}` | settle.read | 否 | `erp/backend/app/modules/settle/api.py:204` |
| POST | `/api/v1/settle/payments` | settle.write, field.payment | 是 | `erp/backend/app/modules/settle/api.py:211` |
| GET | `/api/v1/settle/allocations` | settle.read | 否 | `erp/backend/app/modules/settle/api.py:216` |
| POST | `/api/v1/settle/allocations` | settle.write, field.payment | 是 | `erp/backend/app/modules/settle/api.py:228` |
| POST | `/api/v1/settle/allocations/{ident}/reverse` | settle.write, field.payment | 是 | `erp/backend/app/modules/settle/api.py:233` |

#### Input constraints
以下为 API 请求模型声明的字段范围、长度、精度和枚举索引；仅列显式声明约束，跨字段及状态规则见 Requirements 和领域源码。
- `ActionIn`：version: ge=1；`erp/backend/app/modules/settle/api.py:21`。
- `ReasonIn`：reason: min_length=1, max_length=1000, pattern='\\S'；`erp/backend/app/modules/settle/api.py:25`。
- `DocumentIn`：source_line_ids: min_length=1, max_length=500；invoice_number: min_length=1, max_length=80, pattern='\\S'；note: max_length=2000；`erp/backend/app/modules/settle/api.py:30`。
- `PaymentIn`：side: Literal['AR', 'AP']；kind: Literal['payment', 'advance', 'deposit', 'refund']；currency_code: min_length=3, max_length=3；amount: gt=0, max_digits=20, decimal_places=4；reference: min_length=1, max_length=80, pattern='\\S'；reason: min_length=1, max_length=1000, pattern='\\S'；`erp/backend/app/modules/settle/api.py:38`。
- `AllocationIn`：amount: gt=0, max_digits=20, decimal_places=4；reason: min_length=1, max_length=1000, pattern='\\S'；`erp/backend/app/modules/settle/api.py:50`。
- `ManualIn`：side: Literal['AR', 'AP']；currency_code: min_length=3, max_length=3；amount: max_digits=20, decimal_places=4；origin_type: pattern='^external\\.[a-z0-9_.]{2,70}$', max_length=80；origin_id: ge=1；reference: min_length=1, max_length=80, pattern='\\S'；reason: min_length=1, max_length=1000, pattern='\\S'；`erp/backend/app/modules/settle/api.py:59`。
- `AdjustmentIn`：amount: max_digits=20, decimal_places=4；origin_id: ge=1；reference: min_length=1, max_length=80, pattern='\\S'；reason: min_length=1, max_length=1000, pattern='\\S'；`erp/backend/app/modules/settle/api.py:72`。
- `InvoiceLineIn`：qty: max_digits=20, decimal_places=6；unit_price: ge=0, max_digits=20, decimal_places=6；tax_rate: ge=0, le=100, max_digits=8, decimal_places=4；`erp/backend/app/modules/settle/api.py:89`。
- `InvoiceIn`：number: min_length=1, max_length=80, pattern='\\S'；lines: min_length=1, max_length=500；`erp/backend/app/modules/settle/api.py:96`。
- `CancelIn`：reason: min_length=1, max_length=1000, pattern='\\S'；`erp/backend/app/modules/settle/api.py:151`。

#### Source index
服务、算法、公开契约、指标及历史保护的函数定位，供核对状态、精度、范围、跨模块条件和不可变事实。
- `erp/backend/app/modules/settle/dashboard.py`：`collect` (`erp/backend/app/modules/settle/dashboard.py:13`)。
- `erp/backend/app/modules/settle/manifest.py`：`immutable_facts` (`erp/backend/app/modules/settle/manifest.py:8`)，`protect_documents` (`erp/backend/app/modules/settle/manifest.py:15`)，`manual_origins` (`erp/backend/app/modules/settle/manifest.py:42`)。
- `erp/backend/app/modules/settle/service.py`：`money_out` (`erp/backend/app/modules/settle/service.py:20`)，`consume_source` (`erp/backend/app/modules/settle/service.py:24`)，`source_lines` (`erp/backend/app/modules/settle/service.py:51`)，`source_out` (`erp/backend/app/modules/settle/service.py:55`)，`settlement_doc` (`erp/backend/app/modules/settle/service.py:64`)，`settlement_out` (`erp/backend/app/modules/settle/service.py:70`)，`create_settlement` (`erp/backend/app/modules/settle/service.py:81`)，`submit_settlement` (`erp/backend/app/modules/settle/service.py:116`)，`approve_settlement` (`erp/backend/app/modules/settle/service.py:142`)，`reject_settlement` (`erp/backend/app/modules/settle/service.py:169`)，`effective_allocations` (`erp/backend/app/modules/settle/service.py:176`)，`allocated` (`erp/backend/app/modules/settle/service.py:185`)，`debt_balance` (`erp/backend/app/modules/settle/service.py:196`)，`debt_out` (`erp/backend/app/modules/settle/service.py:203`)，`refunded` (`erp/backend/app/modules/settle/service.py:211`)，`payment_available` (`erp/backend/app/modules/settle/service.py:218`)，`payment_out` (`erp/backend/app/modules/settle/service.py:224`)，`validate_amount` (`erp/backend/app/modules/settle/service.py:232`)，`create_payment` (`erp/backend/app/modules/settle/service.py:237`)，`lock_resources` (`erp/backend/app/modules/settle/service.py:265`)，`allocation_out` (`erp/backend/app/modules/settle/service.py:276`)，`create_allocation` (`erp/backend/app/modules/settle/service.py:282`)，`reverse_allocation` (`erp/backend/app/modules/settle/service.py:309`)，`attachment_owner` (`erp/backend/app/modules/settle/service.py:325`)，`payment_attachment_owner` (`erp/backend/app/modules/settle/service.py:330`)，`invoice_match` (`erp/backend/app/modules/settle/service.py:335`)，`save_invoice` (`erp/backend/app/modules/settle/service.py:359`)，`approve_variance` (`erp/backend/app/modules/settle/service.py:394`)，`create_manual` (`erp/backend/app/modules/settle/service.py:403`)，`create_adjustment` (`erp/backend/app/modules/settle/service.py:431`)，`aging` (`erp/backend/app/modules/settle/service.py:440`)。

#### Existing tests
以下逐一列出已有领域/接口案例及断言数量。参数化案例运行数可能大于函数数；读取代码不等同执行通过。
- `test_receipt_creates_one_source_draft_not_an_automatic_debt`：`erp/backend/tests/test_settle.py:46`；显式断言 7 条。
- `test_partial_payment_allocation_and_reversal_preserve_cash`：`erp/backend/tests/test_settle.py:68`；显式断言 6 条。
- `test_prepaid_payment_cannot_cross_partner_or_currency`：`erp/backend/tests/test_settle.py:88`；显式断言 1 条。
- `test_three_way_quantity_difference_blocks_settlement`：`erp/backend/tests/test_settle.py:108`；显式断言 3 条。
- `test_price_variance_needs_approval_and_posts_only_difference`：`erp/backend/tests/test_settle.py:120`；显式断言 4 条。
- `test_return_credit_can_offset_or_refund_without_changing_original_cash`：`erp/backend/tests/test_settle.py:148`；显式断言 3 条。
- `test_aging_uses_due_date_and_reversal_effective_date`：`erp/backend/tests/test_settle.py:166`；显式断言 2 条。
- `test_concurrent_allocations_cannot_over_apply_payment`：`erp/backend/tests/test_settle.py:182`；显式断言 2 条。
- `test_refunded_advance_is_not_available_for_allocation`：`erp/backend/tests/test_settle.py:211`；显式断言 2 条。
- `test_payment_idempotency_and_duplicate_bank_reference`：`erp/backend/tests/test_settle.py:225`；显式断言 1 条。
- `test_posted_financial_facts_cannot_be_updated_in_database`：`erp/backend/tests/test_settle.py:234`；显式断言 0 条。
- `test_settlement_without_payment_permission_is_masked`：`erp/backend/tests/test_settle.py:248`；显式断言 2 条。
- `test_manual_settlement_requires_evidence_and_unique_external_origin`：`erp/backend/tests/test_settle.py:264`；显式断言 2 条。
- `test_linked_settlement_adjustment_does_not_overwrite_paid_debt`：`erp/backend/tests/test_settle.py:278`；显式断言 4 条。
- `test_future_financial_mutations_are_rejected`：`erp/backend/tests/test_settle.py:295`；显式断言 0 条。

#### Frontend evidence
- `erp/frontend/src/Settle.test.tsx:1`；组件或浏览器行为案例，浏览器测试是否执行以验证记录为准。
- `erp/frontend/e2e.spec.ts:1`；组件或浏览器行为案例，浏览器测试是否执行以验证记录为准。

### STOCK
以下为本轮源码核对索引，不是新增运行时要求。测试名称证明已有测试案例及断言，不表示每一条 SHALL 都有独立测试；本轮执行结果统一记录在 `docs/OPENSPEC-BASELINE.md`。未单独测试的细节以源码证据为基线，后续修改必须补充针对性验证。
#### Module contract
- 声明证据：`erp/backend/app/modules/stock/manifest.py:39`；版本 `1.1.0`；依赖 `{'MASTER': '>=1.0,<2.0'}`。
- 模块权限：`stock.read`, `stock.write`, `stock.approve`。敏感字段权限由 CORE 单独授予。
#### API surface
此表逐一列出声明入口和直接依赖权限；业务函数还可能要求字段权限、来源范围及状态。幂等列仅代表入口是否直接调用平台幂等包装；没有包装的接口不能套用统一幂等承诺。
| 方法 | 路径 | 直接权限 | 幂等包装 | 证据 |
|---|---|---|---|---|
| GET | `/api/v1/stock/warehouses` | stock.read | 否 | `erp/backend/app/modules/stock/api.py:35` |
| POST | `/api/v1/stock/warehouses` | stock.write, stock.approve | 否 | `erp/backend/app/modules/stock/api.py:40` |
| PUT | `/api/v1/stock/warehouses/{ident}` | stock.write, stock.approve | 否 | `erp/backend/app/modules/stock/api.py:49` |
| GET | `/api/v1/stock/locations` | stock.read | 否 | `erp/backend/app/modules/stock/api.py:92` |
| POST | `/api/v1/stock/locations` | stock.write, stock.approve | 否 | `erp/backend/app/modules/stock/api.py:100` |
| PUT | `/api/v1/stock/locations/{ident}` | stock.write, stock.approve | 否 | `erp/backend/app/modules/stock/api.py:110` |
| GET | `/api/v1/stock/balances` | stock.read | 否 | `erp/backend/app/modules/stock/api.py:157` |
| GET | `/api/v1/stock/balances/export` | stock.read, data.export | 否 | `erp/backend/app/modules/stock/api.py:163` |
| GET | `/api/v1/stock/valuations` | stock.read, field.cost | 否 | `erp/backend/app/modules/stock/api.py:173` |
| GET | `/api/v1/stock/lots` | stock.read | 否 | `erp/backend/app/modules/stock/api.py:185` |
| GET | `/api/v1/stock/moves` | stock.read | 否 | `erp/backend/app/modules/stock/api.py:191` |
| GET | `/api/v1/stock/transfers` | stock.read | 否 | `erp/backend/app/modules/stock/api.py:238` |
| GET | `/api/v1/stock/transfers/{ident}` | stock.read | 否 | `erp/backend/app/modules/stock/api.py:248` |
| POST | `/api/v1/stock/transfers` | stock.write | 是 | `erp/backend/app/modules/stock/api.py:253` |
| PUT | `/api/v1/stock/transfers/{ident}` | stock.write | 否 | `erp/backend/app/modules/stock/api.py:258` |
| POST | `/api/v1/stock/transfers/{ident}/post` | stock.write | 是 | `erp/backend/app/modules/stock/api.py:265` |
| POST | `/api/v1/stock/transfers/{ident}/reverse` | stock.approve | 是 | `erp/backend/app/modules/stock/api.py:270` |
| POST | `/api/v1/stock/transfers/{ident}/cancel` | stock.write | 是 | `erp/backend/app/modules/stock/api.py:275` |
| GET | `/api/v1/stock/counts` | stock.read | 否 | `erp/backend/app/modules/stock/api.py:304` |
| GET | `/api/v1/stock/counts/{ident}` | stock.read | 否 | `erp/backend/app/modules/stock/api.py:311` |
| POST | `/api/v1/stock/counts` | stock.write | 是 | `erp/backend/app/modules/stock/api.py:316` |
| PUT | `/api/v1/stock/counts/{ident}` | stock.write | 否 | `erp/backend/app/modules/stock/api.py:321` |
| POST | `/api/v1/stock/counts/{ident}/submit` | stock.write | 是 | `erp/backend/app/modules/stock/api.py:326` |
| POST | `/api/v1/stock/counts/{ident}/cancel` | stock.write | 是 | `erp/backend/app/modules/stock/api.py:331` |

#### Input constraints
以下为 API 请求模型声明的字段范围、长度、精度和枚举索引；仅列显式声明约束，跨字段及状态规则见 Requirements 和领域源码。
- `WarehouseIn`：code: min_length=1, max_length=20；name: min_length=1, max_length=120；`erp/backend/app/modules/stock/api.py:22`。
- `LocationIn`：code: min_length=1, max_length=40；name: min_length=1, max_length=120；kind: Literal['internal', 'quality', 'transit', 'supplier', 'customer', 'adjustment', 'scrap', 'production', 'subcontract']；`erp/backend/app/modules/stock/api.py:59`。
- `TransferLineIn`：qty: gt=0, max_digits=20, decimal_places=6；lot_code: max_length=60；unit_cost: ge=0, max_digits=20, decimal_places=6；note: max_length=200；`erp/backend/app/modules/stock/api.py:211`。
- `TransferIn`：kind: Literal['opening', 'internal', 'scrap', 'quality', 'release']；note: max_length=2000；lines: min_length=1, max_length=500；`erp/backend/app/modules/stock/api.py:219`。
- `ActionIn`：version: ge=1；`erp/backend/app/modules/stock/api.py:229`。
- `ReasonIn`：reason: min_length=1, max_length=1000, pattern='\\S'；`erp/backend/app/modules/stock/api.py:233`。
- `CountIn`：product_ids: max_length=500；note: max_length=2000；`erp/backend/app/modules/stock/api.py:287`。
- `CountLineIn`：counted_qty: ge=0, max_digits=20, decimal_places=6；`erp/backend/app/modules/stock/api.py:293`。
- `CountUpdateIn`：note: max_length=2000；lines: max_length=5000；`erp/backend/app/modules/stock/api.py:298`。

#### Source index
服务、算法、公开契约、指标及历史保护的函数定位，供核对状态、精度、范围、跨模块条件和不可变事实。
- `erp/backend/app/modules/stock/contracts.py`：`lock_stock` (`erp/backend/app/modules/stock/contracts.py:12`)，`stock_location` (`erp/backend/app/modules/stock/contracts.py:16`)，`virtual_location` (`erp/backend/app/modules/stock/contracts.py:20`)，`location_snapshot` (`erp/backend/app/modules/stock/contracts.py:24`)，`subcontract_location` (`erp/backend/app/modules/stock/contracts.py:29`)，`availability` (`erp/backend/app/modules/stock/contracts.py:43`)，`planning_stock` (`erp/backend/app/modules/stock/contracts.py:49`)，`move_out` (`erp/backend/app/modules/stock/contracts.py:63`)，`movement` (`erp/backend/app/modules/stock/contracts.py:68`)，`inspection_source` (`erp/backend/app/modules/stock/contracts.py:75`)，`post_stock` (`erp/backend/app/modules/stock/contracts.py:103`)，`return_stock` (`erp/backend/app/modules/stock/contracts.py:121`)，`disposition_stock` (`erp/backend/app/modules/stock/contracts.py:131`)，`reserve_stock` (`erp/backend/app/modules/stock/contracts.py:139`)，`release_stock` (`erp/backend/app/modules/stock/contracts.py:145`)，`reservation_qty` (`erp/backend/app/modules/stock/contracts.py:149`)，`consume` (`erp/backend/app/modules/stock/contracts.py:153`)。
- `erp/backend/app/modules/stock/dashboard.py`：`collect` (`erp/backend/app/modules/stock/dashboard.py:12`)。
- `erp/backend/app/modules/stock/engine.py`：`InsufficientStock` (`erp/backend/app/modules/stock/engine.py:16`)，`lock_products` (`erp/backend/app/modules/stock/engine.py:24`)，`location` (`erp/backend/app/modules/stock/engine.py:34`)，`location_by_kind` (`erp/backend/app/modules/stock/engine.py:41`)，`default_location` (`erp/backend/app/modules/stock/engine.py:48`)，`ensure_lot` (`erp/backend/app/modules/stock/engine.py:58`)，`find_lot` (`erp/backend/app/modules/stock/engine.py:66`)，`_quant` (`erp/backend/app/modules/stock/engine.py:73`)，`on_hand` (`erp/backend/app/modules/stock/engine.py:83`)，`reserved` (`erp/backend/app/modules/stock/engine.py:94`)，`_check_qty` (`erp/backend/app/modules/stock/engine.py:103`)，`post_move` (`erp/backend/app/modules/stock/engine.py:112`)，`reverse_move` (`erp/backend/app/modules/stock/engine.py:202`)，`reserve` (`erp/backend/app/modules/stock/engine.py:216`)，`active_reservations` (`erp/backend/app/modules/stock/engine.py:238`)，`release` (`erp/backend/app/modules/stock/engine.py:248`)。
- `erp/backend/app/modules/stock/manifest.py`：`seed_locations` (`erp/backend/app/modules/stock/manifest.py:10`)，`seed_production` (`erp/backend/app/modules/stock/manifest.py:21`)，`immutable_ledger` (`erp/backend/app/modules/stock/manifest.py:25`)，`transfer_attachment` (`erp/backend/app/modules/stock/manifest.py:31`)，`count_attachment` (`erp/backend/app/modules/stock/manifest.py:35`)。
- `erp/backend/app/modules/stock/service.py`：`transfer_out` (`erp/backend/app/modules/stock/service.py:17`)，`transfer_doc` (`erp/backend/app/modules/stock/service.py:27`)，`save_transfer` (`erp/backend/app/modules/stock/service.py:33`)，`post_transfer` (`erp/backend/app/modules/stock/service.py:76`)，`reverse_transfer` (`erp/backend/app/modules/stock/service.py:100`)，`count_out` (`erp/backend/app/modules/stock/service.py:116`)，`count_doc` (`erp/backend/app/modules/stock/service.py:126`)，`create_count` (`erp/backend/app/modules/stock/service.py:132`)，`update_count` (`erp/backend/app/modules/stock/service.py:165`)，`validate_count` (`erp/backend/app/modules/stock/service.py:183`)，`submit_count` (`erp/backend/app/modules/stock/service.py:202`)，`approve_count` (`erp/backend/app/modules/stock/service.py:214`)，`reject_count` (`erp/backend/app/modules/stock/service.py:232`)，`attachment_owner` (`erp/backend/app/modules/stock/service.py:238`)。

#### Existing tests
以下逐一列出已有领域/接口案例及断言数量。参数化案例运行数可能大于函数数；读取代码不等同执行通过。
- `test_stock_opening_transfer_and_ledger`：`erp/backend/tests/test_stock.py:39`；显式断言 5 条。
- `test_stock_moving_average_and_reversal`：`erp/backend/tests/test_stock.py:54`；显式断言 2 条。
- `test_count_stale_snapshot_is_blocked`：`erp/backend/tests/test_stock.py:68`；显式断言 2 条。
- `test_count_posts_approved_difference`：`erp/backend/tests/test_stock.py:80`；显式断言 3 条。
- `test_count_pending_policy_prevents_direct_post`：`erp/backend/tests/test_stock.py:93`；显式断言 5 条。
- `test_stock_cost_hidden_and_opening_requires_cost_permission`：`erp/backend/tests/test_stock.py:114`；显式断言 2 条。
- `test_stock_lot_and_service_guards`：`erp/backend/tests/test_stock.py:126`；显式断言 0 条。
- `test_concurrent_reservations_and_consumption`：`erp/backend/tests/test_stock.py:143`；显式断言 2 条。
- `test_concurrent_outbound_moves_never_overdraw`：`erp/backend/tests/test_stock.py:176`；显式断言 2 条。
- `test_stock_rejects_negative_cost_and_inactive_location`：`erp/backend/tests/test_stock.py:201`；显式断言 0 条。
- `test_stock_transfer_is_idempotent_and_posted_lines_are_immutable`：`erp/backend/tests/test_stock.py:219`；显式断言 3 条。
- `test_public_stock_contract_consumes_reserved_stock_once`：`erp/backend/tests/test_stock.py:233`；显式断言 5 条。
- `test_ledger_value_reconciles_after_last_unit_is_consumed`：`erp/backend/tests/test_stock.py:257`；显式断言 3 条。
- `test_original_cost_return_never_silently_erases_negative_valuation`：`erp/backend/tests/test_stock.py:276`；显式断言 2 条。
- `test_release_locks_products_before_reservations`：`erp/backend/tests/test_stock.py:294`；显式断言 2 条。
- `test_stock_ledger_rejects_direct_update`：`erp/backend/tests/test_stock.py:316`；显式断言 1 条。
- `test_subcontract_custody_preserves_company_value_and_is_not_available`：`erp/backend/tests/test_stock_contracts.py:12`；显式断言 6 条。
- `test_subcontract_custody_rejects_changed_location_and_missing_permission`：`erp/backend/tests/test_stock_contracts.py:34`；显式断言 1 条。

#### Frontend evidence
- `erp/frontend/src/Stock.test.tsx:1`；组件或浏览器行为案例，浏览器测试是否执行以验证记录为准。
- `erp/frontend/e2e.spec.ts:1`；组件或浏览器行为案例，浏览器测试是否执行以验证记录为准。

### SUBCON
以下为本轮源码核对索引，不是新增运行时要求。测试名称证明已有测试案例及断言，不表示每一条 SHALL 都有独立测试；本轮执行结果统一记录在 `docs/OPENSPEC-BASELINE.md`。未单独测试的细节以源码证据为基线，后续修改必须补充针对性验证。
#### Module contract
- 声明证据：`erp/backend/app/modules/subcon/manifest.py:25`；版本 `1.0.0`；依赖 `{'PURCHASE': '>=1.0,<2.0', 'STOCK': '>=1.0,<2.0'}`。
- 模块权限：`subcon.read`, `subcon.write`, `subcon.execute`, `subcon.approve`。敏感字段权限由 CORE 单独授予。
#### API surface
此表逐一列出声明入口和直接依赖权限；业务函数还可能要求字段权限、来源范围及状态。幂等列仅代表入口是否直接调用平台幂等包装；没有包装的接口不能套用统一幂等承诺。
| 方法 | 路径 | 直接权限 | 幂等包装 | 证据 |
|---|---|---|---|---|
| GET | `/api/v1/subcon/tasks` | subcon.read | 否 | `erp/backend/app/modules/subcon/api.py:80` |
| GET | `/api/v1/subcon/tasks/{ident}` | subcon.read | 否 | `erp/backend/app/modules/subcon/api.py:92` |
| POST | `/api/v1/subcon/tasks` | subcon.write, stock.read, stock.write, purchase.read, field.quote | 是 | `erp/backend/app/modules/subcon/api.py:97` |
| POST | `/api/v1/subcon/tasks/{ident}/submit` | subcon.write, purchase.read, field.quote | 否 | `erp/backend/app/modules/subcon/api.py:108` |
| POST | `/api/v1/subcon/tasks/{ident}/send` | subcon.execute, stock.write | 否 | `erp/backend/app/modules/subcon/api.py:114` |
| POST | `/api/v1/subcon/tasks/{ident}/return-material` | subcon.execute, stock.write | 否 | `erp/backend/app/modules/subcon/api.py:119` |
| POST | `/api/v1/subcon/tasks/{ident}/loss` | subcon.execute, stock.write, subcon.approve | 否 | `erp/backend/app/modules/subcon/api.py:124` |
| POST | `/api/v1/subcon/tasks/{ident}/receive` | subcon.execute, stock.write, purchase.receive, field.quote | 否 | `erp/backend/app/modules/subcon/api.py:129` |
| POST | `/api/v1/subcon/tasks/{ident}/close` | subcon.execute | 否 | `erp/backend/app/modules/subcon/api.py:135` |
| POST | `/api/v1/subcon/tasks/{ident}/cancel` | subcon.write | 否 | `erp/backend/app/modules/subcon/api.py:140` |

#### Input constraints
以下为 API 请求模型声明的字段范围、长度、精度和枚举索引；仅列显式声明约束，跨字段及状态规则见 Requirements 和领域源码。
- `MaterialIn`：product_id: gt=0；qty: gt=0, max_digits=20, decimal_places=6；ownership: Literal['company', 'supplier']；`erp/backend/app/modules/subcon/api.py:22`。
- `TaskIn`：partner_id: gt=0；product_id: gt=0；qty: gt=0, max_digits=20, decimal_places=6；location_id: gt=0；purchase_order_id: gt=0；purchase_order_line_id: gt=0；service_qty: gt=0, max_digits=20, decimal_places=6；reference: min_length=1, max_length=200, pattern='\\S'；note: max_length=2000；materials: min_length=1, max_length=200；`erp/backend/app/modules/subcon/api.py:28`。
- `VersionIn`：version: ge=1；`erp/backend/app/modules/subcon/api.py:42`。
- `ReasonIn`：reason: min_length=1, max_length=1000, pattern='\\S'；`erp/backend/app/modules/subcon/api.py:46`。
- `SendIn`：material_id: gt=0；qty: gt=0, max_digits=20, decimal_places=6；lot_code: min_length=1, max_length=60, pattern='\\S'；`erp/backend/app/modules/subcon/api.py:50`。
- `LossIn`：reason: min_length=1, max_length=1000, pattern='\\S'；`erp/backend/app/modules/subcon/api.py:56`。
- `ReturnIn`：send_id: gt=0；qty: gt=0, max_digits=20, decimal_places=6；`erp/backend/app/modules/subcon/api.py:60`。
- `ConsumptionIn`：material_id: gt=0；qty: ge=0, max_digits=20, decimal_places=6；lot_code: min_length=1, max_length=60, pattern='\\S'；`erp/backend/app/modules/subcon/api.py:65`。
- `ReceiptIn`：purchase_version: ge=1；qty: gt=0, max_digits=20, decimal_places=6；to_location_id: gt=0；lot_code: min_length=1, max_length=60, pattern='\\S'；consumption: min_length=1, max_length=200；`erp/backend/app/modules/subcon/api.py:71`。

#### Source index
服务、算法、公开契约、指标及历史保护的函数定位，供核对状态、精度、范围、跨模块条件和不可变事实。
- `erp/backend/app/modules/subcon/contracts.py`：`quality_receipt` (`erp/backend/app/modules/subcon/contracts.py:8`)，`cost_facts` (`erp/backend/app/modules/subcon/contracts.py:17`)。
- `erp/backend/app/modules/subcon/manifest.py`：`protect_history` (`erp/backend/app/modules/subcon/manifest.py:8`)。
- `erp/backend/app/modules/subcon/service.py`：`task_doc` (`erp/backend/app/modules/subcon/service.py:23`)，`materials` (`erp/backend/app/modules/subcon/service.py:29`)，`movements` (`erp/backend/app/modules/subcon/service.py:33`)，`receipts` (`erp/backend/app/modules/subcon/service.py:37`)，`totals` (`erp/backend/app/modules/subcon/service.py:41`)，`at_supplier` (`erp/backend/app/modules/subcon/service.py:46`)，`mask_task` (`erp/backend/app/modules/subcon/service.py:50`)，`task_out` (`erp/backend/app/modules/subcon/service.py:61`)，`product_basis` (`erp/backend/app/modules/subcon/service.py:79`)，`precision` (`erp/backend/app/modules/subcon/service.py:86`)，`usable_location` (`erp/backend/app/modules/subcon/service.py:91`)，`create_preflight` (`erp/backend/app/modules/subcon/service.py:98`)，`fee_preflight` (`erp/backend/app/modules/subcon/service.py:102`)，`valid_fee` (`erp/backend/app/modules/subcon/service.py:106`)，`create_task` (`erp/backend/app/modules/subcon/service.py:114`)，`commitment` (`erp/backend/app/modules/subcon/service.py:139`)，`approve_task` (`erp/backend/app/modules/subcon/service.py:151`)，`reject_task` (`erp/backend/app/modules/subcon/service.py:163`)，`prepare` (`erp/backend/app/modules/subcon/service.py:169`)，`submit` (`erp/backend/app/modules/subcon/service.py:177`)，`material_doc` (`erp/backend/app/modules/subcon/service.py:188`)，`custody` (`erp/backend/app/modules/subcon/service.py:195`)，`add_movement` (`erp/backend/app/modules/subcon/service.py:202`)，`send` (`erp/backend/app/modules/subcon/service.py:211`)，`return_material` (`erp/backend/app/modules/subcon/service.py:229`)，`consume_material` (`erp/backend/app/modules/subcon/service.py:249`)，`loss` (`erp/backend/app/modules/subcon/service.py:265`)，`receive` (`erp/backend/app/modules/subcon/service.py:274`)，`close` (`erp/backend/app/modules/subcon/service.py:321`)，`cancel` (`erp/backend/app/modules/subcon/service.py:331`)。

#### Existing tests
以下逐一列出已有领域/接口案例及断言数量。参数化案例运行数可能大于函数数；读取代码不等同执行通过。
- `test_subcontract_supply_partial_receipts_and_unused_return_have_single_cost_and_ap`：`erp/backend/tests/test_subcon.py:47`；显式断言 14 条。
- `test_subcontract_supplier_owned_material_never_creates_company_raw_inventory`：`erp/backend/tests/test_subcon.py:79`；显式断言 4 条。
- `test_subcontract_receipt_rejects_overclaim_and_stale_purchase_atomically`：`erp/backend/tests/test_subcon.py:91`；显式断言 6 条。
- `test_subcontract_loss_is_a_separate_real_fact_not_duplicate_receipt_cost`：`erp/backend/tests/test_subcon.py:109`；显式断言 3 条。
- `test_subcontract_quarantine_receipt_is_scoped_and_requires_quality_release`：`erp/backend/tests/test_subcon.py:121`；显式断言 4 条。
- `test_subcontract_replays_recheck_current_source_scope_and_mask_costs`：`erp/backend/tests/test_subcon.py:139`；显式断言 2 条。
- `test_subcontract_approved_basis_and_facts_are_immutable`：`erp/backend/tests/test_subcon.py:166`；显式断言 0 条。
- `test_subcontract_service_commitment_cannot_exceed_actual_purchase_line`：`erp/backend/tests/test_subcon.py:178`；显式断言 3 条。
- `test_subcontract_failed_consumption_rolls_back_service_receipt_and_ap`：`erp/backend/tests/test_subcon.py:188`；显式断言 7 条。
- `test_subcontract_partial_receipt_accepts_explicit_zero_for_unconsumed_material`：`erp/backend/tests/test_subcon.py:210`；显式断言 4 条。
- `test_subcontract_rejects_invalid_consumption_before_business_facts`：`erp/backend/tests/test_subcon.py:225`；显式断言 2 条。
- `test_subcontract_closure_preserves_unused_supply_until_returned`：`erp/backend/tests/test_subcon.py:236`；显式断言 3 条。
- `test_subcontract_cost_import_uses_consumption_loss_and_actual_fee_once`：`erp/backend/tests/test_subcon.py:248`；显式断言 6 条。
- `test_subcontract_cost_source_prefix_is_reserved`：`erp/backend/tests/test_subcon.py:274`；显式断言 1 条。
- `test_subcontract_cost_replay_rechecks_source_scope_without_quote_access`：`erp/backend/tests/test_subcon.py:280`；显式断言 3 条。

#### Frontend evidence
- `erp/frontend/src/Subcon.test.tsx:1`；组件或浏览器行为案例，浏览器测试是否执行以验证记录为准。
- `erp/frontend/subcon.e2e.spec.ts:1`；组件或浏览器行为案例，浏览器测试是否执行以验证记录为准。

### TRADE
以下为本轮源码核对索引，不是新增运行时要求。测试名称证明已有测试案例及断言，不表示每一条 SHALL 都有独立测试；本轮执行结果统一记录在 `docs/OPENSPEC-BASELINE.md`。未单独测试的细节以源码证据为基线，后续修改必须补充针对性验证。
#### Module contract
- 声明证据：`erp/backend/app/modules/trade/manifest.py:6`；版本 `1.0.0`；依赖 `{'MASTER': '>=1.0,<2.0', 'STOCK': '>=1.0,<2.0'}`。
- 模块权限：`trade.read`, `trade.write`, `trade.deliver`。敏感字段权限由 CORE 单独授予。
#### API surface
此表逐一列出声明入口和直接依赖权限；业务函数还可能要求字段权限、来源范围及状态。幂等列仅代表入口是否直接调用平台幂等包装；没有包装的接口不能套用统一幂等承诺。
| 方法 | 路径 | 直接权限 | 幂等包装 | 证据 |
|---|---|---|---|---|
| GET | `/api/v1/trade/sales` | trade.read | 否 | `erp/backend/app/modules/trade/api.py:52` |
| GET | `/api/v1/trade/sales/export` | trade.read, data.export | 否 | `erp/backend/app/modules/trade/api.py:66` |
| GET | `/api/v1/trade/sales/{ident}` | trade.read | 否 | `erp/backend/app/modules/trade/api.py:76` |
| POST | `/api/v1/trade/sales` | trade.write | 是 | `erp/backend/app/modules/trade/api.py:81` |
| PUT | `/api/v1/trade/sales/{ident}` | trade.write | 否 | `erp/backend/app/modules/trade/api.py:86` |
| POST | `/api/v1/trade/sales/{ident}/submit` | trade.write | 是 | `erp/backend/app/modules/trade/api.py:93` |
| POST | `/api/v1/trade/sales/{ident}/convert` | trade.write | 是 | `erp/backend/app/modules/trade/api.py:98` |
| POST | `/api/v1/trade/sales/{ident}/cancel-remaining` | trade.write | 是 | `erp/backend/app/modules/trade/api.py:103` |
| POST | `/api/v1/trade/sales/{ident}/cancel` | trade.write | 是 | `erp/backend/app/modules/trade/api.py:108` |
| POST | `/api/v1/trade/sales/{ident}/reserve` | trade.write | 是 | `erp/backend/app/modules/trade/api.py:122` |
| POST | `/api/v1/trade/sales/{ident}/deliveries` | trade.deliver | 是 | `erp/backend/app/modules/trade/api.py:147` |
| GET | `/api/v1/trade/deliveries` | trade.read | 否 | `erp/backend/app/modules/trade/api.py:152` |
| GET | `/api/v1/trade/deliveries/{ident}` | trade.read | 否 | `erp/backend/app/modules/trade/api.py:162` |
| POST | `/api/v1/trade/deliveries/{ident}/returns` | trade.deliver | 是 | `erp/backend/app/modules/trade/api.py:180` |
| GET | `/api/v1/trade/returns` | trade.read | 否 | `erp/backend/app/modules/trade/api.py:185` |
| GET | `/api/v1/trade/contracts` | trade.read | 否 | `erp/backend/app/modules/trade/api.py:204` |
| GET | `/api/v1/trade/contracts/{ident}` | trade.read | 否 | `erp/backend/app/modules/trade/api.py:216` |
| POST | `/api/v1/trade/contracts` | trade.write | 是 | `erp/backend/app/modules/trade/api.py:223` |
| PUT | `/api/v1/trade/contracts/{ident}` | trade.write | 否 | `erp/backend/app/modules/trade/api.py:228` |
| POST | `/api/v1/trade/contracts/{ident}/submit` | trade.write | 是 | `erp/backend/app/modules/trade/api.py:237` |
| POST | `/api/v1/trade/contracts/{ident}/cancel` | trade.write | 是 | `erp/backend/app/modules/trade/api.py:251` |

#### Input constraints
以下为 API 请求模型声明的字段范围、长度、精度和枚举索引；仅列显式声明约束，跨字段及状态规则见 Requirements 和领域源码。
- `SaleLineIn`：qty: gt=0, max_digits=20, decimal_places=6；unit_price: ge=0, max_digits=20, decimal_places=6；`erp/backend/app/modules/trade/api.py:22`。
- `SaleIn`：kind: Literal['quote', 'order']；currency_code: min_length=3, max_length=3；customer_reference: max_length=80；payment_terms_days: ge=0, le=365；note: max_length=2000；lines: min_length=1, max_length=500；`erp/backend/app/modules/trade/api.py:29`。
- `ActionIn`：version: ge=1；`erp/backend/app/modules/trade/api.py:43`。
- `ReasonIn`：reason: min_length=1, max_length=1000, pattern='\\S'；`erp/backend/app/modules/trade/api.py:47`。
- `DeliveryLineIn`：qty: gt=0, max_digits=20, decimal_places=6；lot_code: max_length=60；`erp/backend/app/modules/trade/api.py:134`。
- `DeliveryIn`：note: max_length=2000；lines: min_length=1, max_length=500；`erp/backend/app/modules/trade/api.py:140`。
- `ReturnLineIn`：qty: gt=0, max_digits=20, decimal_places=6；`erp/backend/app/modules/trade/api.py:168`。
- `ReturnIn`：disposition: Literal['replace', 'close']；reason: min_length=1, max_length=1000, pattern='\\S'；lines: min_length=1, max_length=500；`erp/backend/app/modules/trade/api.py:173`。
- `ContractIn`：kind: Literal['sales', 'purchase']；title: min_length=1, max_length=200；currency_code: min_length=3, max_length=3；payment_terms_days: ge=0, le=365；terms: max_length=10000；`erp/backend/app/modules/trade/api.py:191`。

#### Source index
服务、算法、公开契约、指标及历史保护的函数定位，供核对状态、精度、范围、跨模块条件和不可变事实。
- `erp/backend/app/modules/trade/contracts.py`：`contract_snapshot` (`erp/backend/app/modules/trade/contracts.py:7`)，`scoped_contract_snapshot` (`erp/backend/app/modules/trade/contracts.py:21`)，`planning_demands` (`erp/backend/app/modules/trade/contracts.py:29`)，`create_contract_draft` (`erp/backend/app/modules/trade/contracts.py:47`)，`available_contracts` (`erp/backend/app/modules/trade/contracts.py:54`)。
- `erp/backend/app/modules/trade/dashboard.py`：`collect` (`erp/backend/app/modules/trade/dashboard.py:14`)。
- `erp/backend/app/modules/trade/service.py`：`sale_lines` (`erp/backend/app/modules/trade/service.py:18`)，`remaining` (`erp/backend/app/modules/trade/service.py:22`)，`sale_doc` (`erp/backend/app/modules/trade/service.py:26`)，`sale_out` (`erp/backend/app/modules/trade/service.py:32`)，`amounts` (`erp/backend/app/modules/trade/service.py:47`)，`save_sale` (`erp/backend/app/modules/trade/service.py:53`)，`reserve_remaining` (`erp/backend/app/modules/trade/service.py:101`)，`approve_sale` (`erp/backend/app/modules/trade/service.py:112`)，`reject_sale` (`erp/backend/app/modules/trade/service.py:127`)，`submit_sale` (`erp/backend/app/modules/trade/service.py:133`)，`refresh_status` (`erp/backend/app/modules/trade/service.py:143`)，`convert_quote` (`erp/backend/app/modules/trade/service.py:151`)，`delivery_out` (`erp/backend/app/modules/trade/service.py:171`)，`emit_source` (`erp/backend/app/modules/trade/service.py:184`)，`source_line` (`erp/backend/app/modules/trade/service.py:191`)，`deliver` (`erp/backend/app/modules/trade/service.py:198`)，`return_out` (`erp/backend/app/modules/trade/service.py:243`)，`return_delivery` (`erp/backend/app/modules/trade/service.py:250`)，`cancel_remaining` (`erp/backend/app/modules/trade/service.py:304`)，`contract_out` (`erp/backend/app/modules/trade/service.py:319`)，`save_contract` (`erp/backend/app/modules/trade/service.py:325`)，`approve_contract` (`erp/backend/app/modules/trade/service.py:345`)，`reject_contract` (`erp/backend/app/modules/trade/service.py:353`)，`sale_attachment` (`erp/backend/app/modules/trade/service.py:359`)，`contract_attachment` (`erp/backend/app/modules/trade/service.py:369`)。

#### Existing tests
以下逐一列出已有领域/接口案例及断言数量。参数化案例运行数可能大于函数数；读取代码不等同执行通过。
- `test_sales_delivery_return_close_and_cancel_remaining`：`erp/backend/tests/test_trade.py:35`；显式断言 9 条。
- `test_sales_return_for_replacement_reopens_demand`：`erp/backend/tests/test_trade.py:63`；显式断言 4 条。
- `test_quote_conversion_keeps_snapshots_and_is_idempotent`：`erp/backend/tests/test_trade.py:78`；显式断言 2 条。
- `test_sales_scope_and_price_masking`：`erp/backend/tests/test_trade.py:89`；显式断言 3 条。
- `test_sales_overship_and_duplicate_delivery_are_blocked`：`erp/backend/tests/test_trade.py:104`；显式断言 2 条。
- `test_sales_service_delivery_has_no_inventory`：`erp/backend/tests/test_trade.py:119`；显式断言 2 条。
- `test_contract_public_snapshot_validates_supplier`：`erp/backend/tests/test_trade.py:127`；显式断言 2 条。
- `test_delivery_releases_reservation_when_picking_another_bin`：`erp/backend/tests/test_trade.py:143`；显式断言 2 条。
- `test_partial_deliveries_preserve_currency_rounding`：`erp/backend/tests/test_trade.py:155`；显式断言 1 条。
- `test_contract_terms_are_hidden_from_warehouse`：`erp/backend/tests/test_trade.py:167`；显式断言 1 条。

#### Frontend evidence
- `erp/frontend/src/Orders.test.tsx:1`；组件或浏览器行为案例，浏览器测试是否执行以验证记录为准。
- `erp/frontend/src/Contracts.test.tsx:1`；组件或浏览器行为案例，浏览器测试是否执行以验证记录为准。
- `erp/frontend/e2e.spec.ts:1`；组件或浏览器行为案例，浏览器测试是否执行以验证记录为准。


## Query and version evidence

以下补充各 API 的 GET 查询参数及直接版本检查入口；模型 body.version 的领域检查仍以函数索引为准，未直接检查的接口不作统一版本承诺。

### ANALYTICS

- `themes`：查询/路径参数 无；`erp/backend/app/modules/analytics/api.py:41`。
- `overview`：查询/路径参数 theme: str | None；`erp/backend/app/modules/analytics/api.py:49`。
- `export`：查询/路径参数 theme: str | None；`erp/backend/app/modules/analytics/api.py:54`。

### BOM

- `list_revisions`：查询/路径参数 q: str | None；product_id: int | None；bom_id: int | None；status: str | None；limit: int；offset: int；`erp/backend/app/modules/bom/api.py:74`。
- `activity`：查询/路径参数 params: Annotated[ActivityIn, Query()]；`erp/backend/app/modules/bom/api.py:114`。
- `activity_export`：查询/路径参数 params: Annotated[ActivityIn, Query()]；`erp/backend/app/modules/bom/api.py:120`。
- `where_used`：查询/路径参数 product_id: int；limit: int；offset: int；`erp/backend/app/modules/bom/api.py:129`。
- `detail`：查询/路径参数 ident: int；`erp/backend/app/modules/bom/api.py:146`。
- `expansion`：查询/路径参数 ident: int；qty: Decimal；batches: int；`erp/backend/app/modules/bom/api.py:175`。
- `compare`：查询/路径参数 ident: int；other_id: int；`erp/backend/app/modules/bom/api.py:181`。

### BOQ

- `listing`：查询/路径参数 q: str | None；boq_id: int | None；status: str | None；limit: int；offset: int；`erp/backend/app/modules/boq/api.py:70`。
- `detail`：查询/路径参数 ident: int；`erp/backend/app/modules/boq/api.py:89`。
- `compare`：查询/路径参数 ident: int；other_id: int；`erp/backend/app/modules/boq/api.py:112`。

### CONNECT

- `sources`：查询/路径参数 q: str | None；limit: int；offset: int；`erp/backend/app/modules/connect/api.py:105`。
- `inbox`：查询/路径参数 q: str | None；source_id: int | None；status: str | None；limit: int；offset: int；`erp/backend/app/modules/connect/api.py:137`。
- `statistics`：查询/路径参数 source_id: int | None；`erp/backend/app/modules/connect/api.py:151`。
- `versions`：查询/路径参数 ident: int；limit: int；offset: int；`erp/backend/app/modules/connect/api.py:166`。
- `conflicts`：查询/路径参数 ident: int；limit: int；offset: int；`erp/backend/app/modules/connect/api.py:174`。
- `conflict_payload`：查询/路径参数 ident: int；conflict_id: int；`erp/backend/app/modules/connect/api.py:183`。
- `document`：查询/路径参数 ident: int；`erp/backend/app/modules/connect/api.py:193`。
- `payload`：查询/路径参数 ident: int；`erp/backend/app/modules/connect/api.py:198`。

### CORE

- `me`：查询/路径参数 无；`erp/backend/app/modules/core/api.py:108`。
- `list_users`：查询/路径参数 q: str；department_id: int | None；active: bool | None；`erp/backend/app/modules/core/api.py:191`。
- 直接版本检查 `update_user`：`erp/backend/app/modules/core/api.py:225`。
- `list_departments`：查询/路径参数 无；`erp/backend/app/modules/core/api.py:283`。
- 直接版本检查 `update_department`：`erp/backend/app/modules/core/api.py:298`。
- `permissions`：查询/路径参数 无；`erp/backend/app/modules/core/api.py:315`。
- `list_roles`：查询/路径参数 无；`erp/backend/app/modules/core/api.py:321`。
- 直接版本检查 `update_role`：`erp/backend/app/modules/core/api.py:363`。
- `list_approvals`：查询/路径参数 box: str；`erp/backend/app/modules/core/api.py:398`。
- `get_approval`：查询/路径参数 request_id: int；`erp/backend/app/modules/core/api.py:414`。
- `list_policies`：查询/路径参数 无；`erp/backend/app/modules/core/api.py:435`。
- 直接版本检查 `save_policy`：`erp/backend/app/modules/core/api.py:459`。
- `list_audit`：查询/路径参数 category: str | None；module: str | None；q: str；limit: int；offset: int；`erp/backend/app/modules/core/api.py:484`。
- `list_attachments`：查询/路径参数 owner_type: str；owner_id: int；`erp/backend/app/modules/core/api.py:520`。
- `download_attachment`：查询/路径参数 attachment_id: int；`erp/backend/app/modules/core/api.py:556`。
- `get_settings_api`：查询/路径参数 无；`erp/backend/app/modules/core/api.py:578`。
- `list_modules`：查询/路径参数 无；`erp/backend/app/modules/core/api.py:617`。
- `ops_health`：查询/路径参数 无；`erp/backend/app/modules/core/api.py:626`。
- `health`：查询/路径参数 无；`erp/backend/app/modules/core/api.py:650`。

### COST

- `objects`：查询/路径参数 q: str | None；limit: int；offset: int；`erp/backend/app/modules/cost/api.py:134`。
- `get_object`：查询/路径参数 ident: int；`erp/backend/app/modules/cost/api.py:155`。
- `get_snapshot`：查询/路径参数 ident: int；`erp/backend/app/modules/cost/api.py:170`。

### MASTER

- `currencies`：查询/路径参数 无；`erp/backend/app/modules/master/api.py:38`。
- `uoms`：查询/路径参数 无；`erp/backend/app/modules/master/api.py:73`。
- 直接版本检查 `update_uom`：`erp/backend/app/modules/master/api.py:90`。
- `taxes`：查询/路径参数 无；`erp/backend/app/modules/master/api.py:116`。
- 直接版本检查 `update_tax`：`erp/backend/app/modules/master/api.py:130`。
- `list_partners`：查询/路径参数 q: str | None；role: Literal['customer', 'supplier'] | None；active: bool | None；limit: int；offset: int；`erp/backend/app/modules/master/api.py:199`。
- `export_partners`：查询/路径参数 无；`erp/backend/app/modules/master/api.py:213`。
- `get_partner`：查询/路径参数 partner_id: int；`erp/backend/app/modules/master/api.py:221`。
- 直接版本检查 `update_partner`：`erp/backend/app/modules/master/api.py:242`。
- `list_products`：查询/路径参数 q: str | None；kind: str | None；active: bool | None；limit: int；offset: int；`erp/backend/app/modules/master/api.py:305`。
- `export_products`：查询/路径参数 无；`erp/backend/app/modules/master/api.py:320`。
- `get_product`：查询/路径参数 product_id: int；`erp/backend/app/modules/master/api.py:332`。
- 直接版本检查 `update_product`：`erp/backend/app/modules/master/api.py:354`。

### MFG

- `orders`：查询/路径参数 status: str | None；q: str | None；limit: int；offset: int；`erp/backend/app/modules/mfg/api.py:63`。
- `get_order`：查询/路径参数 ident: int；`erp/backend/app/modules/mfg/api.py:74`。

### PLAN

- `demands`：查询/路径参数 location_id: int | None；limit: int；offset: int；`erp/backend/app/modules/plan/api.py:96`。
- `policies`：查询/路径参数 limit: int；offset: int；`erp/backend/app/modules/plan/api.py:113`。
- `runs`：查询/路径参数 limit: int；offset: int；`erp/backend/app/modules/plan/api.py:127`。
- `get_run`：查询/路径参数 ident: int；`erp/backend/app/modules/plan/api.py:141`。

### PROJECT

- `projects`：查询/路径参数 q: str | None；limit: int；offset: int；`erp/backend/app/modules/project/api.py:105`。
- `detail`：查询/路径参数 ident: int；`erp/backend/app/modules/project/api.py:119`。
- `measurements`：查询/路径参数 ident: int；limit: int；offset: int；`erp/backend/app/modules/project/api.py:136`。
- `measurement`：查询/路径参数 ident: int；`erp/backend/app/modules/project/api.py:150`。

### PURCHASE

- `orders`：查询/路径参数 status: str | None；q: str | None；limit: int；offset: int；`erp/backend/app/modules/purchase/api.py:50`。
- `export_orders`：查询/路径参数 无；`erp/backend/app/modules/purchase/api.py:62`。
- `get_order`：查询/路径参数 ident: int；`erp/backend/app/modules/purchase/api.py:72`。
- 直接版本检查 `cancel_order`：`erp/backend/app/modules/purchase/api.py:99`。
- `receipts`：查询/路径参数 order_id: int | None；limit: int；offset: int；`erp/backend/app/modules/purchase/api.py:130`。
- `get_receipt`：查询/路径参数 ident: int；`erp/backend/app/modules/purchase/api.py:140`。
- `returns`：查询/路径参数 limit: int；offset: int；`erp/backend/app/modules/purchase/api.py:162`。
- 直接版本检查 `confirm_supplier`：`erp/backend/app/modules/purchase/api.py:178`。
- `revisions`：查询/路径参数 ident: int；`erp/backend/app/modules/purchase/api.py:212`。

### QUALITY

- `standards`：查询/路径参数 q: str | None；limit: int；offset: int；`erp/backend/app/modules/quality/api.py:40`。
- `standard`：查询/路径参数 ident: int；`erp/backend/app/modules/quality/api.py:49`。
- `inspections`：查询/路径参数 q: str | None；limit: int；offset: int；`erp/backend/app/modules/quality/api.py:90`。
- `inspection`：查询/路径参数 ident: int；`erp/backend/app/modules/quality/api.py:99`。
- `dispositions`：查询/路径参数 ident: int；`erp/backend/app/modules/quality/api.py:128`。
- `disposition`：查询/路径参数 ident: int；`erp/backend/app/modules/quality/api.py:145`。

### RFQ

- `packages`：查询/路径参数 q: str | None；status: str | None；limit: int；offset: int；`erp/backend/app/modules/rfq/api.py:119`。
- `get_package`：查询/路径参数 ident: int；`erp/backend/app/modules/rfq/api.py:135`。
- `comparison`：查询/路径参数 ident: int；`erp/backend/app/modules/rfq/api.py:166`。
- `get_award`：查询/路径参数 ident: int；`erp/backend/app/modules/rfq/api.py:176`。

### ROUTE

- `resources`：查询/路径参数 q: str | None；active: bool | None；limit: int；offset: int；`erp/backend/app/modules/route/api.py:90`。
- `revisions`：查询/路径参数 q: str | None；product_id: int | None；status: str | None；limit: int；offset: int；`erp/backend/app/modules/route/api.py:115`。
- `get_revision`：查询/路径参数 ident: int；`erp/backend/app/modules/route/api.py:133`。
- `executions`：查询/路径参数 limit: int；offset: int；`erp/backend/app/modules/route/api.py:164`。
- `get_execution`：查询/路径参数 ident: int；`erp/backend/app/modules/route/api.py:174`。
- `load`：查询/路径参数 start: dt.date；end: dt.date；`erp/backend/app/modules/route/api.py:202`。

### SETTLE

- `aging`：查询/路径参数 as_of: dt.date | None；side: Literal['AR', 'AP'] | None；partner_id: int | None；settlement_id: int | None；`erp/backend/app/modules/settle/api.py:108`。
- `sources`：查询/路径参数 side: Literal['AR', 'AP'] | None；partner_id: int | None；source_type: str | None；source_id: int | None；limit: int；offset: int；`erp/backend/app/modules/settle/api.py:115`。
- `documents`：查询/路径参数 status: str | None；side: Literal['AR', 'AP'] | None；partner_id: int | None；limit: int；offset: int；`erp/backend/app/modules/settle/api.py:126`。
- `document`：查询/路径参数 ident: int；`erp/backend/app/modules/settle/api.py:137`。
- 直接版本检查 `cancel_document`：`erp/backend/app/modules/settle/api.py:156`。
- `debts`：查询/路径参数 side: Literal['AR', 'AP'] | None；partner_id: int | None；source_id: int | None；limit: int；offset: int；`erp/backend/app/modules/settle/api.py:171`。
- `debt`：查询/路径参数 ident: int；`erp/backend/app/modules/settle/api.py:185`。
- `payments`：查询/路径参数 side: Literal['AR', 'AP'] | None；partner_id: int | None；limit: int；offset: int；`erp/backend/app/modules/settle/api.py:192`。
- `payment`：查询/路径参数 ident: int；`erp/backend/app/modules/settle/api.py:204`。
- `allocations`：查询/路径参数 debt_id: int | None；payment_id: int | None；limit: int；offset: int；`erp/backend/app/modules/settle/api.py:216`。

### STOCK

- `warehouses`：查询/路径参数 无；`erp/backend/app/modules/stock/api.py:35`。
- 直接版本检查 `update_warehouse`：`erp/backend/app/modules/stock/api.py:49`。
- `locations`：查询/路径参数 warehouse_id: int | None；`erp/backend/app/modules/stock/api.py:92`。
- 直接版本检查 `update_location`：`erp/backend/app/modules/stock/api.py:110`。
- `balances`：查询/路径参数 product_id: int | None；location_id: int | None；warehouse_id: int | None；q: str | None；limit: int；offset: int；`erp/backend/app/modules/stock/api.py:157`。
- `export_balances`：查询/路径参数 无；`erp/backend/app/modules/stock/api.py:163`。
- `valuations`：查询/路径参数 product_id: int | None；limit: int；offset: int；`erp/backend/app/modules/stock/api.py:173`。
- `lots`：查询/路径参数 product_id: int；`erp/backend/app/modules/stock/api.py:185`。
- `moves`：查询/路径参数 product_id: int | None；location_id: int | None；q: str | None；limit: int；offset: int；`erp/backend/app/modules/stock/api.py:191`。
- `transfers`：查询/路径参数 status: str | None；limit: int；offset: int；`erp/backend/app/modules/stock/api.py:238`。
- `get_transfer`：查询/路径参数 ident: int；`erp/backend/app/modules/stock/api.py:248`。
- 直接版本检查 `cancel_transfer`：`erp/backend/app/modules/stock/api.py:275`。
- `counts`：查询/路径参数 limit: int；offset: int；`erp/backend/app/modules/stock/api.py:304`。
- `get_count`：查询/路径参数 ident: int；`erp/backend/app/modules/stock/api.py:311`。
- 直接版本检查 `cancel_count`：`erp/backend/app/modules/stock/api.py:331`。

### SUBCON

- `tasks`：查询/路径参数 status: str | None；q: str | None；limit: int；offset: int；`erp/backend/app/modules/subcon/api.py:80`。
- `get_task`：查询/路径参数 ident: int；`erp/backend/app/modules/subcon/api.py:92`。

### TRADE

- `sales`：查询/路径参数 kind: Literal['quote', 'order'] | None；status: str | None；q: str | None；limit: int；offset: int；`erp/backend/app/modules/trade/api.py:52`。
- `export_sales`：查询/路径参数 无；`erp/backend/app/modules/trade/api.py:66`。
- `get_sale`：查询/路径参数 ident: int；`erp/backend/app/modules/trade/api.py:76`。
- 直接版本检查 `cancel_sale`：`erp/backend/app/modules/trade/api.py:108`。
- 直接版本检查 `reserve_sale`：`erp/backend/app/modules/trade/api.py:122`。
- `deliveries`：查询/路径参数 sale_id: int | None；limit: int；offset: int；`erp/backend/app/modules/trade/api.py:152`。
- `get_delivery`：查询/路径参数 ident: int；`erp/backend/app/modules/trade/api.py:162`。
- `returns`：查询/路径参数 limit: int；offset: int；`erp/backend/app/modules/trade/api.py:185`。
- `contracts`：查询/路径参数 kind: Literal['sales', 'purchase'] | None；partner_id: int | None；limit: int；offset: int；`erp/backend/app/modules/trade/api.py:204`。
- `get_contract`：查询/路径参数 ident: int；`erp/backend/app/modules/trade/api.py:216`。
- 直接版本检查 `submit_contract`：`erp/backend/app/modules/trade/api.py:237`。
- 直接版本检查 `cancel_contract`：`erp/backend/app/modules/trade/api.py:251`。

- `erp/backend/app/kernel/security.py`：`_b64`（`erp/backend/app/kernel/security.py:11`），`hash_password`（`erp/backend/app/kernel/security.py:15`），`verify_password`（`erp/backend/app/kernel/security.py:21`），`check_password_policy`（`erp/backend/app/kernel/security.py:30`），`new_token`（`erp/backend/app/kernel/security.py:35`），`token_hash`（`erp/backend/app/kernel/security.py:40`）。
- `erp/backend/app/kernel/config.py`：`Settings`（`erp/backend/app/kernel/config.py:12`），`get_settings`（`erp/backend/app/kernel/config.py:43`）。
- `erp/backend/app/kernel/db.py`：`Base`（`erp/backend/app/kernel/db.py:23`），`Timestamps`（`erp/backend/app/kernel/db.py:27`），`Versioned`（`erp/backend/app/kernel/db.py:32`），`engine`（`erp/backend/app/kernel/db.py:40`），`reset_engine`（`erp/backend/app/kernel/db.py:48`），`new_session`（`erp/backend/app/kernel/db.py:56`），`tables_with_prefix`（`erp/backend/app/kernel/db.py:61`）。
- `erp/backend/app/kernel/clock.py`：`now`（`erp/backend/app/kernel/clock.py:7`），`today`（`erp/backend/app/kernel/clock.py:11`）。
- `erp/backend/app/kernel/models.py`：`now_col`（`erp/backend/app/kernel/models.py:13`），`Module`（`erp/backend/app/kernel/models.py:17`），`Migration`（`erp/backend/app/kernel/models.py:26`），`Department`（`erp/backend/app/kernel/models.py:35`），`User`（`erp/backend/app/kernel/models.py:45`），`Role`（`erp/backend/app/kernel/models.py:63`），`UserRole`（`erp/backend/app/kernel/models.py:74`），`AuthSession`（`erp/backend/app/kernel/models.py:80`），`Idempotency`（`erp/backend/app/kernel/models.py:92`），`Sequence`（`erp/backend/app/kernel/models.py:103`），`Audit`（`erp/backend/app/kernel/models.py:111`），`Event`（`erp/backend/app/kernel/models.py:127`），`EventConsumption`（`erp/backend/app/kernel/models.py:143`），`ApprovalPolicy`（`erp/backend/app/kernel/models.py:150`），`ApprovalRequest`（`erp/backend/app/kernel/models.py:160`），`ApprovalStep`（`erp/backend/app/kernel/models.py:182`），`Attachment`（`erp/backend/app/kernel/models.py:195`），`Setting`（`erp/backend/app/kernel/models.py:212`）。
- 部门更新的循环检查与启用成员统计：`erp/backend/app/modules/core/api.py:282`、`erp/backend/app/modules/core/api.py:298`。
