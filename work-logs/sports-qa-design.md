# 体育 QA Agent 设计与偏差说明

## 2026-12-04续：开发进度与试运行观察

仅扩展本地批次元数据与派生报告，不新增API/SQL表或业务授权。新批次记录operator_events及实际case_ids；恢复、等待超时、异常与中断保留事件。历史记录缺少该字段时为UNKNOWN。trial_progress检查结束轮数、完整执行源码指纹、同版本、范围完整性、后台释放与事件，输出三轮观察及业务结果；失败轮仍单列。样本须有断言及证据ID，排除项不计入；数量达到仅提示复核可比性，不自动产生稳定率或放行。

真实试运行发现512 KiB保留上限截断HTTP200正文。选赛及跨天复核明确拒绝body_truncated，报LIVE_SOURCE_TRUNCATED。只对本机体育既有目标策略的max_response_bytes创建4 MiB新版本，不在执行器内越过服务端预算、不扩大访问权限，不改变公共默认；bootstrap预算专用模式保留其他策略字段，限512 KiB—8 MiB，无初始化/审批副作用。

数据：`sports_qa_suites` 保存项目/测试环境/Workflow/套件Hash及真实审批人和有效期；`sports_qa_sessions` 保存幂等身份、版本任务关联、执行Run及不可变套件快照。

执行：调用现有launch_run，HTTP请求只调度、不执行浏览器。AIQE NodeRun/StepAttempt/Assertion/Artifact为事实源。体育单独source_type；只有该source进入新增证据转换及目标收敛，其他source沿用原行为。

权限：mission:list读取；mission:execute导入/执行；execution:manage审批。项目开关默认为空。后台驱动以Secret引用注入独立storage_state；不引入任意脚本执行工具。

网络：已有服务端TargetPolicy与套件已批准origin求交，运行时再次检查期限，不允许扩大项目原授权；只读GET/HEAD、禁止跨域重定向；私网仍需管理员显式授权。

证据：上传要求fencing token；按job/attempt校验manifest，归入当前AIQE Attempt。Trace解包后逐文本成员结构化脱敏、已知凭据替换和归档大小约束；不对随机压缩字节套用邮箱正则，以避免合法Trace误拒。重新压缩后的证据独立计算存储Hash，报告再次读文件验Hash。

与原落地方案的显式差异：保留原版本任务run API，新增体育Session入口避免影响未来娃屿；体育Suite审核直接复用Workflow冻结而不让模型调用create_draft/launch工具；一致性首版仅做可比采样，不宣称实现写事件SLA；CLI loop承接首期周期运行，未新增自动审批权限。


## 2026-12-03：15条真实基线与差异诊断

新增类型化read_followup/select_entity/sports_comparison/live_guard，均无任意代码执行。受控只读POST固定4路径，策略快照保持字段并按套件收窄。后台/nav健康失败阻塞；源文件相对启动指纹变化阻塞。PNG解析CRC/文本块并保留密钥检查；动作失败优先于泛化成功断言，artifact.rejected归入证据诊断。可选fixture_expires_at必须含时区。无SQL迁移或新依赖。


## 2026-12-03续：每轮自动选进行中比赛

SportsMatchSelection可选类型声明固定live_football模式、60—3600秒窗口；本轮默认1800秒。固定Test5源按上海日期查询，限定足球路径并拒绝现网链接、状态冲突和屏蔽场次。模板替换仅限六个数据字段和六项赛事用例，不改变断言类型/来源或目标主机。复用launch_run graph_override冻结本轮图，不另批Workflow；体育目标策略在每步校验模板指纹、选赛快照指纹、派生定义和实际运行图。旧套件路径保持原样，无SQL迁移。


## 2026-12-03：账号生命周期与资讯配置映射

新增固定sports_business_check解释器，仅S04/S05/S08/S10/S12/S13/S14对应的固定模式；news_sports只允许football/basketball。账号POST只限固定登录/退出夹具，后台POST仅固定News/query只读查询；不扩大业务策略到save/audit。后台以正常登录创建自有会话，带Referer，finally退出并验证，证明写入fenced结果及证据。动态同场复选复用内容寻址图快照，单轮选赛时间/TTL独立，不改审批。


## 2026-12-04：显式排除及跨天复核

SportsExclusion可选元数据仅允许S09/S13、理由及来源，纳入冻结指纹；校验不重复且与执行范围互斥。报告scope_total=active+excluded，排除不计通过。日期适配限制相邻一天、重新GET业务日期且继续检查近期进行中可见性；源码指纹和证据校验保留，无SQL迁移。

## 2026-12-04续：连续验收恢复

复用原Session API，无新增数据库或接口。batch-state.json以fsync+原子替换在POST之前保存幂等键，未知响应重试相同键；已知Session仅GET。系统文件锁阻止并发写入，进程退出自动释放。恢复绑定平台/项目/版本任务/套件/轮数/间隔及套件指纹。每轮新任务前预检，等待超时保留原运行，不抢先取消登录租约；后台退出证明缺失停止下一轮。逐轮结果不可被后轮通过覆盖。
