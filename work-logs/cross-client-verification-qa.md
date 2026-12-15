# 多端业务核验回归记录

2026-12-15 在独立开发工作树执行。对照组为同一机器、相同解释器和依赖、干净检出的 `origin/main@285f095`。未推送代码、启动线上巡检、修改生产数据或外发通知。首轮自检后追加 Test5 实测，按批准执行一次测试账号写入与恢复。 [本轮结论和用例对照](#追加实测与最终回归)见文末。

## 首轮业务核验

- 资讯按后台「内容管理 → 资讯列表」的同一条已上线记录，验证球类和「上线网站」的四种组合。覆盖同时勾选主站和 bball1、未勾选、站点别名、两个域名共用 node、相似前缀、空集合及缺失字段。核对记录 ID、news_id、翻译组、语言和标题。首屏、切换、切回单独判定。分页未覆盖和证据缺失不能证明隐藏。
- [公开诊断](../scripts/qa/check_news_first_paint.py)用 `python scripts/qa/check_news_first_paint.py --test5` 在 09:42、11:16 UTC 两次复现主站足球首屏混显。PC 与 H5 各 15 篇中有 10 篇匹配足球，5 篇只命中篮球列表。两端切至篮球 11/11 匹配，切回足球 15/15 匹配。退出码 1 表示检出了混显。后续正确结果不能撤销首屏反例。
- 后台独立抽查那 5 个 news_id。5 篇均为已上线、已通过审核的篮球稿，均已勾选主站 `camel`。后续检查中断，临时 Cookie 未落盘，无法再证实会话已经退出。仅释放本次租约并将 Test5 `admin_test` 槽位置为 `QUARANTINED`。未解锁或更换账号，首轮其余部分仅进行公开只读检查和隔离回放。
- [9 站公开记录](../docs/sports-qa/fixtures/test5-news-by-site-20261215.json)含 30 次观察。与主站共用节点的 `camel_is` 亦出现 5/15 混显。`bball1` 篮球 11/11、`g4_camel2` 足球 3/3 及篮球空态、`g6_camello` 足球 2/2 均与对应公开列表一致。`g2_score`、`g5_goals365`、`to_camel3`、`score_id` 各有 4、4、5、11 篇无法按足球列表核实，缺少独立球类选中标记，保留待核验。脚本退出码 0、1、2 分别表示本次未见混显、存在混显、证据不足。
- 只指定一个球类时，即使目标稿件正确展示，同屏其他稿件跨球类仍会报错。仅 H5 出错时 PC 保持独立结论。干净页面不追加请求，双栏目站点有未归类链接时两端共用一次另一球类的首页查询。单栏目站点无法归类的链接阻止整题通过。
- 隔离回放覆盖聊天室撤回、异房对照、重连及切流，中场广告关闭后的正确直播流、首帧、时钟推进和回前台。反例含设备重复、项目或事件错误、时间越界及来源未配置。截至首轮结束尚无真实 Android、iOS、聊天室、广告、Konfi、数据库或日志的联调验收结论。

## 请求开销与离线评估

| 目标 | 完整套件每轮 | 按目标每轮 | 各轮目标结论 |
|---|---|---|---|
| 球队阵容 | 10 次 HTTP、5 次页面访问 | 2 次 HTTP | 通过 → 失败 → 通过 |
| 球员基本资料 | 10 次 HTTP、5 次页面访问 | 2 次 HTTP | 通过 → 失败 → 通过 |
| 联赛名称 | 10 次 HTTP、5 次页面访问 | 2 次 HTTP | 通过 → 失败 → 通过 |

9 组对照使用相同模拟传输。保留的请求方法、地址、参数和请求体逐一比较。目标接口返回 503 时两方案均报失败，恢复后均通过。直接 HTTP 调用从 90 次减至 18 次，未使用模型。结果只说明这三个样例的裁剪效果。

读取原审计挑战题和保留题作离线对照，未引入其他分支代码。与三条业务链直接相关的 Q09、Q15、Q22、Q30、B18 均在前三条规则中包含所需引用，未覆盖的条件保留待复核。14 道无关题均未启动执行，其他 51 道业务题未误入这三个专用流程。这组对照不能证明 56 道业务题全部自动验收，也不构成独立盲测。

## 首轮后端回归

Windows、Python 3.12、隔离 SQLite 测试库。对照组和本分支分别将 `tests/**/test_*.py` 按路径排序，每组最多 30 个文件，单进程串行执行 `python -m pytest -q --continue-on-collection-errors --tb=short --disable-warnings --junitxml=<本组报告> <文件列表>`。各 11 组，主干 308 个文件，本分支 311 个文件。对照每组最后一次完整 JUnit，按类和用例名去重。含失败的批次退出 1，其余退出 0。下表记录两边全部未通过和跳过集合。

| 版本 | 记录 | 通过 | 失败 | 收集错误 | 跳过 |
|---|---:|---:|---:|---:|---:|
| main 285f095 | 2,892 | 2,871 | 17 | 1 | 3 |
| 本分支 | 3,068 | 3,047 | 17 | 1 | 3 |

原有用例无删除、无状态变化。新增 176 条全部通过。QA Agent 相关 201 条全部通过，其中资讯 81 条、事件与组合任务 68 条、账号恢复与历史 18 条、其他模块 34 条。

第 10 组一次执行中 396 通过、1 失败。Playwright 的 JavaScript 进程在本地探索测试中报告内存耗尽，未收集齐 3 个页面。已经保留错误日志。未改断言或超时，整组串行重跑 397 条全部通过，退出 0。

随后为本地浏览器用例增加禁用的关闭控件，验证观察工件记录点击超时、已关闭数保持 0。原有三个页面及回放断言均保留。可选交互记录只用于诊断，不能证明中场广告事件已经生效。

`test_aiqe_v162_governance` 两边收集时均缺少 `.github/workflows/aiqe-v16-gates.yml`。3 项 PostgreSQL 并发检查在 SQLite 环境跳过。

| 批次 | 用例 | 主干 | 本分支 |
|---|---|---|---|
| 1 | `tests.e2e.aiqe.test_v16_017_platform_chain::test_tc_010_agent_task_platform_chain` | failure | failure |
| 1 | `tests.e2e.aiqe.test_v16_018_agent_task_api_e2e::test_agent_task_api_full_chain` | failure | failure |
| 3 | `tests.test_aiqe_local_runner_heartbeat::test_heartbeat_missing_manifest_is_non_fatal` | failure | failure |
| 3 | `tests.test_aiqe_local_runner_heartbeat::test_heartbeat_success_returns_data` | failure | failure |
| 3 | `tests.test_aiqe_local_runner_heartbeat::test_heartbeat_unauthorized_is_non_fatal` | failure | failure |
| 3 | `tests.test_aiqe_local_runner_resolver::test_local_runner_declares_api_kind` | failure | failure |
| 3 | `tests.test_aiqe_local_runner_resolver::test_resolve_missing_secret_raises_without_echoing_value` | failure | failure |
| 3 | `tests.test_aiqe_local_runner_resolver::test_resolve_node_outputs_secret_fixture_env` | failure | failure |
| 3 | `tests.test_aiqe_release_audit::test_repo_release_audit_is_clean` | failure | failure |
| 4 | `tests.test_aiqe_ui_device_executor::test_playwright_missing_browser_blocks` | failure | failure |
| 4 | `tests.test_aiqe_v162_agent_benchmark::test_a5_with_real_sha_audits_read_git_diff` | failure | failure |
| 4 | `tests.test_aiqe_v162_governance` | error | error |
| 5 | `tests.test_aiqe_v16_019_agent_tool_loop::test_a5_gathers_regression_plan_when_refs_present` | failure | failure |
| 5 | `tests.test_aiqe_v16_019_agent_tool_loop::test_read_git_diff_returns_server_derived_evidence` | failure | failure |
| 5 | `tests.test_aiqe_v16_025_audit_closure::test_ledger_covers_required_audit_items` | failure | failure |
| 5 | `tests.test_aiqe_v16_025_audit_closure::test_report_is_fresh_and_check_passes` | failure | failure |
| 7 | `tests.test_batch258_node_cli.TestNodeProtocolOverHttp::test_evidence_upload_rejects_traversal_name` | failure | failure |
| 7 | `tests.test_batch258_node_cli.TestNodeProtocolOverHttp::test_payload_and_evidence_roundtrip` | failure | failure |
| 8 | `tests.test_batch48_postgresql_concurrency::test_parallel_admin_link_requests_return_one_success_and_conflicts` | skipped | skipped |
| 8 | `tests.test_batch48_postgresql_concurrency::test_parallel_import_is_idempotent_and_counts_do_not_drift` | skipped | skipped |
| 8 | `tests.test_batch48_postgresql_concurrency::test_parallel_module_extraction_converges_on_one_tree` | skipped | skipped |

## 首轮前端与端到端

| 命令 | 退出码 | 结果 |
|---|---:|---|
| `npm ci` | 0 | 使用现有锁文件 |
| `node node_modules/vitest/vitest.mjs run --pool=threads --maxWorkers=1 --no-file-parallelism --shard=N/4` | 各 0 | 4 组串行，94 个文件互不重复，439 项通过 |
| `npm run typecheck`、`npm run lint` | 各 0 | 通过 |
| `npm run build` | 0 | 限制并发与堆后构建成功。校验入口引用的 7 个资源及 59 个 JS 文件 |
| `npm run test:a11y:ci -- --workers=1 --retries=0` | 0 | 31 项通过。含任务页和报告页，旧书签按实际跳转目标核对 |
| `npm run lighthouse:a11y` | 0 | 登录页无障碍 1.0 |

用临时 Playwright 用例启动构建后的 SPA、FastAPI、隔离测试库和项目包。Test5 依赖使用模拟传输，注入一篇勾选主站和 bball1 的篮球稿及足球首屏误展示。分别在 1440 和 390 宽度建任务、查看结果和报告。两轮均标明回放且报失败，模拟后台查询共 2 次，公开列表查询共 6 次。每个流程内相同的 QA Agent GET 无重复有效请求。表单、结果、报告无水平溢出，目标区域 axe 未发现 WCAG 2.0/2.1 A、AA 违规，未捕获页面异常。临时用例退出 0。构建产物、浏览器数据和测试库不入库。

## 首轮交付检查

| 命令 | 退出码 | 结论 |
|---|---:|---|
| `pwsh -NoProfile -File scripts/git/dev-gate.ps1 -RepositoryPath .` | 1 | 全仓异常处理及两项前端依赖审计阻塞 |
| `pwsh -File scripts/git/scan-common-bugs.ps1`，先用 `-WriteBaseline` 记录主干，再用 `-BaselinePath` 比较 | 1 | 主干 53、本分支 34 条 HARD，按路径行号和内容比对无新增，余下均在未改文件。WARN 两边均 370 |
| `ruff check app/ --select F821`、QA Agent 范围的 `ruff check` | 各 0 | 通过 |
| `python scripts/ci/quality_ratchet.py` | 0 | 对照主干，Ruff 417 → 395，mypy 152 → 89，均无新增 |
| `pip-audit -r requirements.txt` | 0 | 未报已知漏洞 |
| `python -m pytest tests/test_route_layer_orm_ban.py tests/test_route_inventory.py` | 0 | 4 项通过 |
| `python -m alembic heads` | 0 | 单头 `20261209_qa_agent_v2`，无新迁移 |
| `npm audit --omit=dev --audit-level=high` | 1 | 两版本生产依赖均报 7 项，6 中危、1 高危。高危涉及 react-router |
| `node scripts/ci/npm_audit_ratchet.mjs` | 1 | 综合门禁列出 20 个超出仓库快照的键，均可在主干有效审计中找到 |
| `npm audit --json --registry=https://registry.npmjs.org` | 各 1 | 有效报告各 48 项，按仓库脚本的包名与公告或传播来源生成的 94 个键完全一致 |
| `pwsh -File scripts/ci/check-oracle-layer.ps1 -SelfTest` 及变更文件检查，`check-aiqe-skills.ps1` | 各 0 | 通过 |
| `python scripts/ci/classify_ci_changes.py --files-from <变更清单>` | 0 | 前端与后端均应运行 CI |
| `git diff --cached --check` 与 `verify-ai-worktree.ps1 -RequireMetadata -ExpectedWorkflow direct -ExpectedExecutor codex` | 各 0 | 通过，仅包含任务文件 |

主干曾返回没有统计信息的空审计结果，未据此认定通过。后来两边的有效完整 JSON 比版本库的 89 键快照均多 26 键、少 21 键。不同时间和命令返回的公告数存在差异，按相同命令产生的有效报告对照。前端包清单、锁文件、审计基线、审计脚本与后端依赖清单逐字节一致。没有更新基线或降低门禁。

核对 [5 个 OpenAPI 操作](../docs/sports-qa/fixtures/qa-agent-verification.openapi.json)的引用、[使用说明](../docs/sports-qa/跨端业务核验.md)中的示例及本地链接。尚不满足合入条件。

## 追加实测与最终回归

[实测记录](../docs/sports-qa/Test5-真实验收-20261215.md)及[脱敏证据索引](../docs/sports-qa/fixtures/test5-real-acceptance-20261215.json)列出真实平台运行、采样时段、账号恢复、客户端证据和不足项。测试环境的正式业务验收未通过。以下代码测试和构建结果单独计数。

### Test5 实测

- 采用真实项目配置、测试库中的平台运行和真实 Test5 只读接口，验收对象为截图指定的 `lanqiu` 及一篇已存在的足球稿。PC 和 H5 使用不同浏览器上下文，Android 为 Windows 连接的 Android 14 真机。原稿核对了已打开的后台详情，重新访问时需登录。未用已隔离的后台凭据。
- `python scripts/qa/check_news_first_paint.py --test5 --site <站点> --news-id lanqiu --compare-html --serial` 在 `g3_tv` 和 `to_camel3` 各退出 1，分别检出足球初始列表混有篮球稿、未勾选的节点获得该稿。在 `bball1` 和 `g4_camel2` 各退出 0。共核对 10 张列表原图的摘要和目标稿链接。初始 HTML 和稳定后页面分开处理。
- `python scripts/qa/check_android_news.py --test5` 退出 0，限英语 News / All 的两张卡片。原生端未计入球类标签通过数。 `pwsh -File scripts/qa/check-windows-iphone.ps1` 成功读取 Windows 设备清单，状态 `PENDING_IPHONE`，未验证 iOS 自动化。
- `python scripts/qa/check_test5_match.py --test5 --active` 和指定比赛、实测路径的同房检查均退出 2。观察到同房重进，但无可核验的撤回消息。包含跟踪的主场次在内共 5 场比赛未取得中场广告位。公开配置 12/12 一致。缺少运营关闭、独立业务库、ELK 和配置版本。未使用平台运行库代替业务库。
- 真实运行中，核心、篮球及体育扩展分别通过 9、10 和 15 项。按目标裁剪 24 对请求、4 组混合检索与计划符合预期。三轮语种矩阵均 25/29，持续失败 4 项。广告合规缺少素材，未按通过处理。
- Test5 专用账号依据本次确认执行一次。8 项检查、2 项补偿通过，退出后未证实旧会话被拒，运行保持 `BLOCKED`。匿名调用收藏列表的业务 400 未用作退出证明。新模板增加退出前后受保护数据校验，只做了隔离验证。两个涉及的账号均已隔离，无持有租约。

### 最终代码结果

沿用首轮的同机主干对照、分组方法和独立数据库。本次后端 313 个文件，分 11 组。每组取最后一份完整 JUnit，与主干按类和用例名逐一比较。

| 版本 | 记录 | 通过 | 失败 | 收集错误 | 跳过 |
|---|---:|---:|---:|---:|---:|
| 主干 `285f095` | 2892 | 2871 | 17 | 1 | 3 |
| 当前本地分支 | 3142 | 3123 | 15 | 1 | 3 |

- 新增 250 条全部通过，原有用例无删除，无新增失败、收集错误或跳过。QA Agent 275 条全部通过，含资讯 85、事件 70、实网契约隔离测试 45、诊断脚本 23、账号恢复与历史 18、其他 34。
- 第 10 组初次 400 通过、1 失败，旧广告目录模拟值为无页面标识的平铺列表，按新校验不能访问图片。将该样本改为带 `displayPage` 及 `adPagePositionData` 的页面目录，并增加两张素材受检、违规域名检出且不访问的断言。保留单独的无页面标识阻塞反例。广告目标和契约测试 46 项全部通过，整组重跑 401 项通过，退出 0。
- 第 1、3、4、5、7 组退出 1，其余退出 0。失败、错误和跳过集合与首轮表格相同，唯独第 4 组的 `test_playwright_missing_browser_blocks` 与 `test_a5_with_real_sha_audits_read_git_diff` 本轮通过。此类用例受环境和时序影响，未认定修复。缺工作流文件导致的收集错误、SQLite 下跳过的三项 PostgreSQL 检查仍在。
- 前端按首轮同一命令分 4 组重跑，94 个文件 439 项通过。类型、lint、生产构建、31 项 Playwright 无障碍检查及登录页 Lighthouse 均退出 0。登录页得分 1.0，构建产物含 60 个 JS 文件，入口所引用的 7 个本地资源齐全。隔离回放重新核验桌面 1440 与手机 390 宽度任务、结果及报告，确认 Android 独立节点、iPhone 待接入提示可见，无横向溢出、脚本错误或目标区域 axe 违规。
- `dev-gate.ps1` 退出 1。与首轮相同的 34 条 HARD 均在未改文件，主干 53 条，以路径、位置及代码逐条对照无新增。WARN 均为 370。前端生产依赖审计仍有 6 中危、1 高危。完整审计报告 48 项，这次综合门禁列出的 19 个超出快照的键全在主干有效审计报告中。未改依赖、锁文件、规则或快照。
- 后端依赖审计、F821、Ruff 和 mypy 增量检查、路由守卫 4 项均退出 0。对照主干 Ruff 417 → 395、mypy 152 → 89，无新增诊断。工作树元数据、文档守卫和自测、AIQE 技能检查、CI 分类、暂存差异格式校验均退出 0。分类包含前后端。未将自动生成的旧批次截图和时间戳纳入提交。
- 收紧 L2 缺陷提交保护的负向用例，必须返回 `L2_CONFIRM_REQUIRED` 和 HTTP 422。再次运行 `tests/test_qa_agent_engine.py` 与 `tests/test_qa_agent_live_contracts.py`，51 项通过，未重复计数。以服务端 `pyproject.toml` 检查 QA Agent 代码、5 个受改测试模块和 3 个 Python 诊断脚本，Ruff 退出 0。
- 重新核对 43 次真实平台运行的 508 份工件，验证 12 次代表性运行的编号、工件集合摘要及结论，检查原稿截图摘要、账号回收、阶段与投放记录。核对本次新增的本地文档链接。原 README 中指向旧报告的 4 个链接在本工作树没有对应文件，维持原样。
