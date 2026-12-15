# Camel Live 业务知识与多端测试 · QA 对照

2026-12-15 · [使用指南](../docs/sports-qa/camel-business-guide.md) · [平台审计](../docs/sports-qa/camel-platform-audit-20261215.md) · [实现记录](camel-business-kb-dev.md)

**本地变更可供复核，发布判断为 BLOCKED。** 以两个独立工作树执行对照。没有改写历史运行、降低质量阈值、更新依赖基线或把单元测试计为产品验收。

## 1. 后端对照

Windows，Python 3.12.16，pytest 9.2.0。同一虚拟环境，测试在各自工作树隔离运行。按相对文件名排序、每 30 个文件一批，11 个串行进程。为保留其余用例证据，收集阶段遇错后继续。保留收集错误的计数与非零退出码。

| 代码 | 测试文件 | 收集条目 | 通过 | 失败 | 收集错误 | 跳过 | 其中 QA Agent 通过 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 原版 main · `285f095` | 308 | 2892 | 2870 | 18 | 1 | 3 | 25 |
| 本地功能分支 | 309 | 2945 | 2924 | 17 | 1 | 3 | 78 |

按 JUnit 的类名和用例名逐项核对，包含参数化后缀。新增 53 条全部通过，移除 0 条，新增失败或错误 0 条。原版 19 个失败或错误中，本轮仍有 18 个。原版与本轮均跳过 3 个独立 PostgreSQL 并发用例。缺少浏览器的模拟用例在原版和本分支前一轮都曾先得到 DNS_RESOLUTION_FAILED，本轮得到预期的 BROWSER_UNAVAILABLE。依赖外部名称解析的差异不计为本次修复。

### 两边的失败、错误和跳过全集

| 批 | 测试标识 | 原版 | 功能分支 |
|---:|---|---|---|
| 1 | `tests.e2e.aiqe.test_v16_017_platform_chain::test_tc_010_agent_task_platform_chain` | failure | failure |
| 1 | `tests.e2e.aiqe.test_v16_018_agent_task_api_e2e::test_agent_task_api_full_chain` | failure | failure |
| 3 | `tests.test_aiqe_local_runner_heartbeat::test_heartbeat_success_returns_data` | failure | failure |
| 3 | `tests.test_aiqe_local_runner_heartbeat::test_heartbeat_missing_manifest_is_non_fatal` | failure | failure |
| 3 | `tests.test_aiqe_local_runner_heartbeat::test_heartbeat_unauthorized_is_non_fatal` | failure | failure |
| 3 | `tests.test_aiqe_local_runner_resolver::test_resolve_node_outputs_secret_fixture_env` | failure | failure |
| 3 | `tests.test_aiqe_local_runner_resolver::test_local_runner_declares_api_kind` | failure | failure |
| 3 | `tests.test_aiqe_local_runner_resolver::test_resolve_missing_secret_raises_without_echoing_value` | failure | failure |
| 3 | `tests.test_aiqe_release_audit::test_repo_release_audit_is_clean` | failure | failure |
| 4 | `tests.test_aiqe_v162_governance` | error | error |
| 4 | `tests.test_aiqe_ui_device_executor::test_playwright_missing_browser_blocks` | failure | passed |
| 4 | `tests.test_aiqe_v162_agent_benchmark::test_a5_with_real_sha_audits_read_git_diff` | failure | failure |
| 5 | `tests.test_aiqe_v16_019_agent_tool_loop::test_read_git_diff_returns_server_derived_evidence` | failure | failure |
| 5 | `tests.test_aiqe_v16_019_agent_tool_loop::test_a5_gathers_regression_plan_when_refs_present` | failure | failure |
| 5 | `tests.test_aiqe_v16_024_image_evidence::test_git_head_is_full_sha` | failure | failure |
| 5 | `tests.test_aiqe_v16_025_audit_closure::test_ledger_covers_required_audit_items` | failure | failure |
| 5 | `tests.test_aiqe_v16_025_audit_closure::test_report_is_fresh_and_check_passes` | failure | failure |
| 7 | `tests.test_batch258_node_cli.TestNodeProtocolOverHttp::test_payload_and_evidence_roundtrip` | failure | failure |
| 7 | `tests.test_batch258_node_cli.TestNodeProtocolOverHttp::test_evidence_upload_rejects_traversal_name` | failure | failure |
| 8 | `tests.test_batch48_postgresql_concurrency::test_parallel_import_is_idempotent_and_counts_do_not_drift` | skipped | skipped |
| 8 | `tests.test_batch48_postgresql_concurrency::test_parallel_admin_link_requests_return_one_success_and_conflicts` | skipped | skipped |
| 8 | `tests.test_batch48_postgresql_concurrency::test_parallel_module_extraction_converges_on_one_tree` | skipped | skipped |

### 按现场记录分组

- 第 1 批的 V1.6 任务链返回 BLOCKED，预期为完成。
- 第 3 批的本机执行器心跳与解析依赖旧的 `app/services/sports_qa_auth.py`。发布审计还引用了缺失的 `.github/workflows/aiqe-v16-gates.yml`。
- 第 4 批有同一治理文件缺失引发的收集错误。A5 真实提交审计进入阻塞。缺浏览器用例存在名称解析与浏览器可用性判断顺序差异。
- 第 5 批的 Git 差异与回归计划两项触发 10 秒超时，另有 Git 完整提交标识断言失败。两项审计闭环检查仍引用缺失的治理工作流。
- 第 7 批两项节点 CLI 检查依赖旧模块 `app.services.sports_qa_evidence`。第 8 批三项并发测试需要专门的 PostgreSQL 集成环境。

以上给出观察到的首个阻塞点。复现依赖环境和仓库状态，不代表所有同名失败都有相同根因。不恢复已移除的工作流或模块来绕过检查。

## 2. 前端与接口

新版界面全量结果为 94 个文件、439 个不同用例全部通过，4 片 JUnit 计数一致。前端生产构建、34 项 Chromium 无障碍检查和登录页 Lighthouse 断言通过。随后补强了计划变化后移除旧按钮的异步断言，重跑知识和任务页 9 项专测、类型检查及 ESLint，全通过，任务页原有的异步更新警告已消失。

无障碍检查使用响应夹具。另用实际构建产物接到 FastAPI TestClient、测试用户和临时内存库，在 1440 与 390 像素宽的 Chromium 中验证实际配置包及 96 个切片。两端都能按历史用例号、Konfi 键和完整问句找到规则、展开目标规则的多端条件。篮球只建议 `live-basketball-hot`，中场广告跨设备恢复为待复核，无关天气问题无动作。修改提问后旧执行入口消失，1601 字输入禁用规划。共 30 次平台 API 调用，其中 6 次预览，无失败响应、浏览器异常或横向溢出，新增运行记录 0。浏览器请求在本机接入测试客户端，模型关闭，未测试真实登录流程、外部业务请求或原生应用。

新增 FastAPI 鉴权接口检查使用内存 SQLite 与测试用户。比对发布的 `NlDispatchIn` 与[接口快照](../docs/sports-qa/fixtures/qa-agent-nl-dispatch.openapi.json)。超过原 500 字上限的任务保留末尾篮球约束。预览后修改球种，持旧计划摘要请求确认时不创建运行。错误摘要返回 422，无关问题保持待复核。全程不调用外部模型。

## 3. 业务验收与数据边界

- [检索和调度结果](../docs/sports-qa/fixtures/camel-business-results-20261215.json)核验 672 条用例完整引用、历史标题与 190 道问句。对 70 道口语及诊断题，原版和当前版分别加载各自项目包，离线汇总与已记录快照一致。无关题中有动作的从 14/14 变为 0/14。业务题仍有 41/56 没有可直接执行的动作。
- 独立平台项目使用 96 个有效切片与相同数量的缓存模型向量，当前版本再次预览为 `unchanged`。开发样本、追加口语样本与诊断样本分别给分，审计保留遗漏和误命中。未进行在线付费模型的端到端验收。
- 在本机重跑实际索引对比，除耗时外所有已记录的汇总、摘要、题号与分组一致。按单题的规则前三名与混合检索偏差清单逐题复算 5 种策略共 350 个组合。纯规则、最多 1 个候选时切换、全混合分别找全 51、52 和 49 道业务题的所有目标，未据此调整默认策略。
- [12 月 14 日 Test5](../packs/cameltv-sports/knowledge/evidence/test5-20261214.json)包含 28 项查询、后台角色 69 个菜单、抽查 10 个页面框架、一次受控登出与租约回收、资讯同对象核对、广告无样本等记录。69 菜单全巡检为模拟，未宣称全部实际页面已验收。
- [12 月 15 日只读复测](../docs/sports-qa/fixtures/camel-test5-recheck-20261215.json)包含 9 步冒烟、26 条断言，以及足球 0/8 和篮球 17/24 的热门交集。两日站点语言矩阵均通过 25/29，4 个异常仍待确认。没有对线上站点执行写入。
- 私有 Konfi、业务 MySQL 与服务日志未实时接入。只使用公开下发、历史目录、文档约定、授权页面样本和本地平台汇总。原生设备、支付、派奖、真实消息事件与传播时延均保留为待验。

## 4. 本地代码与依赖门禁

| 检查 | 当前结果 |
|---|---|
| `scan-common-bugs` | **阻塞**。原版 53 HARD、370 WARN，当前 49 HARD、370 WARN。按文件和规则类型对照无新增 HARD。减少的 4 项静默吞异常来自 `react_agent.py` 的 3 项与 `runner.py` 的 1 项 |
| 后端 ruff F821、质量棘轮 | 均通过。ruff 395 项、mypy 89 项，基线分别为 768 和 193，两者新增键均为 0。对照检出单独运行棘轮为 417 项和 152 项，新增键 11 和 10 |
| 迁移和架构 | 单一迁移头 `20261209_qa_agent_v2`。路由无 ORM 和清单共 4 项通过。Oracle 检查自测、本次 30 份变更的 JSON 及 Markdown 和 6 个 AIQE 技能文件校验通过 |
| Python 依赖 | `pip-audit -r requirements.txt` 未报告已知问题。范围为该依赖文件，本次未改动 |
| npm 完整依赖 | **阻塞**。棘轮对照 89 个基线键，实际 92 个，新增 26、移除 23。规则按包与公告或传递来源计数 |
| npm 生产依赖 | **阻塞**。`npm audit --omit=dev --audit-level=high` 返回 1 个高危、6 个中危，涉及 react-router 及 css-what 相关依赖链。本次未改 package 清单、锁文件或审计基线 |
| `dev-gate.ps1` | **FAIL**。以上存量扫描和 npm 两项仍阻止发布。没有推送、创建 PR、合并或部署 |

## 5. 复跑

在两个独立检出目录使用相同解释器与依赖。从根目录执行以下命令。原版只执行它本身具有的回归和门禁工具，调度对照从当前分支使用 `--repo` 指定原版目录。

```powershell
$env:PYTHONUTF8 = '1'
$env:HF_HUB_OFFLINE = '1'
$env:PYTEST_ADDOPTS = '--continue-on-collection-errors'
python scripts/qa/sports_regression.py --batch-size 30
python scripts/qa/evaluate_business_knowledge.py --check --challenge
python scripts/qa/audit_business_plans.py --compare current
pwsh -NoProfile -File scripts/git/dev-gate.ps1 -RepositoryPath (Get-Location).Path
pwsh -NoProfile -File scripts/ci/check-oracle-layer.ps1 -SelfTest
pwsh -NoProfile -File scripts/ci/check-aiqe-skills.ps1 -RepositoryPath .
```

在 `test-platform-v2/frontend` 使用 Node 24，逐片执行 Vitest。项目内的页面和 Lighthouse 检查需要预览端口 4173 空闲。

```powershell
npm run typecheck
npm run lint
foreach ($i in 1..4) {
  npm run test -- --maxWorkers=1 --no-file-parallelism --pool=threads --shard="$i/4"
}
npm run build
npm run test:a11y:ci -- --workers=1 --retries=0
npm run lighthouse:a11y
```

最后复跑 53 个业务知识测试均通过。全量测试改动了一份历史 JSON 的生成时刻与两张历史截图，均已按基线恢复。Lighthouse 执行期间一次 Git 差异检查因本机内存不足而中断，浏览器任务正常完成。串行复查后上述三个文件与基线完全一致。原始日志与测试机路径不随本批提交。详细的项目索引、只读检索对照与业务使用方式见[指南](../docs/sports-qa/camel-business-guide.md)。
