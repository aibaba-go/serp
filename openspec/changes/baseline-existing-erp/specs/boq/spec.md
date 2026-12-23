# BOQ Specification Delta

## Purpose

管理工程分层清单、收入支出方向、计税依据、预算合同估算三种独立价格及原始有效基准，以稳定工程项身份承接项目承诺。变更通过派生、审批和基准竞争复核发布，不以技术 BOM 替代工程合同范围，不允许降低已占用范围的数量或改换单位。

## ADDED Requirements

### Requirement: 清单身份与分层
系统 SHALL 维护代码、项目参考、方向、币种和计税依据，以唯一稳定键区分 group 与 item；至少一个 item，父项必须存在且为 group，分组不能成环。
#### Scenario: 错误父项
- **WHEN** 工程项引用不存在或非分组父项
- **THEN** 拒绝保存清单

### Requirement: 单位与三种价格
系统 SHALL 为工程项冻结启用单位，独立保存 budget、contract、estimate 单价与金额，不跨单位合并数量。
#### Scenario: 混合单位汇总
- **WHEN** 清单同时包含面积和数量工程项
- **THEN** 数量按单位分别汇总，不产生无意义总数量

### Requirement: 汇总完整性与组滚算
系统 SHALL 按数量乘各价格计算六位金额，缺价使对应总额为空并保留已知总额；分组累计所有后代 item，不把组本身重复计量。
#### Scenario: 明确零合同价
- **WHEN** 某 item 合同单价为零
- **THEN** 视为已知零价而不是未知价

### Requirement: 草稿与乐观版本
系统 SHALL 仅编辑 draft、rejected 修订，重新验证清单单位并生成汇总，更新检验版本；同一身份的修订操作串行复核基准。
#### Scenario: 过期版本更新
- **WHEN** 保存版本不同于现有修订
- **THEN** 返回冲突，不覆盖他人修改

### Requirement: 原始与有效基准
系统 SHALL 首次发布设置 original_revision_id，以后发布只更新 effective_revision_id；新变更必须从当前有效已发布修订按源版本派生，保存来源、基准和原因。
#### Scenario: 从过时修订派生
- **WHEN** 源修订已不是有效基准
- **THEN** 拒绝派生

### Requirement: 提交与发布竞争
系统 SHALL 在提交及批准复核当前有效基准仍等于变更基准，校验活动币种单位与已承诺范围；批准需要 boq.approve 和 field.cost，保存发布时间并发出发布去重事件。
#### Scenario: 两个并行变更
- **WHEN** 其中一个已发布而另一个随后审批
- **THEN** 后者发生基准冲突，不能覆盖先发布基准

### Requirement: 未知预算审批
系统 SHALL 在预算总额未知时使用不低于所有已配置级别门槛的审批金额，避免未知价格绕过高额审批；未配置策略仍遵守平台自动审批机制。
#### Scenario: 预算部分缺价
- **WHEN** 提交未知总预算清单且存在高额审批级别
- **THEN** 包含对应审批级别，不仅按已知小额自动批准

### Requirement: 已承诺范围保护
系统 SHALL 累计同 BOQ 占用 quantities，禁止有效变更删除有占用工程项、改变其单位或把数量降至占用量以下；提交及批准均复核。
#### Scenario: 已承包数量被减少
- **WHEN** 项目已占用工程项100单位而清单改为90
- **THEN** 拒绝发布，不破坏项目范围

### Requirement: 比较遮罩与历史
系统 SHALL 仅比较同一 BOQ 修订，先遮罩成本价格再比较，避免仅价格变动泄漏；已发布清单和范围占用通过历史保护保留。
#### Scenario: 无价格权限价格变化
- **WHEN** 两修订只有受保护单价不同
- **THEN** 不通过变化结果泄漏无权限价格差异

### Requirement: 权限与附件
系统 SHALL 按 boq.read、boq.write、boq.approve 与范围访问，价格及各组金额要求 field.cost；附件仅草稿或驳回修订可修改。
#### Scenario: 已提交修订附件更新
- **WHEN** 请求修改 pending 或 published 修订附件
- **THEN** 拒绝并要求派生新修订维护新依据
