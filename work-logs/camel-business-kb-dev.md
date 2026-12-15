# 实现记录 · Camel Live 业务知识与测试

2026-12-15 · `feature/camel-business-kb` · [使用指南](../docs/sports-qa/camel-business-guide.md) · [架构决策](../docs/adr/0033-project-scoped-business-scenarios.md)

## 交付范围

从 `origin/main` 的 `285f095` 建立独立工作树。保留控制工作树原有修改，不借用其项目配置或凭据做回归。对照工作树使用同一提交及独立结果目录。没有新增依赖、数据库迁移、生产配置或流水线豁免。

| 模块 | 实现与约束 |
|---|---|
| [项目知识](../packs/cameltv-sports/knowledge/) | 7 份指南、12 个分域规则文件、96 条结构化场景，另保留 12 条通用规则。关联测试用例、蓝湖原型、更新日志、API、运营菜单与 Konfi 键。历史与当前观察分别标注时间和用途 |
| [检索](../test-platform-v2/backend/app/qa_agent/business_knowledge.py) | 规范化中文、英文词界、业务别名、组合与排除词。按精确编号和来源检索。整条规则入提示预算，文档按小节抽取。仅允许项目声明的文档，不采纳运行日记作为共享规则 |
| [项目知识中心](../test-platform-v2/backend/app/qa_agent/knowledge_index.py) | 显式选择本地 SQLite 文件、已绑定的项目及包。先预览，再按版本摘要导入。相同版本幂等，替换保留历史，人工改动或版本冲突停止。当前有效 96 个切片和 96 个本地向量。索引、模型和工作库均未提交 |
| [AIQE 与 QA Agent](../test-platform-v2/backend/app/qa_agent/project_knowledge.py) | 需求、蓝湖任务与页面、OCR、当前有效知识受项目限制。先做项目与状态筛选，再排名。AIQE 的需求、设计、工作流、影响和诊断使用已绑定的唯一可信业务包。ReAct 工具失败、未收尾或只检索不构成完整执行证据 |
| [规划与确认](../test-platform-v2/backend/app/qa_agent/nl_planner.py) | 不相关输入不再自动落到后台巡检。手工设计、部分能力与明确动作分开标注。无模型可规划，模型不能扩大候选范围。前端携带计划摘要，重算不一致时停止，旧调用方仍可不带摘要。见[本次接口的 OpenAPI](../docs/sports-qa/fixtures/qa-agent-nl-dispatch.openapi.json) |
| [运行器](../test-platform-v2/backend/app/qa_agent/runner.py) | 按方法、编码及业务信封核验。资讯样本以同一可见链接和表单查询连接 PC、移动视口、后台与详情。进行中比赛按球种、场次、联赛和主客队核对。语言矩阵保留分跳状态。缺样本、缺观测或只收到登录页都不能代替业务结果 |
| [权限与清理](../test-platform-v2/backend/app/qa_agent/risk_policy.py) | 角色导航只取批准路径与当次可见路径的交集。对受控变更按完整模板、变量、编码与清理步骤摘要判断审批。自建会话区分回滚、登出与租约归还。没有扩大生产和写权限 |
| [界面](../test-platform-v2/frontend/src/pages/qa-agent/BusinessRuleList.tsx) | 知识页与配置页按规则、来源和范围筛选。整句无直接结果时给出本地业务词推荐。任务页保留 1600 字内的多端要求、计划与缺口。报告区分去重计数、角色交集、缺少样本及跳转异常 |

## 兼容、使用和回退

- 版本化规则与本项目人工笔记各自维护。自定义笔记不会覆盖或删除结构化规则。`admin-66-menus` 保留原调度标识，当前角色快照有 69 项。
- 业务切片版本为 `2cc5c86db30460b0704f144ee0b76f74d262102fc4249c0a290a3623eedd8b52`。导入后以同版本再预览，`action=unchanged`、`created=0`。仅在本次独立工作树的本地平台项目做过导入，其他环境需依据[指南](../docs/sports-qa/camel-business-guide.md)核对项目与版本。
- 旧 L1 审批摘要可能失效，需针对当前完整模板重新审批。L0 关联不承诺整个问题自动可测。官方公开页、Test5、模拟响应与历史真机记录不能混记。
- 回退须将前后端和同版项目包一起恢复，暂停使用对应项目的错误索引，保留历史证据。对已启用索引从复核后的源版本重新生成，按前次摘要确认。不迁移或删改业务数据，不改写存量运行结论。

## 验证与剩余风险

见 [QA 记录](camel-business-kb-qa.md)、[审计](../docs/sports-qa/camel-platform-audit-20261215.md) 与[本地交付结论](camel-business-kb-leader.md)。
