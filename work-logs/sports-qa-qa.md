# 体育测试 Agent QA 记录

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
