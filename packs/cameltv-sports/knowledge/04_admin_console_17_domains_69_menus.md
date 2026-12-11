# CamelTv 运营后台（v8.2.0）17 业务域 × 69 菜单全景树与安全纪律

> 实网采集自 `https://camel-admintest5.elelive.cn/nav`（2026-12-10，69/69 菜单 HTTP 200 PASS，`finally` 登出校验通过）。

## 1. 会话认证与互斥账号纪律
- **登录接口**：`GET /login` → `POST /login`（Form：`userCode` + `smsCode`，测试环境验证码不校验；账号为两位小写字母如 `qa`/`zz`）。
- **必须请求头**：所有后台菜单与接口请求必须携带 `Referer: https://camel-admintest5.elelive.cn/main`。
- **互斥与强制登出**：运营后台账号存在会话互斥，每次自动化巡检必须通过账号池（`admin_test`）独占租约，并在 `finally` 执行 `GET /logout` 强制登出校验；若登出失败，账号池自动将该槽位标记 `QUARANTINED` 隔离。

## 2. 17 个业务域 × 69 个菜单完整清单
1. **UGC管理（7）**：订阅记录(`/ee/ugc_management/SubAuthorRecord/index`)、文章购买记录(`BuyArticleRecord`)、文章统计(`ArticleStats`)、创作者统计(`AuthorStats`)、文章列表(`Article`)、文章分类(`ArticleKind`)、创作者列表(`Author`)
2. **活动管理（1）**：充值赠币活动(`ee/activity/RechargeActivity/index`)
3. **消息管理（1）**：推送消息(`/ee/msg_management/PushMsg/index`)
4. **联赛及球队管理（2）**：热门联赛(`ee/sports_live/HotCompetitionGroup/index`)、屏蔽赛事视频(`ee/sports_live/BlockCompetition/index`)
5. **商城（2）**：购买记录(`ee/sports_live/GoodsBuyRecord/index`)、商品管理(`ee/sports_live/Goods/index`)
6. **装扮管理（2）**：勋章(`ee/sports_live/DressUp/medal`)、头像框(`ee/sports_live/DressUp/avatar_frame`)
7. **内容管理（4）**：客服地址管理(`/admin/CsAddress/index`)、FAQ管理(`/ee/sports_live/faq/index`)、资讯分类(`ee/sports_live/NewsKind/index`)、资讯列表(`ee/sports_live/News/index`)
8. **直播管理（8）**：在播管理(`/router/livevideo/playing`)、直播间封面审核(`cover`)、OBS断流白名单(`/router/obs/whitelist`)、录制配置(`recordConfig`)、主播公告管理(`ee/account/AnchorNotice/index`)、LIVE房直播记录(`record`)、赛程白名单(`ee/sports_live/MatchWhitelist/index`)、开播记录(`ee/studio/OpenShowRecord/index`)
9. **体育直播（9）**：弹幕白名单(`ChatWhiteUsers`)、热门搜索(`/ee/sports_live/HotSearch/index`)、自动封禁敏感词(`ForbidSensitiveWords`)、敏感词管理(`SensitiveWords`)、禁言管理(`ForbiddenUsers`)、运营用户配置(`CamelAdmin`)、Banner展位管理(`ee/index/WebBanner/index`)、赛事推流记录(`MatchStreamingRecord`)、昵称敏感词(`NameSensitiveWords`)
10. **赛事预测（6）**：赛事预测列表(`/admin/MatchForecastList/index`)、用户参与记录(`MatchForecastUserList`)、奖励发放记录(`MatchForecastRewardList`)、风控设置(`MatchForecastList/config`)、用户统计(`MatchForecastUserStat`)、每日统计(`MatchForecastDailyStat`)
11. **广告管理（5）**：广告商管理(`/admin/AdAdvertiser/index`)、广告白名单(`AdWhiteUser`)、广告位管理(`AdPosition`)、广告素材管理(`AdMaterial`)、广告活动管理(`AdActivity`)
12. **赛事管理（1）**：赛事回放管理(`ee/sports_live/MatchReplay/index`)
13. **银钻任务（3）**：任务内容(`ee/task/TaskContent/index`)、邀请好友记录(`InviteRecord`)、任务完成记录(`TaskRecord`)
14. **财务管理（7）**：充值订单管理(`/finance/order/index`)、充值渠道管理(`/ee/payment/PaymentContent/index`)、绿钻流水(`RedDiamondLog`)、提现管理(`WithdrawOrder`)、骆驼币流水(`GoldDiamondLog`)、银钻流水(`SilverDiamondLog`)、用户账户(`SilverDiamondAccount`)
15. **用户管理（4）**：举报记录(`/ee/account/ReportUsers/index`)、屏蔽记录(`BlockSpeakRecord`)、意见反馈(`Feedback`)、用户列表(`/router/user/list`)
16. **风控管理（1）**：聊天文案百名单(`ee/account/ChatWhiteText/index`) — **[P3 已记录文案错别字：`百名单` 应为 `白名单`]**
17. **系统管理（6）**：token管理(`ee/token/index`)、日志管理(`/router/system/log`)、账号管理(`account`)、角色管理(`role`)、菜单管理(`menu`)、版本更新(`version`)
