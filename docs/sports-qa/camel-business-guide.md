# 把 Camel Live 的业务问题转成 AIQE 测试

适用 `cameltv-sports`、测试平台 V4.5、2026-12-14 至 15 日核对的 Test5。本文给测试设计者、执行者和知识维护者使用。实测结论、历史误判与迭代建议见[平台审计](camel-platform-audit-20261215.md)。

## 第一次使用

1. 在 `/project-setup` 选准项目、配置包和环境。确认当前项目已启用 `cameltv-sports`，后台需要可用的专用测试角色。使用其他产品或未绑定的项目时，不能借用体育项目的运行记录、需求或向量。
2. 在 `/knowledge` 的“业务场景与规则”里搜索业务原话、用例编号、请求路径、菜单名或 Konfi 键。可按依据类型和检查范围筛选。没有完整文本匹配时，页面按已维护的业务词或组合词推荐至多 5 个场景并显示命中词。此项只在浏览器内查找，排序和任务规划可能不同。展开后先看前提、反例、边界、跨端证据和来源，再决定要用哪个场景。`/assets` 可核对实际套件。
3. 在 `/tasks` 输入 2–1600 字，**点“多套件规划”先看计划**。Enter 会启动自主核验，Shift + Enter 换行。优先明确 Test5、球种、站点和语种、角色、终端、要核对的同一个业务对象，以及哪些操作只能读。不要把账号、凭据、手机号或日志正文写进问题。
4. 看计划中的场景、相关套件、风险、待核对内容。`review` 只有设计建议，`partial` 只覆盖部分目标，`planned` 表示已找到要执行的步骤。执行前核对范围和环境。预览后若请求体、断言、规则、策略或回滚变化，重新确认计划。L1 仍受独立的审批和回滚策略约束。
5. 在 `/reports` 查看每个套件的步骤、证据、字段对账或站点语言矩阵。写结论时按终端和对象分开列出已证实、失败、无样本和无法访问的部分。多套件均通过也要检查原问题还有没有未验证的条件。

### 五种容易误判的提问

| 可直接粘贴的输入 | 优先核对 | 结论应包含 |
|---|---|---|
| Test5 现在进行中的足球，哪些只命中了热门球队？按比赛去重，主客队分别列出 | `CT-LIVE-GROUP`、`live-football-hot` | 比赛集合、联赛和两侧球队的命中、重叠与去重。零命中可成立，进行中为空则对账阻塞。不能据此断言排序 |
| Test5 运营后台这篇英文资讯已经置顶，网页和手机显示的是同一篇吗？只读检查 | `CT-NEWS`、`cross-end-sync` | 页面链接的 news_id、后台记录 id、详情、翻译组、标题与语种。指定对象需要单独确认。套件抽样不能证明指定文章或刚刚发布的时延 |
| Test5 管理员关掉中场广告后，另一台手机仍在播。对比恢复时间，不要改配置 | `CT-ADS-HALF`、`CT-STREAM`、`CT-TRACE` | 场次、阶段、活动、配置版本、第二名观众、最后广告帧和恢复首帧。缺事件或第二设备时列出证据缺口 |
| 同一条消息撤回后，另一端切到全屏、断线再回来还在吗？ | `CT-CHAT-RECALL`、`CT-ROOM-MESSAGE` | 关联同一房间、msgId 和撤回事件。分别复核实时视图、历史拉取、重连、切流，保留未撤回消息作对照 |
| 订阅过作者又单买第一篇，没中退哪一笔？只查现有记录 | `CT-UGC-REFUND`、`CT-UGC-ACCESS` | 分清订阅权益、首笔合格单篇、活动快照、终态、原订单和冲正。金额与次数需账本证据，禁止通过问题触发真实购买或退款 |

以上是测试设计样例。任务可能只返回部分相关规则。缺对象、时窗、角色或终端时，先明确缺口。不能把一台 Chromium 的窄屏模拟写为 Android 或 iOS 真机通过。

## 资料从哪里来

本版在原有 12 条通用约定之上增加 96 条结构化场景，按检查范围分为 57 条只读设计和 39 条人工复核。涉及 107 份原型文本、用户端 14 个和后台 15 个变更版本、84 个目录接口、69 个角色菜单和 27 个历史配置键。归档记录包括批次 122 的 248 条、16.0 的 78 条、1.0–15.0 的 204 条和最终基线的 142 条。重复编号请用带目录的完整引用。测试设计覆盖量与实际可执行量分别见[审计](camel-platform-audit-20261215.md)。

| 想查的内容 | 入口 |
|---|---|
| 公开产品、测试站点、镜像和多语差异 | [架构与站点](../../packs/cameltv-sports/knowledge/01_architecture_and_mirrors.md) |
| 赛事、资料、球种和页面路由 | [体育主线](../../packs/cameltv-sports/knowledge/02_sports_core_and_routes.md) |
| UGC、直播、广告、用户和权益 | [业务规则](../../packs/cameltv-sports/knowledge/03_ugc_live_ads_and_user_flows.md) |
| 角色、导航与会话 | [管理后台](../../packs/cameltv-sports/knowledge/04_admin_console_17_domains_69_menus.md) |
| 原型与版本、接口、反例、证据编号 | [契约与来源](../../packs/cameltv-sports/knowledge/05_evidence_and_contracts.md) · [首日快照](../../packs/cameltv-sports/knowledge/evidence/test5-20261214.json) · [次日复测](fixtures/camel-test5-recheck-20261215.json) |
| 按业务原文反查管理菜单或配置项 | [69 个菜单和 27 个历史 Konfi 键](../../packs/cameltv-sports/knowledge/06_admin_konfi_lookup.md) |
| 跨端对账、数据库、服务日志 | [实操手册](../../packs/cameltv-sports/knowledge/07_cross_device_playbook.md) |
| 机器读取的规则与历史用例 | [12 组规则](../../packs/cameltv-sports/knowledge/rules/) · [672 条用例映射](../../packs/cameltv-sports/knowledge/case_links.json) · [接口目录](../../packs/cameltv-sports/api_catalog.json) |

`REQ` 有需求或版本依据，`STD` 是检查规范，`PATTERN` 是需要进一步验证的线索。`read_only` 允许设计只读核对，`review` 留给人工核查现有证据。资料不产生执行权限或已批准的 AIQE 验收条件。时间、版本或角色不一致时保留两组证据，明确哪一项要由产品或运营确认，不能把当前样本数量当作固定期望。

## 项目接入与接口约定

- 规则文件随项目包加载，确定性检索不依赖数据库向量或付费模型。分类别名、组合词、完整 ID、菜单、路由和配置键用于找候选。关联只读套件时还要满足触发词、主意图及球种约束。明确点名套件的请求另走套件风险判断。
- [`POST /api/v1/qa-agent/nl-dispatch`](fixtures/qa-agent-nl-dispatch.openapi.json) 在已鉴权、选定项目的会话内预览。下方请求省略鉴权。返回数据含 `plan.knowledge_refs`、`plan.coverage`、`plan.selected_suite_ids` 和 `plan.plan_key`。
- 前端确认执行时带同一输入和 `expected_plan_key`（64 位小写十六进制），设置 `execute=true`。平台重算当前动作摘要，发生变化时返回 `plan_changed=true`，不启动任务。旧调用方可省略摘要，无法获得这项预览一致性校验。摘要不具有审批效力。审批模板纳入未展开的变量、完整步骤和回滚，旧 L1 模板可能需重新审批。
- 需求规划按主场景输出正向、反例、边界与跨端检查点，人工复核项不可直接转成执行。用例编译器、变更分析、ReAct 和 AIQE 的项目上下文共用受限的知识输入。AIQE 只在当前项目唯一启用的可信包下补充业务依据，多包歧义需先处理。学习候选和人工笔记不可覆盖版本化规则。
- ReAct 的资料检索还会读取当前项目的需求、蓝湖页面与 OCR、可用知识切片。AI 先过滤项目、来源和有效版本，再排名。知识中心人工查询保留历史追溯能力。模型不可用时仍可做确定性规划，不能据此声称真实模型已经验收。

```json
{
  "pack_slug": "cameltv-sports",
  "instruction": "只读核对 Test5 进行中的篮球与热门球队、热门联赛的交集，列出无样本的部分",
  "execute": false
}
```

## 复跑与维护

在仓库根目录使用已安装后端依赖的 Python。默认仅检查文件、检索和离线计划，既不发业务请求也不执行套件。

```powershell
python scripts/qa/evaluate_business_knowledge.py --check --challenge
```

`--check` 检查引用是否可解析、原始标题首位下限与前三覆盖、问句回归及无关输入是否误调度。`--challenge` 同时报告另外两组问句。后加入的诊断样本的检索差距保留在报告中，脚本退出 0 不表示所有问句都命中。

**可选本地知识中心索引。** 下面的路径和项目号只适用于已完成迁移、绑定体育包的独立演示库。脚本不创建新库，也不从服务的连接串推断写入目标。第一次运行只预览。写入前核对项目、`previous_hash` 与目标 `hash`。不要用于线上库或 Test5 业务 MySQL。

```powershell
$dbFile = 'test-platform-v2/backend/data/platform-camel-business-kb.db'
$projectId = 1
$argsKB = @('--sqlite', $dbFile, '--project-id', $projectId, '--pack', 'cameltv-sports')
python scripts/qa/index_business_scenarios.py @argsKB
# 仅在首次导入、previous_hash 为空或已是相同版本时适用
python scripts/qa/index_business_scenarios.py @argsKB --apply --embed
# 对比同一版本的两种检索。输出 policy_replay 用于比较按候选数切换检索的收益
# 需要仅含该包有效切片的独立库和已缓存的本地嵌入模型
python scripts/qa/evaluate_business_knowledge.py --check --challenge --compare-index $dbFile --project-id $projectId
```

替换旧版本时显式传入 `--expected-hash <预览里的 previous_hash>`。发现人工改动、多个当前版本、摘要冲突或试图复活已删除的版本会停止。`--embed` 使用离线缓存，按 4 条一批计算，任一批失败整次 SQLite 事务回滚。缺模型可先不带 `--embed`，之后按同版本补齐。重复运行不重复创建，旧版保留为 `superseded`。回退时先停止使用问题版本，再从已审阅源码生成修订版，保留差异、审批和证据，不直接删历史数据。

### 新增场景的最小检查

1. 选 [BusinessScenario](../../test-platform-v2/backend/app/qa_agent/schema.py) 对应领域。使用唯一 ID，补齐 `precondition`、`detail`、`negative`、`boundary`、`cross_end`、`scope`、`oracle_layer` 和 `refs`。每条应能明确比较哪两个观察值，何时判阻塞。
2. 在规则中增加真实别名和有区分度的组合词。只有通过审查的只读套件才写进 `related_suites`，补 `dispatch_terms`。不要让“首页”“后台”“移动端”单独触发大范围工作。新服务应先核对契约、业务信封、对象键、环境和清理规则。
3. 核对蓝湖原型、变更日志与对应版本。重复历史编号附上文件路径。接口目录里出现一个方法不代表获得执行资格。私有配置只保留键、约束、来源与适用范围。共享文件不得写入 Cookie、设备标识、原始日志或个人数据。
4. 在[回归题](../../packs/cameltv-sports/knowledge/intent_benchmark.json)增加单意图、复合问题和相似反例，另留未参与调词的新样本。执行上方校验、[后端回归](../../test-platform-v2/backend/tests/test_qa_agent_business_knowledge.py)和前端知识页测试。保留真实环境观察与模拟测试的不同标签。
