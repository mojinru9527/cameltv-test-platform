# 体育 QA Agent 实现记录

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
