# 体育 QA Agent 实现记录

## 2026-12-04：首用补齐与修订15项

本轮收口：最终默认配置轮Session 3c7e8e11-ee81-46b8-8e4f-227b27abf9b3（Run 3c115e2c-fe69-4e33-9e14-01b35198f218）15/15通过、0失败/阻塞，145份导出证据逐份校验SHA256，15项均匹配13个交付执行源码指纹。自动选中进行中赛事dn1m1gh9e4x0moe，同轮固定ID。4次后台退出及S10用户退出确认；S14足球/篮球与S15各连续2次采样一致。

两次有效中断恢复（cbfc6abd、850a2f5e）旧ERROR/结果未知和新PASSED尝试均保留，首轮通过数9、最终通过数10，不掩盖数据阻塞。两次运行中取消（1b9ee2fc、f78e52bf）含重复取消均通过，无RUNNING节点/尝试。临时90秒租约已按原.env Hash恢复，重启后正常轮实际认领均300秒。旧中断账本缺失、注入竞争、无赛事、重复取消及归档失败均保留；旧取消残留清理有独立before/after记录，不倒填通过。

最终137项相关后端检查、10项前端检查、类型/改动文件lint/构建及质量门禁通过；无新增Ruff/mypy债务。未跑本轮全仓CI。真实传播延迟/SLA仍未测得；只读采样不能替代源变更验证。仅体育分支本地交付，无推送/合并。

证据入口：artifacts/sports-qa/20261204/completion/体育15项首用补齐-真实测试与故障注入报告.md；verification-index.json含恢复、取消、源码、退出与配置复核。

追加sports_qa_recovery.py：在体育外部执行器领取载荷时先建立尝试记录；租约过期重领将旧尝试标为ERROR/unknown_result并追加新尝试，保留fencing及恢复事件。相同claim重复读取不重复追加，非体育及取消任务不改写。源码指纹现覆盖13个文件（含体育编排入口）。故障控制器固定在S09实际认领时注入，避免赛事前置检查瞬时结束造成错判。

新增业务变体登录弹窗、搜索结果、运营账号访问；登录真实点My→Phone Number页签→区号→表单提交→设置退出，finally校验Token失效。追加冻结sync_observation及API/服务端页面采样，报告/前端区分首次一致耗时和传播延迟。新增编译器--completion-checks资产，保留旧13/15记录。新增Worker单独停启和真实故障注入工具，不能中断其他运行/持有账号的步骤。首轮暴露重复采样文件重名，体育证据唯一命名、上传错误直报后复跑；未改变业务预期或批准指纹。

## 2026-12-04续：开发进度与试运行观察

新增trial_progress及trial-progress.json，连续汇总展示流程/业务双重进度、源码版本、中断事件和长期样本状态。补充docs/sports-qa/开发进度.md与看板当前入口，历史事实保留。续项还包含体育选赛及Runner资源预算传递修复，实际业务用例、批准范围和其他项目行为未改变。

后续定位并修复赛事正文截断：sports_qa_match_selection.py新增显式截断诊断；bootstrap-sports-local.py新增预算专用模式，体育独立DB的既有策略v3→v4，仅max_response_bytes由524288改4194304，旧版本保留。非体育项目、公共策略默认、现有域名/方法/CIDR/只读POST范围均未改变。源码变化后等待旧批次结束、重启体育专用服务，再开独立复验批次；原阻塞记录保留。

继续修复体育Runner恢复策略快照遗漏四项资源预算：仅sports_qa载荷恢复max_request_bytes/max_response_bytes/connect_timeout_ms/read_timeout_ms，保持服务端值和原权限/Hash。非体育载荷保持旧行为，公共TargetPolicy模块未修改。状态复核和同实体对比明确拒绝截断，不能把未知状态写成赛事已结束，也不以复核不可用掩盖原断言失败。每次改执行源码均等批次结束后再停/启体育服务，禁止热改运行图。

新增：模型与迁移、Pydantic schema、套件校验/服务/报告/证据/目标策略模块、体育API和前端页、CLI与PowerShell入口、测试和运行手册。

有条件扩展已有实现：AIQE dispatcher仅为sports_qa载荷增加标识；Resolver仅为sports_qa调用策略交集；执行收口仅为sports_qa导入证据并更新已脱敏状态；Runner读取环境凭据并为体育执行做上传前脱敏；Playwright可选storage_state默认None，既有调用不变。

11个新API均在 `/api/v1/sports-qa/`；原407个API保持。路由基线已检查旧集合是新集合的子集，只加入专项路径。

隔离：未修改main控制工作树或既有fix/aiqe-v162-audit-completion工作树；未复制private目录，不读取未来娃屿密钥。

运行和依赖：不引入Temporal、LangGraph或新包；使用现有Python3.12、Playwright、httpx和React依赖。当前默认node18不满足仓库要求，验证使用Codex捆绑的Node24。

迁移新增后同步追踪矩阵及两份生成文档的migration head。Windows下发布审计调用裸python会落到缺少yaml的基础解释器，修为sys.executable，继续使用现有校验逻辑与验收结论。预览启动脚本按本工作树路径与已知入口识别进程，兼容venv父进程退出，防止误用回收PID。


## 2026-12-03：15条真实基线与差异诊断

实现sports_qa_auth/comparison/queries/png四个服务、夹具编译与报告导出命令；扩展校验、策略、Runner、证据报告及专项UI。同一路由suiteId/sessionId切换重建工作区，审批反馈对应当前套件。启动脚本只管理本工作树进程。当前固定数据窗已过期；未实现每轮动态选赛，缺凭据步骤仍为阻塞资产。


## 2026-12-03续：每轮自动选进行中比赛

新增sports_qa_match_selection.py，扩展模板编译器--auto-live；launch_session先检查审批/环境/预检再发现数据并绑定本轮graph。运行记录包含完整只读选赛观察与校验值；无候选时注入明确数据阻塞到S01/S02/S06/S07/S09/S15，不伪造通过。UI显示规则、单轮窗口、赛事及无候选原因。提供不含实际凭据的填写模板和ignored私有副本。


## 2026-12-03：账号生命周期与资讯配置映射

新增sports_qa_business.py；重构后台认证为上下文作用域，Runner覆盖正常完成及异常退出。后台健康误判根因是缺少Referer，不是nav不存在。资讯从实际X_NODE与后台nodes/show/audit/language/sportType对应，S14两球类各一条。S10由公开My页误判改为真实设置页退出按钮；凭据不入套件。报告/前端展示账号释放和资讯映射。原始源码和轮次证据分别归档。


## 2026-12-04：显式排除及跨天复核

新增build_test5_scope及--test5-accepted-scope，输出suite.test5-current.json；前端与导出单列排除理由和基线/执行分母。改进discover_match跨天日历复核，报告展示calendar_note。后台登录finally退出和只读业务边界保持不变。

## 2026-12-04续：连续验收恢复

新增sports_batch.py及CLI batch模式；start-sports-acceptance.ps1校验体育分支、工作区、独立本地项目及输出子目录，从忽略文件读取平台凭据，只经环境变量传递并在退出时恢复。运行记录和报告位于忽略目录，不保存认证头。现有通用loop/run/watch行为保持原样，启动包装补充VersionTaskId。batch每批最多20轮，输出失败实际/期望、诊断、证据ID、排除理由及后台释放证明。

真实连续第二轮暴露S10页面503：新增BusinessCheck.navigate识别文档HTTP错误并保留状态证据；浏览器失败将browser_journey置false，错误信息带具体业务步骤及脱敏异常。避免“动作失败但business断言true”或只给笼统超时。实现文件指纹变化后已重启体育专用服务，再执行独立验证。
