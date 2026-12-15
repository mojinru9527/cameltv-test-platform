# 来源、取样与判定边界

## 如何读一条规则

- `REQ` 指可回到指定需求、变更记录核实的行为。核对当前版本、站点和开关，原型示意数值不能直接变成断言。
- `STD` 是检查办法及证据要求。`PATTERN` 指历史用例、后期设计或观察到的现象，先核实是否适用。
- `read_only` 适用于设计只读检查，执行仍受目标环境、权限和工具策略约束。`review` 仅核对已存在的证据，缺样本就报告阻塞。所有层级都不能自动批准测试、写入或发布。
- `refs` 标记场景依据，`case_refs` 指历史相关用例。接口对应排查位置，菜单和配置键描述可能的源头，不能仅凭映射断言谁有最终决定权。

## 可追溯位置

| 标记 | 仓库相对位置 | 该来源能说明什么 |
|---|---|---|
| P | `tests/exploration/lanhu-assets/<名称>.txt` | 蓝湖提取文本。留意占位值、截断和后期标注，空文件不作依据 |
| U / A | `产品需求/更新日志-用户端原型-结构化.md` 和 `产品需求/更新日志-运营后台-结构化.md` | 以行首版本定位。用户端后期版本在同一行聚合，不据此声称每一条的精确上线版本 |
| T | [Test5 样本的 queries](evidence/test5-20261214.json) | 本轮接口信封、字段、是否有追踪键和部分样本规模。不得把数量固化为期望值 |
| C | `test-platform-v2/work-logs/evidence/batch-122/cases/<目录与文件>.json` 的 case_id | [用例索引](case_links.json) 覆盖 42 个文件的 248 条记录。244 个不同编号，必须合并相对路径与编号消除歧义 |
| V | `tests/exploration/体育平台-16.0.0-测试用例.md` 的 TC16 编号 | 78 条专项用例，补充球种隔离、快速切换和按项目投放。需确认的刷新和保留选择策略不作为硬断言 |
| L | [1.0.0 到 15.0.0 用例](../../../tests/exploration/体育平台-1.0.0-15.0.0-版本测试用例.md) 的 TC 编号 | 204 条历史记录。用例编号中的数字和原型日志的版本可能有偏差，按功能原文、端和发布日期复核 |
| F | [最终测试用例](../../../tests/exploration/体育平台-最终测试用例.md) 的 FINAL 编号 | 142 条记录。接口表使用用例标题列，保留功能、接口和体验的类别。旧版本备注与当前验证独立 |
| H | 样本中的 `history_sources` | 指向历史用例、项目政策、环境手册、本轮对照、菜单和本地执行记录统计。按具体来源辨识时间与范围 |

示例 `P:热门赛事` 对应 `热门赛事.txt`。`C:userend/live#SP-LIVE-001` 描述用户端播放，`C:admin/admin-live#SP-LIVE-001` 描述在播管理。只提供编号时应列出两个候选。`H:konfi` 只提取目录名和表单键，不导入样例配置内容。

2026-12-15 索引计 672 条来源记录，去掉文件名前缀后有 668 个不同编号。可搜 `L:TC220-UX-001` 了解筛选重置，或搜 `FINAL-MATCH-017` 定位 App 文字直播。每个编号定位一个主要场景，复杂用例的每个步骤仍需核对原文。跨版本重复描述不代表新的业务能力。

## 2026-12-14 Test5 只读抽样

北京时间零点后取得 28 个查询样本，包括 23 个 GET 和 5 个只读 POST，HTTP 均为 200。其中 26 个返回 status 200，一个使用 code 0 和 success，另一个是缺设备头的广告对照。27 个响应有 traceId。未保留真实追踪值、用户、令牌、设备或比赛对象内容。以下表格每行展示一部分字段，原始数量和后续配对样本见 JSON。

| 引用 | 方法和路径 | 业务层 | 结构线索 |
|---|---|---|---|
| `T:ads` | `POST /account-service/ee/ads/activity/get` | status 400 | 对照请求无 data |
| `T:article/home` | `GET /camel-service/ee/article/home` | status 200 | page、size、total、records |
| `T:article/kind_list` | `GET /camel-service/ee/article/kind_list` | status 200 | 数组，id、name |
| `T:article/match` | `GET /camel-service/ee/article/match` | status 200 | page、size、total、records |
| `T:article/refund_activity_state` | `GET /camel-service/ee/article/refund_activity_state` | status 200 | state |
| `T:basket_competition` | `GET /basketball-service/ee/sports_live/list_competition` | status 200 | hotRecords、records |
| `T:basket_team` | `GET /basketball-service/ee/sports_live/hot_team` | status 200 | 数组，id、name、logo、name_en |
| `T:basketball` | `GET /basketball-service/ee/sports_live/home_match` | status 200 | today、obs_group、living_group、hot_group、category_group |
| `T:block_competitions` | `GET /camel-service/ee/sports_live/block_competitions` | status 200 | 数组 |
| `T:faq/list` | `GET /camel-service/ee/faq/list` | status 200 | records、total、size、current、orders |
| `T:football` | `GET /camel-service/ee/sports_live/home_match` | status 200 | today、obs_group、living_group、hot_group、category_group |
| `T:football/match/analysis` | `GET /camel-service/ee/sports_live/football/match/analysis` | status 200 | code、results、success |
| `T:football/match/detail_live` | `GET /camel-service/ee/sports_live/football/match/detail_live` | status 200 | id、incidents、score、stats、tlive |
| `T:football/match/lineup` | `GET /camel-service/ee/sports_live/football/match/lineup` | status 200 | code、results、success |
| `T:general` | `GET /account-service/ee/client/general` | status 200 | ip、region |
| `T:grouped_hot_competition` | `GET /camel-service/ee/sports_live/grouped_hot_competition` | status 200 | list |
| `T:hot_match` | `GET /camel-service/ee/sports_live/hot_match` | status 200 | page、size、total、results |
| `T:hot_team` | `GET /camel-service/ee/sports_live/hot_team` | status 200 | 数组，id、name、logo、country_logo |
| `T:konfi-topic` | `POST /konfi-service/web/getDataById` | status 200 | 数组，text_bn、formKey、text_en、icon |
| `T:list_competition` | `GET /camel-service/ee/sports_live/list_competition` | status 200 | hotRecords、records |
| `T:loadAnchorsByMatchId` | `GET /camel-service/ee/sports_live/loadAnchorsByMatchId` | code 0，success 为真 | detail 下的 anchorIds、streams、robot |
| `T:news` | `POST /camel-service/ee/news/list_visible` | status 200 | records、total、size、current、orders |
| `T:news_kind/list` | `GET /camel-service/ee/news_kind/list` | status 200 | 数组，id、innerName、enName、arName |
| `T:odds` | `GET /camel-service/ee/forecast/queryOddsSummaryByMatchId` | status 200 | matchId、eu、asia、bs |
| `T:player/hot-players` | `GET /camel-service/ee/sports_live/player/hot-players` | status 200 | 数组，playerId、name、logo、notes |
| `T:replay/list` | `GET /camel-service/ee/replay/list` | status 200 | page、size、total、records |
| `T:search/hot` | `POST /camel-service/ee/search/hot` | status 200 | records |
| `T:search/query` | `POST /camel-service/ee/search/query` | status 200 | team |

- 足球进行中分组采到 217 个比赛条目，篮球 75 个，其中 6 个为状态 8。必须按球种和赛段分别处理，跨源关联时另按 ID 去重。
- 文章首页记录为空时只能验证空态。详情的主播查询使用 `detail`，本轮没有 traceId。不能强制要求所有成功都带 `data` 或 traceId。
- 广告与资讯的成对请求见 `controls`。同样 HTTP 200 可以对应广告业务错误，也可以对应资讯默认翻页。比较请求维度、回显值和目标实体。
- 9 个 Test5 根路径、7 个 G3 子路径和 1 个公开首页记录在 `entrypoints`。另有 6 个受控 Chromium 观察，涵盖桌面、移动视口、阿语、篮球、资讯和 FAQ。阿语实际布局为 rtl，篮球页采到篮球比赛链接。移动视口未验证原生 APP、媒体首帧、通知和外链。
- 管理后台动态导航和十个只读页面抽查见 [菜单映射](06_admin_konfi_lookup.md)。Konfi 受保护入口没有授权会话。本轮只确认公开专题 `sport_live_worldcup_telegram` 下发字段，不能据此判定其余键已生效。

## 契约差异与重新取证

Test5 的 camel-service OpenAPI 采到 203 个方法与路径对。目录内该服务原有 197 个，两边共有 196 个，7 个仅在现网契约、1 个仅在目录。新增差异含赛季比赛 v2 和后台维护动作。按 `openapi_camel_service` 中的 SHA-256 与差集复核。先确认目标部署和业务语义，不自动开放任何差异端点。

- 临近版本发布重新采样，记录 UTC 或明确偏移、环境、客户端、服务版本和可比的实体类型。对照样本只保留结构与汇总。
- 需求与实测冲突时同时列出两者，核权威版本和生效窗口。不能把本轮观测重新写成原始需求。
- 场景变更后复跑引用一致性、问句检索、隔离与知识中心导入校验。历史案例和人工复核通过前，模型提议停留在对应运行记录。
