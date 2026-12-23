# ANALYTICS Specification Delta

## Purpose

聚合已启用业务模块的授权经营指标，向用户提供来源、截止时间、完整性、范围和下钻路径一致的经营视图。仅记录当前注册的购销存、资金和 BOM 指标及导出，不将动态查询设计器、任意自定义报表或无权限数据汇总视为现有能力。

## ADDED Requirements

### Requirement: 授权主题与指标提供者
系统 SHALL 要求 analytics.read，并只调用用户具备提供者业务权限的已注册指标；主题清单仅包含可访问主题。
#### Scenario: 未授权主题请求
- **WHEN** 请求不存在或无权限提供者的主题
- **THEN** 返回未找到，不返回零值假装该业务没有数据

### Requirement: 一致读取截止时间
系统 SHALL 在同一次总览的只读可重复读取快照内收集指标并返回共同 cutoff 和 repeatable_read 一致性标记。
#### Scenario: 总览多模块
- **WHEN** 同时收集库存、采购及销售指标
- **THEN** 所有指标具有同一读取截止时间，且总览不写入业务数据

### Requirement: 指标可追溯性
系统 SHALL 为指标返回 key、module、theme、value、unit、source、cutoff、completeness、scope 及 drilldown；业务提供者按其数据范围计算。
#### Scenario: 个人范围销售用户
- **WHEN** 查询销售经营主题
- **THEN** 只统计业务范围可见的销售订单，不因看板权限扩大业务权限

### Requirement: 销售未交付口径
系统 SHALL 统计 confirmed、partial 销售订单，逾期仅按有交付日且早于当日计算；按订单历史含税金额乘剩余数量比例分币种统计待交付金额，并要求销售价权限。
#### Scenario: 未设置交期
- **WHEN** 开放订单没有交付日期
- **THEN** 不计入逾期，完整性标记 partial 并说明未定日期数量

### Requirement: 采购承诺口径
系统 SHALL 统计 confirmed、partial 采购订单，交期采用供应商确认日优先；剩余承诺金额按历史含税行金额与剩余量比例、按币种汇总并要求报价权限。
#### Scenario: 查看采购剩余金额
- **WHEN** 用户看到采购承诺金额
- **THEN** 指标明确它不是实际成本或已确认应付债项

### Requirement: 库存和 BOM 口径
系统 SHALL 以库存提供者的可用实物、预留及补货风险口径展示库存，以 BOM 提供者的授权修订状态数量展示 BOM 指标；成本敏感指标不向无成本权限用户暴露。
#### Scenario: 仓库用户查看经营看板
- **WHEN** 用户无成本、报价、销售价格及资金权限
- **THEN** 看板不泄漏这些敏感价格、成本或现金值

### Requirement: 资金独立于成本
系统 SHALL 仅向具备资金字段权限的用户提供现金主题金额，按币种区分债项与付款、退款和有效核销，不将付款再次计入实际成本。
#### Scenario: 支付已确认债项
- **WHEN** 新增一笔用于核销债项的付款
- **THEN** 改变现金和债项余额指标，但不重复增加成本

### Requirement: 授权一致导出
系统 SHALL 要求 analytics.read 与 data.export，使用与总览相同的授权提供者及读取口径导出 CSV，并保留来源、截止时间、完整性、范围、下钻及导出审计。
#### Scenario: 无业务主题权限导出
- **WHEN** 可导出用户不具备某模块提供者权限
- **THEN** 导出不包含该模块指标
