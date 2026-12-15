# 从后台菜单或 Konfi 键定位业务规则

## 运营后台按角色取样

2026-12-14 从 Test5 已登录角色的动态导航整理 17 个域、69 个菜单。用菜单名找规则，结合路径消除同名歧义。抽查的 10 页仅确认 HTTP 200、存在表格框架且没有登录表单。菜单数随角色变化。功能权限、查询结果、下发与用户可见性需要分开取证。

| 业务域 | 菜单原文 | 相对路径 | 本轮证据 | 关联场景 |
|---|---|---|---|---|
| UGC管理 | 订阅记录 | `/ee/ugc_management/SubAuthorRecord/index` | 仅导航 | `CT-UGC-ACCESS` · `CT-FOLLOW` · `CT-CREATOR-LEDGER` · `CT-AUTHOR-REPORT` |
| UGC管理 | 文章购买记录 | `/ee/ugc_management/BuyArticleRecord/index` | 仅导航 | `CT-UGC-ACCESS` · `CT-UGC-REFUND` · `CT-FOLLOW` · `CT-CREATOR-LEDGER` · `CT-AUTHOR-REPORT` |
| UGC管理 | 文章统计 | `/ee/ugc_management/ArticleStats/index` | 仅导航 | `CT-AUTHOR-STATS` · `CT-AUTHOR-REPORT` |
| UGC管理 | 创作者统计 | `/ee/ugc_management/AuthorStats/index` | 仅导航 | `CT-AUTHOR-STATS` · `CT-AUTHOR-REPORT` |
| UGC管理 | 文章列表 | `/ee/ugc_management/Article/index` | 页面框架已核 | `CT-UGC-RANK` · `CT-UGC-ACCESS` · `CT-UGC-REFUND` · `CT-AUTHOR` · `CT-MATCH-ARTICLE` |
| UGC管理 | 文章分类 | `/ee/ugc_management/ArticleKind/index` | 仅导航 | `CT-UGC-RANK` · `CT-AUTHOR` |
| UGC管理 | 创作者列表 | `/ee/ugc_management/Author/index` | 仅导航 | `CT-AUTHOR` |
| 活动管理 | 充值赠币活动 | `/ee/activity/RechargeActivity/index` | 仅导航 | `CT-COINS` · `CT-COIN-ORDER` |
| 消息管理 | 推送消息 | `/ee/msg_management/PushMsg/index` | 仅导航 | `CT-ROOM-MESSAGE` · `CT-MATCH-ARTICLE` · `CT-APP-VERSION` · `CT-PUSH` |
| 联赛及球队管理 | 热门联赛 | `/ee/sports_live/HotCompetitionGroup/index` | 页面框架已核 | `CT-LIVE-GROUP` · `CT-HOT-SORT` · `CT-CALENDAR` · `CT-LEAGUE` · `CT-STANDINGS` · `CT-SEASON-STATS` · `CT-WORLD-CUP` · `CT-DATA-NAV` · `CT-SPORT-PUBLISH` · `CT-MATCH-FILTER` |
| 联赛及球队管理 | 屏蔽赛事视频 | `/ee/sports_live/BlockCompetition/index` | 页面框架已核 | `CT-BLOCK-VIDEO` · `CT-MATCH-FILTER` |
| 商城 | 购买记录 | `/ee/sports_live/GoodsBuyRecord/index` | 仅导航 | `CT-DRESS` · `CT-MALL` |
| 商城 | 商品管理 | `/ee/sports_live/Goods/index` | 仅导航 | `CT-DRESS` · `CT-MALL` |
| 装扮管理 | 勋章 | `/ee/sports_live/DressUp/medal` | 仅导航 | `CT-DRESS` · `CT-MALL` |
| 装扮管理 | 头像框 | `/ee/sports_live/DressUp/avatar_frame` | 仅导航 | `CT-DRESS` · `CT-MALL` |
| 内容管理 | 客服地址管理 | `/admin/CsAddress/index` | 仅导航 | `CT-FAQ` · `CT-STATIC` |
| 内容管理 | FAQ管理 | `/ee/sports_live/faq/index` | 页面框架已核 | `CT-FAQ` |
| 内容管理 | 资讯分类 | `/ee/sports_live/NewsKind/index` | 仅导航 | `CT-NEWS` · `CT-NEWS-RELATED` · `CT-SPORT-PUBLISH` |
| 内容管理 | 资讯列表 | `/ee/sports_live/News/index` | 页面框架已核 | `CT-NEWS` · `CT-NEWS-RELATED` · `CT-NEWS-ENGAGE` · `CT-SPORT-PUBLISH` |
| 直播管理 | 在播管理 | `/router/livevideo/playing` | 仅导航 | `CT-STREAM` · `CT-COMMENTARY` · `CT-BROADCAST` · `CT-ANCHOR-SWITCH` · `CT-MICROPHONE` |
| 直播管理 | 直播间封面审核 | `/router/livevideo/cover` | 仅导航 | `CT-BROADCAST` |
| 直播管理 | OBS断流白名单 | `/router/obs/whitelist` | 仅导航 | `CT-STREAM` |
| 直播管理 | 录制配置 | `/router/livevideo/recordConfig` | 仅导航 | `CT-BROADCAST` |
| 直播管理 | 主播公告管理 | `/ee/account/AnchorNotice/index` | 仅导航 | `CT-ROOM-MESSAGE` · `CT-LIVE-PROMPT` · `CT-ROOM-NOTICE` |
| 直播管理 | LIVE房直播记录 | `/router/livevideo/record` | 仅导航 | `CT-BROADCAST` |
| 直播管理 | 赛程白名单 | `/ee/sports_live/MatchWhitelist/index` | 仅导航 | `CT-BLOCK-VIDEO` · `CT-BROADCAST` |
| 直播管理 | 开播记录 | `/ee/studio/OpenShowRecord/index` | 仅导航 | `CT-COMMENTARY` · `CT-BROADCAST` · `CT-ANCHOR-SWITCH` · `CT-MICROPHONE` |
| 体育直播 | 弹幕白名单 | `/ee/account/ChatWhiteUsers/index` | 仅导航 | `CT-CHAT-RECALL` · `CT-CHAT-MUTE` |
| 体育直播 | 热门搜索 | `/ee/sports_live/HotSearch/index` | 页面框架已核 | `CT-SEARCH-HOT` · `CT-SEARCH-RESULT` |
| 体育直播 | 自动封禁敏感词管理 | `/ee/account/ForbidSensitiveWords/index` | 仅导航 | `CT-CHAT-RECALL` |
| 体育直播 | 敏感词管理 | `/ee/account/SensitiveWords/index` | 仅导航 | `CT-CHAT-RECALL` |
| 体育直播 | 禁言管理 | `/ee/account/ForbiddenUsers/index` | 仅导航 | `CT-CHAT-MUTE` · `CT-USER-STATUS` |
| 体育直播 | 运营用户配置 | `/ee/account/CamelAdmin/index` | 仅导航 | `CT-CHAT-MUTE` · `CT-ADS-HALF` |
| 体育直播 | Banner展位管理 | `/ee/index/WebBanner/index` | 页面框架已核 | `CT-BANNER` |
| 体育直播 | 赛事推流记录 | `/ee/sports_live/MatchStreamingRecord/index` | 仅导航 | `CT-STREAM` · `CT-BROADCAST` · `CT-ANCHOR-SWITCH` |
| 体育直播 | 昵称敏感词管理 | `/ee/account/NameSensitiveWords/index` | 仅导航 | `CT-LOGIN` |
| 赛事预测 | 赛事预测列表 | `/admin/MatchForecastList/index` | 仅导航 | `CT-FORECAST` · `CT-HOME-NAV` · `CT-PREDICTION-LIST` · `CT-PREDICTION-CHANGE` · `CT-PREDICTION-RECORD` |
| 赛事预测 | 用户参与记录 | `/admin/MatchForecastUserList/index` | 仅导航 | `CT-FORECAST` · `CT-PREDICTION-LIMIT` · `CT-PREDICTION-CHANGE` · `CT-PREDICTION-RECORD` · `CT-PREDICTION-SETTLE` · `CT-PREDICTION-REPORT` |
| 赛事预测 | 奖励发放记录 | `/admin/MatchForecastRewardList/index` | 仅导航 | `CT-FORECAST` · `CT-PREDICTION-RECORD` · `CT-PREDICTION-SETTLE` · `CT-PREDICTION-REPORT` |
| 赛事预测 | 赛事预测风控设置 | `/admin/MatchForecastList/config` | 仅导航 | `CT-FORECAST` · `CT-PREDICTION-LIST` · `CT-PREDICTION-LIMIT` |
| 赛事预测 | 用户统计 | `/admin/MatchForecastUserStat/index` | 仅导航 | `CT-FORECAST` · `CT-PREDICTION-REPORT` |
| 赛事预测 | 每日统计 | `/admin/MatchForecastDailyStat/index` | 仅导航 | `CT-FORECAST` · `CT-PREDICTION-SETTLE` · `CT-PREDICTION-REPORT` |
| 广告管理 | 广告商管理 | `/admin/AdAdvertiser/index` | 仅导航 | `CT-ADS-DELIVERY` |
| 广告管理 | 广告白名单 | `/admin/AdWhiteUser/index` | 仅导航 | `CT-ADS-DELIVERY` |
| 广告管理 | 广告位管理 | `/admin/AdPosition/index` | 仅导航 | `CT-ADS-DELIVERY` · `CT-ADS-CAP` · `CT-ADS-POP` · `CT-ADS-VIDEO` · `CT-STARTUP` |
| 广告管理 | 广告素材管理 | `/admin/AdMaterial/index` | 仅导航 | `CT-ADS-DELIVERY` · `CT-ADS-VIDEO` |
| 广告管理 | 广告活动管理 | `/admin/AdActivity/index` | 页面框架已核 | `CT-ADS-DELIVERY` · `CT-ADS-HALF` · `CT-ADS-CAP` · `CT-ADS-POP` · `CT-ADS-VIDEO` · `CT-SPORT-PUBLISH` |
| 赛事管理 | 赛事回放管理 | `/ee/sports_live/MatchReplay/index` | 页面框架已核 | `CT-REPLAY` · `CT-REPLAY-ENTRY` · `CT-SPORT-PUBLISH` |
| 银钻任务 | 任务内容 | `/ee/task/TaskContent/index` | 仅导航 | `CT-TASK` |
| 银钻任务 | 邀请好友记录 | `/ee/task/InviteRecord/index` | 仅导航 | `CT-INVITE` |
| 银钻任务 | 任务完成记录 | `/ee/task/TaskRecord/index` | 仅导航 | `CT-TASK` · `CT-INVITE` · `CT-NEWS-ENGAGE` |
| 财务管理 | 充值订单管理 | `/finance/order/index` | 仅导航 | `CT-COINS` · `CT-COIN-ORDER` |
| 财务管理 | 充值渠道管理 | `/ee/payment/PaymentContent/index` | 仅导航 | `CT-COINS` · `CT-COIN-ORDER` |
| 财务管理 | 绿钻流水 | `/ee/finance/RedDiamondLog/index` | 仅导航 | `CT-COINS` · `CT-CREATOR-LEDGER` |
| 财务管理 | 提现管理 | `/ee/finance/WithdrawOrder/index` | 仅导航 | `CT-COINS` · `CT-CREATOR-LEDGER` |
| 财务管理 | 骆驼币流水 | `/ee/finance/GoldDiamondLog/index` | 仅导航 | `CT-UGC-REFUND` · `CT-COINS` · `CT-COIN-ORDER` |
| 财务管理 | 银钻流水 | `/ee/finance/SilverDiamondLog/index` | 仅导航 | `CT-TASK` · `CT-INVITE` · `CT-SILVER` · `CT-FORECAST` · `CT-PREDICTION-LIMIT` · `CT-PREDICTION-SETTLE` · `CT-MALL` |
| 财务管理 | 用户账户 | `/ee/finance/SilverDiamondAccount/index` | 仅导航 | `CT-SILVER` · `CT-COINS` · `CT-CREATOR-LEDGER` · `CT-MY-ACCOUNT` |
| 用户管理 | 举报记录 | `/ee/account/ReportUsers/index` | 仅导航 | `CT-CHAT-BLOCK` · `CT-USER-STATUS` |
| 用户管理 | 屏蔽记录 | `/ee/account/BlockSpeakRecord/index` | 仅导航 | `CT-CHAT-BLOCK` · `CT-USER-STATUS` |
| 用户管理 | 意见反馈 | `/ee/account/Feedback/index` | 页面框架已核 | `CT-FEEDBACK` · `CT-REPEAT` |
| 用户管理 | 用户列表 | `/router/user/list` | 仅导航 | `CT-LOGIN` · `CT-FAVORITE` · `CT-DB` · `CT-MY-ACCOUNT` · `CT-USER-STATUS` |
| 风控管理 | 聊天文案百名单 | `/ee/account/ChatWhiteText/index` | 仅导航 | `CT-CHAT-RECALL` |
| 系统管理 | token管理 | `/ee/token/index` | 仅导航 | `CT-ADMIN` |
| 系统管理 | 日志管理 | `/router/system/log` | 仅导航 | `CT-ADMIN` · `CT-DB` · `CT-TRACE` · `CT-SYNC` |
| 系统管理 | 账号管理 | `/router/system/account` | 仅导航 | `CT-ADMIN` |
| 系统管理 | 角色管理 | `/router/system/role` | 仅导航 | `CT-ADMIN` · `CT-PREDICTION-REPORT` · `CT-USER-STATUS` · `CT-PUSH` · `CT-AUTHOR-REPORT` |
| 系统管理 | 菜单管理 | `/router/system/menu` | 仅导航 | `CT-ADMIN` |
| 系统管理 | 版本更新 | `/router/system/version` | 仅导航 | `CT-APP-VERSION` · `CT-STARTUP` |

## Konfi 配置目录

`H:konfi` 来自仓库中的历史目录。保留 27 个非空键和业务路径，排除两个文件夹、配置值、人员标识和脚本正文。关联表示排查位置，实际是否为权威数据源需核对发布版本、环境、作用范围和服务的读取方式。

| 业务路径 | formKey | 本轮证据 | 关联场景 |
|---|---|---|---|
| /体育直播/直播间消息 | `sport_live_msg_conf` | 历史目录 | `CT-CHAT-RECALL` · `CT-ROOM-MESSAGE` · `CT-PUSH` · `CT-ROOM-NOTICE` |
| /体育直播/客服地址 | `sport_live_cs_url` | 历史目录 | `CT-FAQ` |
| /体育直播/历史联赛(仅查看) | `sports_live_competition` | 历史目录 | `CT-LEAGUE` · `CT-STANDINGS` |
| /体育直播/热门联赛 | `sports_live_hot_competition` | 历史目录 | `CT-LIVE-GROUP` · `CT-HOT-SORT` · `CT-SEARCH-HOT` · `CT-SPORT-PUBLISH` |
| /体育直播/资讯 | `sport_live_news` | 历史目录 | `CT-NEWS` · `CT-NEWS-RELATED` · `CT-NEWS-ENGAGE` · `CT-SPORT-PUBLISH` |
| /体育直播/球队列表(仅查看) | `sports_live_team` | 历史目录 | `CT-TEAM` |
| /体育直播/ins中转页面 | `sport_live_ins` | 历史目录 | `CT-SHARE` |
| /体育直播/推赛事流用户 | `sports_live_fbstream_user` | 历史目录 | `CT-STREAM` · `CT-BROADCAST` · `CT-ANCHOR-SWITCH` |
| /体育直播/联赛简介 | `sports_live_competition_info` | 历史目录 | `CT-LEAGUE` |
| /体育直播/赛事分类 | `sports_live_competition_type` | 历史目录 | `CT-CALENDAR` · `CT-DATA-NAV` · `CT-MATCH-FILTER` |
| /体育直播/联赛聚合页 | `sports_live_competition_agg_page` | 历史目录 | `CT-LEAGUE` · `CT-DATA-NAV` |
| /体育直播/热门球队 | `sports_live_hot_team` | 历史目录 | `CT-LIVE-GROUP` · `CT-HOT-SORT` · `CT-TEAM` · `CT-SEARCH-HOT` · `CT-SPORT-PUBLISH` |
| /体育直播/屏蔽联赛配置 | `sports_live_block_competition_match` | 历史目录 | `CT-BLOCK-VIDEO` |
| /体育直播/友情链接 | `sports_live_friends_link` | 历史目录 | `CT-SHARE` · `CT-KONFI` |
| /体育直播/球队简介 | `sports_live_team_info` | 历史目录 | `CT-TEAM` |
| /体育直播/球队多语言配置 | `sports_live_team_multi_lang` | 历史目录 | `CT-TEAM` · `CT-MIRROR` |
| /体育直播/联赛多语言配置 | `sports_live_competition_multi_lang` | 历史目录 | `CT-LEAGUE` · `CT-MIRROR` |
| /体育直播/球员资料描述 | `sports_live_player_describe` | 历史目录 | `CT-PLAYER` · `CT-TRANSFER` |
| /体育直播/热门球员 | `sports_live_hot_player` | 历史目录 | `CT-PLAYER` · `CT-SEARCH-HOT` · `CT-SEASON-STATS` |
| /体育直播/直播间关注配置 | `sport_live_follow_conf` | 历史目录 | `CT-ROOM-MESSAGE` · `CT-LIVE-PROMPT` |
| /体育直播/ugc白名单 | `ugc_white` | 历史目录 | `CT-AUTHOR` |
| /体育直播/世界杯telegram配置 | `sport_live_worldcup_telegram` | 公开下发已核键名 | `CT-KONFI` · `CT-WORLD-CUP` |
| /体育直播/配置参数 | `sport_live_setting` | 历史目录 | `CT-BANNER` · `CT-KONFI` · `CT-LOGIN` · `CT-HOME-NAV` |
| /体育直播/Script脚本 | `sport_live_ad_scripts` | 历史目录 | `CT-ADS-POP` |
| /体育直播/广告-Popunder地区次数配置 | `ads_popunder_region_count_config` | 历史目录 | `CT-ADS-POP` |
| /体育直播/全局点击 Script Ad | `global_click_script_ad` | 历史目录 | `CT-ADS-POP` |
| /赛事管理/赛事回放管理 | `sports_match_replay` | 历史目录 | `CT-REPLAY` · `CT-REPLAY-ENTRY` |

## Test5 抽查页的字段如何串起来

以下字段名来自 12 月 14 日 [Test5 脱敏快照](evidence/test5-20261214.json) 的 `admin.form_names`。它们是当时网页表单中的控件，可能包含编辑项。不能据此拼装后台请求或推断必填项。接口返回结构以同一文件的 `queries` 和 `controls` 为准。访问其他角色、站点或版本要重新核对。

### 资讯列表与英文置顶

`news_id` 是公开链接和已实测表单查询的关联值。结合 `nodes`、`language`、`kindId`、`sportType` 检查范围，再核 `audit_status`、`top`、`sport_live_news_show` 与 `sport_live_news_title`。公开列表样本有 `id`、`groupId` 和 `publishTime`。同组其他语言、后台主键和前台链接不能相互替代。先校验请求未落到默认页，再比发布时刻和两端缓存。

### UGC 文章列表、审核状态与付费权益

`authorId`、`matchId`、`id` 和 `kindId` 区分作者、比赛、文章、分类。先核 `auditStatus`、`show`、`top`，再对照 `unlockWay`、购买与订阅两类记录。该页拼写为 `auditStatus`，资讯页为 `audit_status`。当次 `T:article/home` 与 `T:article/match` 均为空，`T:article/refund_activity_state` 只看到 `state`。不能据此证明正文可读、订单符合活动或款项已退。

### 热门联赛、分组和视频屏蔽

热门联赛先核 `sportType`、`competitionId` 和 `weight`，单独保留表单 `id`。公开足球分组按子项 `competitions[].id` 关联，篮球按 `hotRecords[].id`。同名联赛与权重相同都不足以证明是同一对象。屏蔽赛事视频页抽查只见 `id`、`nodes`。核对 `sports_live_block_competition_match` 时要分开判断比赛是否可见、是否有流、该节点能否播放。缺其中一项时保留缺口。

### 广告活动管理、地区频次和设备

`adMaterialId`、`adPositionId`、`advertiserId` 和活动 `id` 各自保留。核 `status`、`displayPage`、`displayPlatform` 与 `rSubType`。Test5 带测试设备上下文后观察到 `adPagePositionData`、`region`、`language`、`popUnderDisplayCount`、`popUnderCoolDownMinDuration`、`popUnderCoolDownMaxDuration`。和 `ads_popunder_region_count_config` 按生效地区及时间窗比对。下发次数与页面实际弹出次数各自采证，缺素材、设备或当前配置时不要推断频控正确。

### Banner 展位管理、热门搜索与跳转

Banner 按 `nodes`、`channels`、`displayType`、`orderNum` 核曝光，分开看 `jumpContent`、`jumpMbContent` 与 `jumpType`。热门搜索按 `sportType`、`weight`、`jumpType`、`url` 与各语言名称核对公开 `T:search/hot`。同一个入口在不同端可能有不同落地页。仅在允许的测试域验证页面身份，不访问未经确认的外链。

### 赛事回放管理与语言变体

`enabled`、`matchType`、`weight`、`seasonStartTime`、`seasonEndTime` 用来核对候选的范围和排序。`ptBrTitle` 与 `ptPtTitle` 对应不同葡语变体，`idTitle` 是语言标题字段。按赛季、赛事、主客队和稳定对象键区分同名回放，再核 `sports_match_replay`、公开列表与端上播放。`playUrl` 控件存在不能证明资源可播放。`T:replay/list` 采到 3 条列表记录，未据此判定续播通过。

### FAQ 管理与意见反馈

FAQ 页本次未采到具名控件，公开 `T:faq/list` 有 3 条。这不足以证明任何角色可以编辑，或 `sport_live_cs_url` 是当前实际客服入口。意见反馈页仅见 `createTime1`、`createTime2`、`type`，先核时区与筛选边界。按反馈单引用和当事人别名查处理状态，不保留反馈正文或联系方式。

### Konfi 世界杯专题的定点检查

`T:konfi-topic` 返回一项，含 `formKey`、`id`、`key`、`icon`、`url` 和 `text_ar`、`text_bn`、`text_en`、`text_hi`、`text_id`。只确认 `sport_live_worldcup_telegram` 的公开样本。要验证某语种上线，先核对应站点和活动是否在目标范围，再对照已发布的版本、目标文案与端上展示。缺字段时先查回退约定，不把未采样语种判为失败。公开结果没有证明后台草稿、生效版本或全量缓存都相同。

## 找不到来源时的判定

- 菜单看不见时先记角色和配置版本，再核功能是否已迁移。页面跳到登录页时停止业务判定。
- 下发有记录而页面没有时依次对齐站点、灰度范围、语言、球种、时间窗和缓存版本。未登录 Konfi 不能判定后台当前值。
- 同一对象有多处配置时，核对读服务和发布事件。若来源优先级没有依据，保留两份对照并提出待确认事项。
