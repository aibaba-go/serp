# SERP · AIBABA ERP

独立 ERP，运行时不依赖 Odoo。现有18模块按实际源码与测试回填为 OpenSpec 基线，后续业务变更统一从 OpenSpec 开始。

## 项目目录

| 目录 | 内容 |
|---|---|
| `erp/backend/app/kernel/` | 身份、权限、审批、事件、插件及共同服务 |
| `erp/backend/app/modules/` | 18个 ERP 模块的 API、领域服务、模型和公开契约 |
| `erp/backend/tests/` | 带专用 PostgreSQL 数据库保护的后端测试 |
| `erp/backend/scripts/` | 显式执行的辅助脚本，样例播种不自动运行 |
| `erp/frontend/` | React/TypeScript 工作台、组件与浏览器测试 |
| `openspec/specs/` | 当前业务行为的主规格 |
| `openspec/changes/` | 活跃变更及已归档提案、设计、任务与证据 |
| `docs/` | 操作手册、开发和发布标准、验证索引 |
| `docs/product/` | 英文产品介绍 PPT/PDF |
| `deploy/` | 发布与安全验证工具；执行部署需要当前授权 |
| `temp/` | 本地临时资料和历史测试输出，不进入 Git |

旧 Odoo 参考项目已按用户要求删除；保留的本地部署说明位于被忽略的 `erp/.secrets/`，不随仓库提交或产品发布。

## 当前规格与资料

- [18模块基线和验证索引](docs/OPENSPEC-BASELINE.md)
- [中文操作手册](docs/AIBABA-ERP-操作手册.html)
- [插件开发标准](docs/ERP-PLUGIN-DEVELOPMENT-STANDARD.md)
- [发布组合标准](docs/ERP-RELEASE-COMPOSITION-STANDARD.md)
- [生产验收标准](docs/ERP-PRODUCTION-ACCEPTANCE-CHECKLIST.md)
- [开发约束](AGENTS.md)

早期 PRD 和产品资料属于参考，不替代现状主规格；测试函数索引也不等同逐条要求的完整覆盖率。

## 后续开发流程

1. 读取受影响模块的主规格、源码与测试，确认实际行为和跨模块契约。
2. 创建 OpenSpec 变更，编写中文 proposal、delta specs、适用的 design 和带验证方法的 tasks；保留英文结构标题、SHALL/MUST 及 WHEN/THEN。
3. 严格校验变更，在明确实施范围后编写针对性测试及最小修改，持续更新任务状态。
4. 运行相关回归；UI 修改须在开发服务器和真实浏览器中验证正常与边界流程。
5. 验证完成后同步主规格、严格校验并归档，核对归档和主规格一致；提交或部署仍需用户授权。

```sh
openspec list --json
openspec new change <change-name>
openspec status --change <change-name> --json
openspec instructions proposal --change <change-name> --json
openspec validate <change-name> --strict
openspec validate --specs --strict
```

按 CLI 返回的 artifact 顺序获取各项 instructions；仅编辑主规格不能替代变更记录。归档须先检查任务与验证证据，不能用跳过校验掩盖问题。

## 本地验证

后端使用已配置的 Python 环境与 PostgreSQL。连接配置来自环境或本地被忽略的秘密文件；不要将凭证写入示例、命令记录或源码。完整测试会重置 **aibaba_erp_test** 的 public schema，禁止指向业务库或与同库其他测试并发。

```sh
# 在 erp/backend 目录，使用已安装后端依赖的 Python 环境
python -m pytest tests -q

# 在 erp/frontend 目录
npm ci
npm test
npm run build
npm run dev

# 在仓库根目录，使用已安装发布工具依赖的 Python 环境
python -m unittest discover -s deploy -p test_update_erp.py -v
```

后端启动入口为 `app.main:create_app`，可在 backend 目录运行 `python -m uvicorn app.main:create_app --factory`。当前发布工具从已安装后端环境读取依赖版本，仓库尚无独立后端 requirements/pyproject 安装清单；前端依赖由 package-lock.json 固定。

## 安全边界

- 本地 `.secrets`、`.env`、凭证、临时数据、虚拟环境、node_modules、构建、测试输出和备份不提交。
- 密码、令牌和密钥不能写入文档、日志、前端资源或上传包。
- 不修改无关 Odoo/Saiflow 系统或数据库；部署与样例播种是独立显式操作。
- 跨模块只使用公开 contracts；保留已发布、过账及冻结的业务历史，冲销通过原始来源建立可追溯新事实。
