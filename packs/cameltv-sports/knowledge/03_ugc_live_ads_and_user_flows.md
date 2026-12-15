# 资讯、UGC、广告及用户状态

## 资讯列表、搜索和 FAQ

- 体育资讯使用 `POST /camel-service/ee/news/list_visible`。Test5 使用 JSON `{"page":2,"size":3,"sportType":1}` 得到 `data.current=2`、`data.size=3`。先核业务码和回显分页再取 `data.records[].id`、`sport_live_news_title`、`groupId`、`language`、`audit_status`、`top` 与 `publishTime`。切语言并不保证同一翻译版本仍使用相同记录 ID。
- `pageNum/pageSize` 这组请求也返回 HTTP 200，但服务器回到第一页和默认大小。使用 `current` 传页码同样不能证明已翻页。缺样本与列表空态分开报告。
- 分类取 `GET /camel-service/ee/news_kind/list`。详情和关联按版本及标签核对。可见范围与推荐优先级见 CT-NEWS、CT-NEWS-RELATED。
- 热门搜索使用 `POST /camel-service/ee/search/hot`。足球、篮球和用户搜索历史分别核对。关键词请求使用 `POST /camel-service/ee/search/query`，取球队类别时检查 `data.team.records`。搜索页发现目标指向其他环境时只记录去参域与路径，留在当前环境。
- `GET /camel-service/ee/faq/list` 能提供帮助条目，页面是否自动跳转、未解决问题入口和客服配置另核 CT-FAQ。反馈按 CT-FEEDBACK 区分未填、分类、长度、附件、联系方式和重复提交。

## UGC 与会员权限

未登录、已登录未关注、仅关注、有效订阅、订阅到期和已单篇解锁应分开取样。保存文章、作者、解锁方式及生效区间的脱敏对应关系。封面与摘要可见不能证明付费正文已解锁。关注不自动获得订阅权益。首单活动需独立核资格、首笔有效记录、赛事终态和原流水。不得通过真实购买来补样本。

## 广告投放与可见性

Test5 浏览器访问 `POST /account-service/ee/ads/activity/get`。请求包含测试设备头 `deviceId`，正文按 `displayPlatform`、`sportType`、`displayPage` 建模，分别保留 PC、H5、球种与页面。设备标识在一次频控实验内保持一致，分组实验使用独立测试身份，证据只保存是否传入。

缺设备头的对照为 HTTP 200 且业务 `status=400`。补齐后为 `status=200`，返回 `data.adPagePositionData`。同时观察语言、地区、页面和 Popunder 频次与冷却区间。合法空投放、返回结构缺失、素材失败、渲染被挡和用户错误跳转是五种不同结论。

检查注册、搜索、播放器、Stats 表格和关闭按钮可操作性。记录异常 iframe、占位标题及未知外链，禁止跟随广告、执行配置脚本或点击外站。用两名观察者验证中场广告结束与恢复播放，见 CT-ADS-HALF。

## 登录、收藏与恢复

使用项目受控测试身份，保留测试别名。账号、密钥、设备 ID 和会话信息不可进入知识库。仅限本地模拟的套件不得作为环境结果。

收藏按目标类型和对象核对初态。历史接口表现为切换，不能假设重试幂等。超时先读回同一对象的当前状态。若无初态、非独占身份或无恢复证明，记录待核并停止自动处理。团队、联赛、球员、资讯的收藏列表不能混用。DB 中按用户汇总的计数无法证明某项收藏已生效。

旧例中的反馈拒绝和收藏回滚属于历史观察。本轮未提交反馈、变更收藏、生成订单、调整配置或触发结算。
