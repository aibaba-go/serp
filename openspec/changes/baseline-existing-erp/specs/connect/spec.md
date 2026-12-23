# CONNECT Specification Delta

## Purpose

以授权来源接收外部文档，持久保存原始载荷、版本顺序、回执和内容冲突，经过显式映射校验生成内部 BOM 或 BOQ 草稿。当前不包含 Saiflow 真实外部 API、轮询、自动发布或外部附件原件下载，接收元数据权限不能替代正文与转换权限。

## ADDED Requirements

### Requirement: 授权来源与暂停
系统 SHALL 将来源绑定系统及组织，管理需 connect.manage 与版本，接收需 connect.receive 且与绑定一致；来源暂停时拒绝接收及转换。
#### Scenario: 错误来源组织
- **WHEN** 文档组织或系统不匹配授权来源
- **THEN** 拒绝持久接收为该来源文档

### Requirement: 精确载荷与大小
系统 SHALL 拒绝 JSON 浮点金额，要求精确数值字符串，载荷嵌套不超12层且规范化内容不超200万字节；摘要排除 trace_id、event_id 等传输标识。
#### Scenario: 不同传输标识重放
- **WHEN** 相同业务载荷仅传输追踪标识不同
- **THEN** 业务摘要一致，不产生新内容冲突

### Requirement: 持久回执与内容冲突
系统 SHALL 对同来源文档同修订同摘要返回既有持久回执，同修订不同内容或同顺序不同修订保存冲突证据并返回冲突，不覆盖原载荷。
#### Scenario: 内容冲突失败事务
- **WHEN** 同修订提交不同正文
- **THEN** 冲突证据即使返回409仍保存，原文保持不变

### Requirement: 来源顺序与撤回
系统 SHALL 按来源 sequence 而非机器接收时间决定最新版本，乱序旧版本仍保存并标记 superseded；withdraw、delete 事件保存 withdrawn 证据，不删除内部已产生业务。
#### Scenario: 迟到旧版本
- **WHEN** 较低顺序文档晚于新版本到达
- **THEN** 持久记录但不能映射转换为当前业务草稿

### Requirement: 元数据与正文分权
系统 SHALL 在元数据输出中不返回正文，正文需 connect.payload，转换还需 connect.transform 及来源范围；来源附件仅返回元信息且 original_available 为 false。
#### Scenario: 只有接收状态权限
- **WHEN** 用户能查看 inbox 但没有正文权限
- **THEN** 不返回原载荷或完整附件文件

### Requirement: 一对一映射与稳定目标键
系统 SHALL 要求每个唯一来源行恰好映射一次，字段规则只能选择存在来源字段或明确常量，保存稳定目标行键；BOQ 父项转换使用映射后的来源身份。
#### Scenario: 映射漏行
- **WHEN** 映射缺少任一来源行或复用同来源行
- **THEN** 拒绝映射，不静默丢弃内容

### Requirement: 显式目标校验
系统 SHALL 只校验已安装 BOM、BOQ 目标，要求目标读写权限，BOQ 另需 field.cost，按目标输入和领域规则返回逐字段诊断，并保存 failed 或 validated 状态。
#### Scenario: 不满足 BOM 单位精度
- **WHEN** 映射数据不能通过目标业务校验
- **THEN** 保留错误诊断且不创建内部单据

### Requirement: 草稿一次导入
系统 SHALL 只导入 validated 当前非撤回、非过期、无冲突版本，核对版本并创建内部草稿，保存目标编号和路径；已导入重放先核对目标访问，再返回原目标。
#### Scenario: 导入请求重试
- **WHEN** 已导入文档再次执行合法导入
- **THEN** 不创建第二份 BOM 或 BOQ，也不自动发布、过账或付款

### Requirement: 不可变证据与范围
系统 SHALL 保留原文、内容冲突、映射和转换关联，继承来源归属并同时检查来源及接收记录范围；已导入记录不能重新修改映射。
#### Scenario: 通过旧回执绕过范围
- **WHEN** 用户持有接收编号但无来源授权范围
- **THEN** 拒绝读取或转换，不因重放绕过访问限制
