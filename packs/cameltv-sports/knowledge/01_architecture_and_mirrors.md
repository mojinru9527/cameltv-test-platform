# CamelTv 整体架构、微服务接口版图与 9 镜像站多语言矩阵

> 实网采集基线：2026-12-10（Test5 `camelive-g3-test5.elelive.cn` + `camel-api-gateway05.svc.elelive.cn` + `camel-admintest5.elelive.cn`）。

## 1. 产品形态与多端架构
- **1 套后端 + 多镜像前端站点**：所有活跃镜像域名共用一套后端网关与微服务集群，通过请求头 `node`（如 `camel`、`camel1_g2`、`camel2`、`bball1`、`camel1_g6` 等）与 `Device: WEB` 区分站点投放与配置。
- **核心版本基线**：用户端 14.1.0 / 运营后台 8.2.0。
- **测试环境访问**：内网直连 Test5（`*.elelive.cn`），业务 MySQL `testdata5.elelive.cn:13356`、Redis `testdata5.elelive.cn:12252`。

## 2. 微服务与 900+ 接口能力版图（`api_catalog.json`）
已从 Test5 OpenAPI 契约与实网 XHR 抓包编译共 **900 个接口**（其中只读查询 **578** 个，写/动作 **322** 个）：

| 微服务 | 接口数 | 核心职责与高频标签 |
|---|---:|---|
| `studio-service` | 416 | 直播间、音视频切片(`video-clip`)、官方频道(`official-channel`)、语音房、主播开播记录、房管封禁、热度配置 |
| `camel-service` | 197 | 足球核心赛事(`sports-live` 89)、UGC 文章(`article` 30)、搜索(13)、赛事预测(12)、球员(10)、资讯(10)、回放(5)、FAQ(5) |
| `account-service` | 162 | C 端登录/资料(`ee-client` 34)、银钻/金钻账户(26)、装扮与商品(12)、关注关系(6)、广告位(5)、意见反馈、风控敏感词 |
| `live-platform` | 45 | 直播流调度(13)、APP 配置(6)、H265/画质/线路优先级与区域偏好 |
| `camel-mimo` | 34 | 社区房间与聊天消息(`room` / `message-s-2-s` / `session`) |
| `payment-service` | 26 | 支付渠道与充值订单（**严格禁写红线，仅只读契约观察**） |
| `api-gateway-service` | 17 | 网关路由与版本健康检查 |
| `basketball-service` | 3+ | **独立篮球业务微服务**（实网抓包新发现）：`/basketball-service/ee/sports_live/home_match` 等，返回结构与足球 `home_match` 完全同构 |

## 3. 9 个活跃镜像站 × 多语言矩阵（2026-12-09 校准）
| # | `node` 标识 | 测试站 (`test5`) | 对应生产站 | 默认语种 | 实网已知问题 |
|---|---|---|---|---|---|
| 1 | `camel1_g2` | `https://camelive-g2-test5.elelive.cn/` | `www.camelscore.live` | `/id` | 正常 |
| 2 | `camel` | `https://camelive-g3-test5.elelive.cn/` | `www.camel1.tv` | `/en` | 首页新闻占位文案 `this is title`、标签截断 |
| 3 | `camel2` | `https://camelive-g4-test5.elelive.cn/` | `www.camel2.live` | `/id` | 正常 |
| 4 | `camel1_g5` | `https://camel-g5-test5.elelive.cn/` | `www.goals365.live` | `/id` | 正常 |
| 5 | `camel3` | `https://camel-to-test5.elelive.cn/` | `www.camel1.to` | `/en` | 正常 |
| 6 | `camel1_g6` | `https://camel-g6-test5.elelive.cn/` | `www.camellofutbol.com` | `/es` | Test5 资讯入口为 `/es/lofubol/news`，2026-12-15 核对页面请求头 |
| 7 | `bball1` | `https://camel-bball-test5.elelive.cn/` | `www.bball.is` | `/en` | `/es` 路径返回 404 |
| 8 | `camel1_id` | `https://scoreid-test5.elelive.cn/` | `www.camelscore.id` | `/id` | **[P1 真缺陷]** 返回 HTTP 308 且 `Location` 为空导致死循环 |
| 9 | `camel` | `https://camel-is-test5.elelive.cn/` | `www.camellive.is` | `/en` | 正常 |

- **多语种支持**：`en` / `ar`（RTL 从右向左排版）/ `hi` / `bn` / `id` / `es` / `pt-BR` / `pt-PT` / `tr` / `ru`（由 `news_kind/list` 实测确认含 10 套语种名称字段）。
