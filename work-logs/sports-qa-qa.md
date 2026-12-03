# 体育测试 Agent QA 记录

## 2026-12-02 用户试跑后的修复与真实复测

用户已在平台批准同一冻结套件，未由AI代批。复测Session：8ba0e5a9-406c-429a-b8a1-c9b91d331fbd；Run：0deff742-fddb-4cf0-bd4d-09fe8bfe7a55。最终COMPLETED/PASS，首轮与最终均7/7；四个浏览器节点均有已归档、Hash校验通过的截图和Trace。只证明这7条只读用例，不扩大到完整业务验收。

修复原因：GET/HEAD策略误拦HTTPS CONNECT传输握手；体育串行后继PENDING节点被reconciler误判JOB_MISSING；后台菜单异步加载前即断言；完整页面截图未生成；日志JSON被直接截断导致无法读取错误；套件名称含固定“待审核”、审批缺少反馈、授权时间缺UTC偏移。

对应修复：CONNECT仅豁免传输方法校验，目标域名/端口/DNS/IP仍校验、浏览器业务POST仍拒绝；仅体育待派发节点在有效执行窗口内等待调度，陈旧任务仍收敛；体育文本断言按既定timeout条件等待；体育截图改为当前视口并记录失败原因；体育结构化诊断不再切断JSON；页面展示真实审批与过期状态、内联成功/失败反馈、具体错误/目标/实际页面和证据入口。

验证：体育/HTTPS传输/对账30项通过；原浏览器及请求拦截22项通过；前端5项通过，覆盖批准后状态更新与错误原因展示；typecheck、改动文件eslint、Ruff F821及quality_ratchet通过。真实本地UI登录后确认“已批准”和“通过7/7”可见，截图在忽略目录fix-ui-approved-pass.png。原失败运行保留，旧CONNECT拦截也能回看具体原因。未修改用例断言，未新批Workflow，未修改未来娃屿工作树或共享数据库。

以下为首次交付时的历史验证记录。

日期：2026-12-02。分支：feature/sports-qa-agent。执行器：Codex direct。

## 可复核的验证

- 体育专项与迁移：首次完整运行23项通过；覆盖项目开关、权限、审批有效期、冻结指纹、幂等、只读约束、取消、证据缺失/篡改阻断与迁移往返。
- 受控端到端：真实HTTP、Chromium和登录Cookie，经过外部节点领取、执行、上传、报告，3/3 PASS；篡改归档后报告BLOCKED。该结果仅证明执行链路，不是Test5产品验收。
- 前端137个测试文件、596项测试分10批完成，全部通过。体育页面3项测试覆盖禁用项目、人工确认审批与只读权限。
- 邻接模块定向回归144项通过。原407个API路径保留，新增11个体育路径。
- Ruff F821、新增Python文件检查、quality_ratchet通过；前端typecheck、lint通过。构建复核出现内存不足后，暂停本任务预览，串行重试通过（vite built in 19.65s）。
- 实际Test5：公开API响应、首页模块和后台登录态已进行只读观察；本地控制台已截图核查，7条套件保持Draft、未批准、没有产品运行记录。
- 当前机器Test5三域名解析到192.168.50.170，已为独立项目三域名/443/GET-HEAD配置单地址/32例外，未放开其他内网。SafeTargetValidator三域名校验通过，既有SafeHttpExecutor真实只读GET返回200。网络例外显式传给bootstrap，不自动推导或扩大。

## 全量回归与复测记录

原始分批结果、失败集合与复测日志保存在被Git忽略的 `artifacts/sports-qa/`。不能将原始失败批次写成全绿。

本地预览的WORKER_EXECUTION_ENABLED=false影响旧测试：ai_tasks worker生命周期、browserless gate、batch170登录态、batch259 guard、playground、playwright_executor和project_existence_guard。使用原测试默认配置复测已通过；回归入口现显式隔离这些预览开关，不修改产品逻辑或测试断言。

agent_task平台链路和canary保护各项单独复测通过，原始main源代码对应项也通过。4项git_head/traceability测试单独复测通过，原批次子进程git返回128。release_audit失败由新增migration head与Windows子进程选择错误Python导致：同步迁移基线及生成文档，发布判定改用sys.executable；迁移版本以外的原验收结论不变。

主机内存不足导致一次全量进程中断和第8批XML不完整。回归工具记录退出码，支持从批次恢复，不把缺失XML视作通过。最终完整结果以该目录summary及补测日志为准。

最终第8批恢复完成：255/255通过。后端307个文件共2921项，原始31项失败、43项跳过；31项失败逐项复测均通过。3项配置/链路复测、4项Git追踪复测、browserless与batch170两项复测、batch259与release_audit 21项、playground/playwright/project guard 55项均通过。未重新从头运行整套，不能标成一次全量全绿。23项体育与迁移首次完整通过，最终单独迁移再次1/1通过；最终第8批也包含体育相关用例。

## 验收边界

7条真实体育用例仍需负责人核对断言后批准。完整15条、Konfi实际密码、写入回滚、业务同步SLA、App和长期稳定性未验收。Web首批只检查静态/SSR模块，GET/HEAD策略阻断匿名登录与广告POST，不能据此宣称完整用户交互成功。采样一致性只证明同实体读值，不证明写后同步时延。

私有账号、节点令牌、后台storage_state、截图和日志不纳入提交。未推送、创建PR或合入任何分支。


## 2026-12-03：15条真实基线与差异诊断

真实结果：用户赛事l5ergphko9ljr8k，Session17c0d196-a31d-4552-9ca3-add89381d7ae，Run24b6ba2c-37b5-4a3d-8aa0-fd979d5edb06：8通过、1失败、6阻塞，46份证据。S09搜索href跨出Test5，仅观察未点击；S11正常登录后/nav未通过，其余5项缺资料/契约。前两轮各6/3/6保留；原7项人工运行4 PASS/2 FAIL/1 NOT_PROVEN，后台会话失效及PNG误拒均有证据。旧记录缺源码指纹，不宣称运行字节完全相同。

本次定向后端128项、Driver/报告61项通过；最终43项（体育23、基线17、PNG3）再次通过。前端6项、typecheck、改动文件ESLint及完整构建通过。quality_ratchet最终ruff395<=768、mypy89<=193，新增债务0。日志在artifacts/sports-qa/20261203。未重新执行本次双端全量；上一轮全量失败及复测集合保留在本文历史记录，不能称本次全量全绿。未进行推送/PR/发布验收。

本轮30分钟数据窗于2026-12-03 11:10:13上海到期，历史报告不受影响；新启动应FIXTURE_EXPIRED。源码守卫与PNG修复为本轮后补充，单测通过，不冒称已用最终源码重新跑过同场真实数据。完整可点击证据清单见同目录体育项目15条真实测试与失败分析.md。

最终页面复核：重启本分支服务后，真实本地登录并打开指定suite/session深链，确认8/15、失败1、阻塞6及S09跨域href原因可见；截图final-live-report-ui.png已目视检查。Oracle来源守卫40文件、技能守卫、worktree隔离、暂存私密值检查均通过。


## 2026-12-03续：每轮自动选进行中比赛

真实Test5连续两次GET观察均选择Suqian Chuwang vs Jiangsu Xuanyuan，ID l5ergphk3vj0r8k、采样状态4；来源和时间分别保存在artifacts/sports-qa/20261203/auto-live/discovery-round1.json及round2.json。这是实时选赛观察，尚不等于新模板15条已执行。模拟候选变化测试验证下一轮换场；无候选/网络故障/上海日期/恶意链接/重复冲突/未知引用/模板不变/同轮ID一致/幂等/派生图篡改均覆盖。最终测试数量和审批状态以下方补记为准。


最终验证补记：后端分组37+21+64=122项通过；前端7项、typecheck、改动文件ESLint、完整构建26.76秒通过。Ruff F821及quality_ratchet通过（395/89，新增0）。并行内存不足导致前端首轮中断；合并后端首组后停滞手动终止，未当作通过，串行分组复核通过。未重新跑全仓库。新规则套件b69282d1-777b-445d-9ce1-e0af8755f16d，指纹06bc0e6926ccf0487564dffa2eb7d1c087d64d2f6fbbfe400bc57caef39df813，页面已确认待审批、无固定数据过期提示且运行禁用。用户明确选择先填账号、暂不运行；未批准/启动动态15条。
