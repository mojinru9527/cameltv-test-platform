# CamelTv 体育核心数据模型、赛事状态机与用户端路由拓扑

> 结合 2026-12-10 历史路线与 2026-12-14 Test5 抽样。下列路径是定位提示。优先从被测页面取得当前实际链接，样本数量不作为固定断言。

## 1. 用户端完整页面路由拓扑（SEO Slug 规范）
- 足球首页：`/`（桌面 `1440x900` / 移动 `390x844`）
- 篮球板块：`/basketball`（调用独立微服务 `GET /basketball-service/ee/sports_live/home_match`）
- 赛事预测 / Tipster 达人：`/tips`、`/tips/tipster/{uid}`
- 体育资讯：`/q/news`
- 赛事回放：`/match-replay`（足球）、`/match-replay/basketball`（篮球）、`/match-replay/{replay_id}`（回放详情）
- **比赛详情页（必须带 SEO slug，裸 `/football/match/{id}` 会 404！）**：
  - 常规详情：`/football/match-{home-slug}-vs-{away-slug}/{match_id}`
  - 动画直播态：`/football/match-{home-slug}-vs-{away-slug}/animation/{match_id}`
- 联赛页：`/league/{competition_name}` 或 `/r/league/{competition_name}`
- 球队页：`/team/{team_name}/{team_id}`
- 个人中心与 FAQ 可从 `/my`、`/my/faq` 进入。本轮 H5 未自动跳首条。按实际列表与详情分别核对。
- 篮球实际链接可含 `/basketball/game-`。不要用足球 URL 模板或只拼一个数字 ID。

## 2. 足球 & 篮球首页赛事分组（`home_match` 实测结构）
- 足球使用 `GET /camel-service/ee/sports_live/home_match`。指定日期时必须核对 `day=YYYYMMDD` 及本地自然日。仅动态选样可另取邻日并记录来源。
- 篮球使用 `GET /basketball-service/ee/sports_live/home_match`。分组名相似，单场字段和赛段含义需要按球种处理。
- `data` 顶层字段：
  - `today`: 当前业务日期 `YYYYMMDD`
  - `living_group`: **当前进行中比赛分组**（每项为 `{"competition": {id, name, name_en, logo, cur_round}, "match": [MatchObj...]}`）
  - `hot_group`: **热门联赛分组**（同结构）
  - `obs_group`: 主播/推流直播赛事分组
  - `category_group` / `country_group` / `other_group`: 按分类/国家分组赛事
- 单场 `MatchObj` 核心字段（25 项实测）：`id`, `season_id`, `competition_id`, `home_team_id`, `away_team_id`, `status_id`, `match_time`, `home_scores`, `away_scores`, `home_team`, `away_team`, `has_custom_stream`, `is_blocked`, `seo_blocked`, `coverage`, `round`, `pv`。

## 3. 赛事状态与跨球种差异

- 足球历史约定为 1 未开赛、2 至 7 作为进行中候选、8 完场。具体赛段与异常状态核当前契约和事件，不能用范围筛选替代 `living_group`。
- 2026-12-14 同轮样本中，足球进行中分组含 2、3、4、5，篮球含 2、4、5、6、7、8。用足球完场规则过滤篮球将丢失样本。篮球需按 `period_count`、分节计时与赛况明细核验。
- 主客比分、常规时间、加时、点球及取消赛分开。跳转前后复测相同 matchId，先排除观察窗口中真实发生的状态变化。

### 日期正反例与同场取样

在 2026-12-14 14:49（北京时间）的 [Test5 对照](evidence/test5-20261214.json) 中，不传日期和传当天日期都返回 HTTP 200、业务码 200，传入 `day=INVALID_DATE` 仍返回 HTTP 200，但业务码为 400 且无业务数据。这是本次环境的对照结果。若契约允许多种错误响应，先对照版本后再调整负向断言。

14:54 首轮 [核心冒烟](../suites/smoke-core.yaml) 的 9 个步骤全部通过。选赛源为足球首页 API 的进行中分组，优先当天，前后一天只用于寻找样本。按同一标识核对详情响应 `data.id`、桌面和移动视口可见同源链接末段。正常访问首页时一并取样，不重复打开首页。缺任一取样时标记阻塞，不能用名称相似、同一个变量自比、上轮结果或传入的默认值补齐。

此项只证明本轮一个样本的标识关联。比赛可能在观察期间完场，邻日样本也未必出现在当天首页。不得据此推断比分或动画同步、详情页可用性、运动员数据、原生 App 及当前所有场次均通过。

## 4. 热门体系与交叉核验标准接口
1. **进行中比赛**：`GET /camel-service/ee/sports_live/home_match`（取 `data.living_group`）或 `GET /camel-service/ee/sports_live/living_group_match`；篮球取 `GET /basketball-service/ee/sports_live/home_match`（`data.living_group`）。
2. **热门联赛**分别查询 `GET /camel-service/ee/sports_live/grouped_hot_competition` 下的 `data.list[].competitions` 和 `GET /camel-service/ee/sports_live/list_competition` 下的 `hotRecords`、`records`。分组目录和普通列表不要直接相加。
3. **热门球队**：`GET /camel-service/ee/sports_live/hot_team`（实测 90 支球队，字段 `id, name, name_en, logo`）与 `GET /camel-service/ee/sports_live/list_hot_team_match`。
4. **热门球员**：`GET /camel-service/ee/sports_live/player/hot-players`（实测 41 位球员，字段 `playerId, name, weight`）。
5. **热门比赛推荐**：`GET /camel-service/ee/sports_live/hot_match?page=1&size=10`（字段 `page, size, total, results`）。

## 5. 比赛详情 & 资料库下钻只读链
- 实时战况与文字直播：`GET /camel-service/ee/sports_live/football/match/detail_live?matchId=...`（返回 `id, incidents, score, stats, tlive`）
- 阵容使用 `GET /camel-service/ee/sports_live/football/match/lineup?matchId=...`。核对业务码、覆盖标志及 `data.success` 和 `data.results`。先确定是否已公布，单凭空值不能判通过。
- 赛前分析 H2H：`GET /camel-service/ee/sports_live/football/match/analysis?matchId=...`
- 赔率预测摘要：`GET /camel-service/ee/forecast/queryOddsSummaryByMatchId?matchId=...`（返回 `matchId, eu, asia, bs` 欧赔/亚盘/大小球）
- 比赛关联 UGC 文章：`GET /camel-service/ee/article/match?matchId=...&page=1&size=5`
- 比赛关联主播：`GET /camel-service/ee/sports_live/loadAnchorsByMatchId?matchId=...`
- 联赛/球队/球员上下文：
  - `GET /camel-service/ee/sports_live/get_competition_by_name?name=...`
  - `GET /camel-service/ee/sports_live/football/team_lineup?teamId=...`
  - `GET /camel-service/ee/sports_live/player/basic?playerId=...`
  - `GET /camel-service/ee/sports_live/player/getCompetition?playerId=...`
