# 体育 QA Agent 实现记录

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
