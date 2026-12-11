# Agent 持续学习业务记忆

### [2026-12-10 03:15 UTC] 任务：帮我检查一下当前正在进行的比赛，是否存在热门联赛或者热门球队的比赛
- Test5 环境当前业务日期为 20261210，home_match 的 living_group 共 12 个联赛分组、22 场 status_id=2 的进行中比赛。
- grouped_hot_competition 返回 7 个热门分组共 72 个热门联赛；hot_team 返回 90 支热门球队，可作为热门交叉核验基准集合。
- UEFA Champions League（competition id z8yomo4h7wq0j6l，热门 weight=5）是 Test5 进行中赛事的主要热门联赛来源。

### [2026-12-11 02:28 UTC] 任务：帮我在测试5整理一批用户，在matchid为pxwrxlhl197kryk的比赛中持续发送弹幕消息，持续10分钟
- 弹幕发送唯一入口为 POST /account-service/ee/client/sendBarrage（需 uid/Node/dto），全库 900 接口中不存在弹幕撤回或删除能力，弹幕写入不可回滚。
- 弹幕写入后的唯一只读核验通路是 POST /account-service/ee/client/getHistoryMessage。
- 比赛 pxwrxlhl197kryk 在 Test5 真实存在，detail_live 返回 HTTP 200，data 含 incidents/score/stats/tlive 四段结构。

## [2026-12-11] 直播弹幕撤回与自动封禁高频必测场景规范
- 任何涉及聊天室/弹幕/撤回（`del_BARRAGE`）/自动封禁敏感词的新需求测试，**禁止仅测动画页（`/animation/<id>`）**，必须同步覆盖以下 4 个高频核心观看态：
  1. **PC 视频直播播放态（`/live/<id>`，`liveroom_show_danmaku=true`）**：验证视频区弹幕覆盖层与右侧聊天列表同步撤回、不报错；
  2. **PC 端全屏观看直播态**：通过播放器全屏控件进入 `document.fullscreenElement` 全屏后并发触发撤回，验证弹幕层与聊天区同步清除且全屏不被打断；
  3. **移动端 H5 竖屏（`390×844`）直播态**：验证移动端聊天区与弹幕层同步撤回；
  4. **移动端横屏/全屏（`844×390` + 全屏控件）直播态**：验证移动端全屏下并发撤回无残影、不退出全屏、历史 0 泄露。
- 自动封禁敏感词（`POST /account-service/ee/client/addForbidSensitiveWord`）当前面向纯文本弹幕（英文大小写不敏感 + 中文），测试用词避免包含 `_` 等特殊符号，且 `sendBarrage` 必须使用无空格紧凑 JSON + 标准 UUID `msgId` + `userMedal: []`。
- **直播流与弹幕撤回补充铁律（2026-12-11 补充）**：
  1. **需登录态观看的直播站点必须以真实登录态测视频画面**：先通过页面登录弹窗（Phone Number + 密码）解除 `"Log in to Camel to watch"` 遮罩并确认右上角头像与聊天输入框解锁，严禁只停留在未登录遮罩页截屏交差。
  2. **多流切流场景（`loadAnchorsByMatchId` 返回 `streams.length >= 2` 或多主播）**：必须在切流前撤回违禁消息 → 切换到流 2/备用流验证已撤回消息不复现 → 在新流上并发发违禁弹幕并验证 `del_BARRAGE` 正常撤回 → 切回流 1 复核；若当前测试比赛仅返回 1 条流，需明确标注 `BLOCKED（缺多流测试数据）` 并请测试推流/配双流后补测。
  3. **移动端真机边界（Android Chrome + iOS Safari）**：PC 端 Playwright 移动端视口模拟无法替代真机浏览器内核（尤其是 iOS Safari 原生全屏播放器下 HTML 弹幕层行为、WebSocket 前后台切换重连与触控键盘布局），凡涉及直播全屏弹幕交互的新需求，必须把 Android Chrome + iOS Safari 真机验收列为上线前强制人工/真机签核项。
