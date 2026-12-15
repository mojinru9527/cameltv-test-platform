# 本地交付评审 · Camel Live 业务知识与多端测试

2026-12-15 · `feature/camel-business-kb` · 基线 `285f095` · 直接任务自检

**本地知识扩展与平台审计已交付，合并及发布为 BLOCKED。** 这是开发者自检，不包含独立审批、远端 CI 或生产验收。

## 验收依据

| 目标 | 结论 | 核查入口 |
|---|---|---|
| 根据最新主干完善知识 | 主干已同步，开发保留在隔离分支。96 个场景关联 672 条用例，重复编号保留原路径 | [使用指南](../docs/sports-qa/camel-business-guide.md) |
| 多来源定位 | 原型、变更版本、接口、测试站、菜单、Konfi 键及历史证据可以反查。明确区分当前只读样本、历史资料和未验证状态 | [证据边界](../packs/cameltv-sports/knowledge/05_evidence_and_contracts.md) · [后台与配置](../packs/cameltv-sports/knowledge/06_admin_konfi_lookup.md) |
| 满足自然语言测试设计 | 项目范围内检索与计划预览已接入。用例编号首位 672/672，70 条离线调度问句中的 14 条无关问题均不产生动作。部分检查不代替整题结论 | [对照数据](../docs/sports-qa/fixtures/camel-business-results-20261215.json) · [实现记录](camel-business-kb-dev.md) |
| 多端证据可核验 | 已核 Test5 资讯样本、PC 与移动视口、热门交集、语言入口和核心冒烟。两日相同 4 个语言入口异常。不能推断所有站点、原生客户端或发布链通过 | [首日](../packs/cameltv-sports/knowledge/evidence/test5-20261214.json) · [次日](../docs/sports-qa/fixtures/camel-test5-recheck-20261215.json) |
| 平台审计 | 按历史执行、检索效果、误调度与缺失证据分层，列出优先级与反例 | [审计与验收目标](../docs/sports-qa/camel-platform-audit-20261215.md) |
| 放行 | QA Agent 相关 78 条通过，后端比原版新增 53 条均通过。全库仍有 17 个失败、1 个收集错误及 3 个跳过。静态检查及 npm 审计尚未满足发布要求 | [完整 QA 记录](camel-business-kb-qa.md) |

## 后续顺序

1. 先用已有的只读资讯核对路径验证父任务能否逐项追溯目标、对象和设备。缺少任一必需证据就保留相应缺口。统一自主任务与声明式任务的授权、回滚、登出及租约处置。
2. 再引入消息撤回重连与广告恢复回放。为每一端保留时序、身份与负对照，验证错对象、缺端、晚到、仅有接口成功时都不会误判通过。
3. 按断言选择最小且完整的依赖步骤，测量首项有效观察、请求量和复测成本。再用未参与调校的真实脱敏问题检查召回、拒答和误调度。

## 合并前需要消除的风险

- 按 [QA 差异表](camel-business-kb-qa.md)处理存量失败、静态扫描和依赖门禁，不放宽基线。确认旧 L1 模板的审批摘要和重新审批范围。
- 私有 Konfi、业务只读库与 ELK 缺少本轮实时证据。按授权和脱敏要求补取，不能用测试平台索引、历史文档或总体计数替代业务实体。原生设备、付费模型与真实运营变更仍需单独验收。
- 保留本地提交及复测依据，不推送、不建 PR、不部署。后续交付沿用仓库直接任务的审批与检查流程。

过程记录见[需求](camel-business-kb-prd.md)、[范围与里程碑](camel-business-kb-pm.md)、[设计](camel-business-kb-design.md)和[开发进度](../docs/sports-qa/开发进度.md)。
