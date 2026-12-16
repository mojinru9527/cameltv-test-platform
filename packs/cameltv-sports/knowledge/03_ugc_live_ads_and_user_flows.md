# CamelTv 内容/UGC/预测/广告合规与 C 端受控写操作契约

## 1. 资讯、搜索与 FAQ 模块
- **资讯列表**：管理后台「内容管理 → 资讯列表」决定投放。对于已审核、已上线的同一篇资讯，球类 `sportType` 必须与当前栏目相同，并且「上线网站」的 `nodes` 必须包含当前站点映射的完整 `node`。例如同时勾选 bball1 和主站的篮球稿可在两站篮球栏目展示，不应进入主站足球栏目，也不应进入未勾选站点。空勾选不代表全站。未知映射须补证。
- 后台 `POST /ee/sports_live/News/query` 用表单按 `news_id` 核对，前台 `POST /camel-service/ee/news/list_visible` 使用站点 `node` 头、`page/size` 和 `queryList` 中的 `sportType=football|basketball`、语言及目标 `news_id`。顶层 `sportType` 可能被忽略。详情链接键、记录 `id`、翻译组 `groupId` 和标题各有用途，不能互换。
- 站点使用各自的 node。Android 英语 News / All 使用独立的 `app` 节点作公开对照。聚合列表无法证明每个栏目正确，iPhone 接入前也不能借用 Android 或 H5 的结论。应单独核对首次列表、切换栏目和切回后的稿件，保留首次出现的反例。
- **资讯分类**：`GET /camel-service/ee/news_kind/list`（实测 14 个分类，含 `enName / arName / hiName / bnName / idName / esName / ptBrName / ptPtName / trName / ruName` 10 语种字段）。
- **热门搜索**：`POST /camel-service/ee/search/hot`（`sportType: 1` 足球 / `2` 篮球，各返回 10 条 `keyword / weight / jumpType / url`）。
- **关键词搜索**：`POST /camel-service/ee/search/query?page=1&size=10&content=Liverpool&type=team`（**已知红线 S09**：Test5 移动端搜索结果部分链接指向生产 `web.camel1.live`，自动化只观察断言，禁止点击跳离测试域）。
- **FAQ**：`GET /camel-service/ee/faq/list?page=1&size=10`（实测 12 条）。

## 2. 广告合规红线与实测契约
- Test5 使用 `POST /account-service/ee/ads/activity/get` 并带 `deviceId` 头、`displayPlatform`、`sportType`、`displayPage`。比赛页同时限定 `matchId`。HTTP 200 还需核对业务码、页面、广告位和实际素材。空目录不能证明广告合规或关停后恢复。
- **必检红线**：
  1. 广告素材 URL 严禁返回 404 死链；
  2. 严禁 popunder 恶意跳转到博彩/成人第三方域（如 BC.GAME）；
  3. 严禁出现 `https://undefined/` 异常 iframe；
  4. 广告浮层/登录弹窗严禁遮挡 `REGISTER`、搜索框或核心 Stats 数据表格（实网 VLM 巡检已抓到首页占位文案 `this is title`、标签截断及登录弹窗遮挡 Stats 表格缺陷）。

## 3. C 端认证与 L1 受控写后回滚契约（均已在 Test5 实网 9/9 验证通过）
- **C 端手机号登录**：`POST /account-service/ee/client/demo/login?countryCode=86&mobile=...&password=...`（Header `Device: WEB`, `node: camel`）→ 返回 `data.userId` 与 `data.token`；后续需登录接口须携带 `uid` + `accessToken` + `Authorization` 请求头。
- **收藏/取消收藏（幂等 Toggle 回滚）**：
  - 写入/切换：`POST /camel-service/ee/sports_live/favorite?objType={Team|Competition|News|Player}&objId={id}` → 首次返回 `data.currentStatus="Favorited"`，二次调用返回 `data.currentStatus="NotFavorited"` 实现零脏数据回滚！
  - 持久化校验：`POST /camel-service/ee/sports_live/list_favorite_team`、`POST /camel-service/ee/sports_live/list_favorite_competition`。
- **意见反馈边界校验**：
  - `POST /account-service/ee/feedback/commit`（JSON：`{"type": 1..6, "content": "..."}`）→ 实测 0 字空内容与非法分类（`type=99`）均返回业务码 `status=400` 拒绝（无脏数据写入）。
- **严格禁写红线**：严禁对 `payment-service` 充值/提现/订单支付、用户注销（`/unsubscribe/apply`）、全量删数据接口执行写操作。
