# CamelTv 体育核心数据模型、赛事状态机与用户端路由拓扑

> 全部接口字段与页面路由均于 2026-12-10 在 Test5 实网抓包验证。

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
- 个人中心与 FAQ：`/my`、`/my/faq`（自动重定向首条 `/my/faq/{faq_id}`）

## 2. 足球 & 篮球首页赛事分组（`home_match` 实测结构）
- 足球：`GET /camel-service/ee/sports_live/home_match`（可选参数 `day=YYYYMMDD`，上海时间午夜前后支持 ±1 天回退）
- 篮球：`GET /basketball-service/ee/sports_live/home_match`（结构完全同构！）
- `data` 顶层字段：
  - `today`: 当前业务日期 `YYYYMMDD`
  - `living_group`: **当前进行中比赛分组**（每项为 `{"competition": {id, name, name_en, logo, cur_round}, "match": [MatchObj...]}`）
  - `hot_group`: **热门联赛分组**（同结构）
  - `obs_group`: 主播/推流直播赛事分组
  - `category_group` / `country_group` / `other_group`: 按分类/国家分组赛事
- 单场 `MatchObj` 核心字段（25 项实测）：`id`, `season_id`, `competition_id`, `home_team_id`, `away_team_id`, `status_id`, `match_time`, `home_scores`, `away_scores`, `home_team`, `away_team`, `has_custom_stream`, `is_blocked`, `seo_blocked`, `coverage`, `round`, `pv`。

## 3. 赛事状态机（`status_id`）
- `1`: 未开赛
- `2`: 上半场 / 第一节 —— **进行中**
- `3`: 中场休息 —— **进行中**
- `4`: 下半场 —— **进行中**
- `5`: 加时赛 —— **进行中**
- `6` / `7`: 加时/点球大战 —— **进行中**
- `8`: 完场
- `9` / `10` / `12` / `13`: 推迟 / 中断 / 取消 / 待定

## 4. 热门体系与交叉核验标准接口
1. **进行中比赛**：`GET /camel-service/ee/sports_live/home_match`（取 `data.living_group`）或 `GET /camel-service/ee/sports_live/living_group_match`；篮球取 `GET /basketball-service/ee/sports_live/home_match`（`data.living_group`）。
2. **热门联赛**：`GET /camel-service/ee/sports_live/grouped_hot_competition`（实测 7 组共 72 个热门联赛）与 `GET /camel-service/ee/sports_live/list_competition`（返回 `hotRecords` + `records` 共 140 个联赛）。
3. **热门球队**：`GET /camel-service/ee/sports_live/hot_team`（实测 90 支球队，字段 `id, name, name_en, logo`）与 `GET /camel-service/ee/sports_live/list_hot_team_match`。
4. **热门球员**：`GET /camel-service/ee/sports_live/player/hot-players`（实测 41 位球员，字段 `playerId, name, weight`）。
5. **热门比赛推荐**：`GET /camel-service/ee/sports_live/hot_match?page=1&size=10`（字段 `page, size, total, results`）。

## 5. 比赛详情 & 资料库下钻只读链
- 实时战况与文字直播：`GET /camel-service/ee/sports_live/football/match/detail_live?matchId=...`（返回 `id, incidents, score, stats, tlive`）
- 阵容：`GET /camel-service/ee/sports_live/football/match/lineup?matchId=...`（未公布阵容时 `data=null` 属正常空态）
- 赛前分析 H2H：`GET /camel-service/ee/sports_live/football/match/analysis?matchId=...`
- 赔率预测摘要：`GET /camel-service/ee/forecast/queryOddsSummaryByMatchId?matchId=...`（返回 `matchId, eu, asia, bs` 欧赔/亚盘/大小球）
- 比赛关联 UGC 文章：`GET /camel-service/ee/article/match?matchId=...&page=1&size=5`
- 比赛关联主播：`GET /camel-service/ee/sports_live/loadAnchorsByMatchId?matchId=...`
- 联赛/球队/球员上下文：
  - `GET /camel-service/ee/sports_live/get_competition_by_name?name=...`
  - `GET /camel-service/ee/sports_live/football/team_lineup?teamId=...`
  - `GET /camel-service/ee/sports_live/player/basic?playerId=...`
  - `GET /camel-service/ee/sports_live/player/getCompetition?playerId=...`
