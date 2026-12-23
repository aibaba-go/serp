# BOM Specification Delta

## Purpose

维护实物产品多层技术 BOM 的独立修订、发布快照、用量损耗和历史引用，为计划制造提供可冻结的公开技术契约。活动看板连接结构模拟、版本比较、制造活动及真实 MRP 时效状态，严格区分参考库存缺口与正式物料净算结果。

## ADDED Requirements

### Requirement: BOM 身份与稳定明细
系统 SHALL 维护 BOM 身份及独立修订，使用唯一稳定行键；基准数量为正，物料为实物，单位换算须同类别，草稿或驳回可编辑并重置草稿。
#### Scenario: 明细键重复
- **WHEN** 保存重复稳定键或服务物料
- **THEN** 拒绝技术结构保存

### Requirement: 子修订与结构限制
系统 SHALL 在新技术结构中只引用已发布且有冻结快照的匹配产物子修订，拒绝循环和自引用，深度不超20且节点不超5000，草稿明细不超过500行。
#### Scenario: 嵌套结构循环
- **WHEN** 子 BOM 通过后续子项重新引用祖先产品
- **THEN** 拒绝发布和展开，不无限递归

### Requirement: 发布审批与冻结
系统 SHALL 仅提交非空草稿，批准时要求 bom.publish 并复核主数据及子结构，冻结技术树及标准成本，形成 published 状态和去重发布事件。
#### Scenario: 提交后子修订停用
- **WHEN** 批准时新引用的子修订不再满足新用条件
- **THEN** 拒绝发布而不生成无效快照

### Requirement: 派生停用与历史保护
系统 SHALL 从 published 或 inactive 历史按源版本派生新草稿，保留原快照及稳定键；仅 published 可停用，停用阻止新业务引用但允许历史读取与展开。
#### Scenario: 修改已发布技术事实
- **WHEN** 直接更改或删除已发布技术内容或明细
- **THEN** 应用与数据库历史保护拒绝，必须派生新修订

### Requirement: 用量损耗与批次固定量
系统 SHALL 按需求乘行量除节点基准量计算净量，addition 乘一加损耗率、yield 除良率、none 不增加损耗，正需求再加固定量乘批次数；结果保留六位且禁止溢出。
#### Scenario: 零需求展开
- **WHEN** 展开数量为零而明细存在固定用量
- **THEN** 不产生固定材料需求；yield 良率必须大于零

### Requirement: 叶子材料成本
系统 SHALL 以发布时标准成本快照累计叶子成本，不重复累计中间层；任一叶子缺成本时完整成本为空但保留已知金额，缺成本权限时返回 restricted 并遮罩成本。
#### Scenario: 标准成本后来变化
- **WHEN** MASTER 更新当前标准成本
- **THEN** 历史 BOM 展开仍使用已发布冻结成本而非当前价格

### Requirement: 结构比较与引用查询
系统 SHALL 仅比较相同 BOM 的修订，按稳定键区分新增、移除、变化和不变，另比较基准数量单位及备注；where-used 从已发布或停用快照查询任意深度物料引用并按范围分页。
#### Scenario: 不同 BOM 比较
- **WHEN** 用户选取两个不同身份的 BOM 修订
- **THEN** 拒绝比较

### Requirement: 活动看板筛选与一致性
系统 SHALL 要求 analytics.read 与 bom.read，以统一只读快照读取；显式修订必须在当前筛选及范围内，未选时默认最新发布修订。日期按业务时区采用起日含、止日次日不含区间。
#### Scenario: 周期筛选
- **WHEN** 看板选定某个历史日期周期
- **THEN** 周期约束发布及活动记录，而当前修订状态计数不被误改为周期内存量

### Requirement: 模拟库存参考缺口
系统 SHALL 按叶子物料聚合模拟需求，只有安装 STOCK、具有 stock.read 且选择启用可用内部库位时提供 on_hand、reserved、available 及参考缺口。
#### Scenario: 未选择库位
- **WHEN** 模拟未选择库存库位
- **THEN** 显示 not_selected，不把库存当零，也不把参考缺口称作正式 MRP

### Requirement: 制造活动和成本比较
系统 SHALL 使用生产单冻结 BOM 关联制造活动，区分未安装、无权限和可用制造数据；成本比较保留 previous、current、delta 及缺失或受限状态，不暴露无权修订。
#### Scenario: 看板有 BOM 但无 MFG 权限
- **WHEN** 查询生产关联
- **THEN** 明确 restricted，不以零生产误导用户

### Requirement: MRP 风险时效
系统 SHALL 只引用精确匹配库位及起止日期的最新授权计划运行，复核当前输入及项目来源访问；没有运行、运行被替代或指纹不同、不可验证、未选修订分别返回明确状态。
#### Scenario: 当前有效运行
- **WHEN** 匹配成功运行且输入指纹仍一致
- **THEN** 仅展示模拟结构相关物料的 proposed 且净需大于零建议，按不同物料统计风险

### Requirement: 分页与完整导出
系统 SHALL 对修订、活动、生产及风险提供独立偏移，普通看板每段50条；导出另需 data.export，包含多段来源、截止时间及完整性，任一段超过5000条拒绝而非静默截断。
#### Scenario: 导出超限
- **WHEN** 某段总数超过5000
- **THEN** 返回 bom_export_limit 并要求缩小筛选
