# CamelTv 业务术语词典与自然语言测试核心链路

> 用途：供自然语言测试规划器（NL Planner）与 ReAct Agent 在收到用户一句话需求时，快速将业务口语精确映射为 API、页面路由、测试步骤与断言 Oracle。

## 1. 业务术语与口径映射（Domain Glossary）

| 用户自然语言说法 | 精确业务含义 | 对应接口 / 页面 / 判定标准 |
|---|---|---|
| **热门赛事 / 热门联赛 / 热门球队** | 首页 `home_match` 中标记为热门或属于五大联赛/NBA 等头部赛事的比赛 | 接口 `/camel-service/ee/sports_live/home_match`（足球）、`/basketball-service/ee/sports_live/home_match`（篮球） |
| **进行中比赛 / 滚球 / 直播中** | 当前处于开赛中状态的比赛（含中场休息阶段） | 比赛详情状态字段 + 首屏直播标签，需按实时拉取结果核对，严禁写死固定比赛 ID |
| **镜像站 / 多站多语** | 9 个共用后端但通过 `node` 与默认语种区分的前端站点（如 `camel1.tv`、`camelscore.live`、`bball.is` 等） | 逐站校验默认语种跳转、HTTP 状态（排除 308 空 Location 死循环与 307 错跳 404）、RTL `dir="rtl"` |
| **银钻 / 金钻 / 体育银钻系统** | 体育平台内二级虚拟货币体系（任务、预测、礼物、签到等消耗/获取） | `account-service` 银钻/金钻查询接口；**支付/充值/提现属于 L2 红线严禁自动写入** |
| **比赛预测 / 专家方案 / Tips** | 赛前胜平负、大小球、让球等预测内容与命中率统计 | 页面 `/tips`、`camel-service` `article` / `prediction` 系列接口 |
| **语音房 / 直播间 / 主播间** | 体育主播音视频开播与多人连麦语音房，含弹幕、送礼、房管禁言/撤回 | `studio-service` 直播间与语音房接口；注意 **Web 弹幕与原生 App 弹幕体系隔离**（ADR-0033） |
| **广告合规 / 防遮挡 / 中场广告** | 页面广告位资源可达性、无恶意弹窗域、不遮挡关键交互按钮、中场广告停用后播放器恢复 | `ads-compliance` / `halftime-ad-recovery` 套件与 `no_element_occlusion` / `no_popup_domains` 断言 |

## 2. 高频自然语言测试链路（User Journeys）

### Journey A：移动端首页 + 球类切换 + 资讯核验（Android Chrome / iPhone Safari）
1. 在目标真机（`android_real_chrome` 或 `ios_real_safari`）打开 Test5 首页 `/`。
2. 验收：HTTP 200、无水平溢出（`horizontal_overflow=false`）、无 `console_errors`、无 `4xx/5xx` 失败请求、无 `undefined` iframe、无占位文案 `this is title`。
3. 切换至篮球页 `/basketball` 与资讯页 `/q/news`，确认内容与球类一致、点击交互可正常跳转并返回。

### Journey B：赛事直播与详情链路核验
1. 调用公开只读接口获取当前真实进行中/即将开赛的足球或篮球 `match_id`。
2. 核对详情接口（比分、球队、状态、直播线路/主播信息）与前端页面展示一致性。
3. 若涉及中场广告或房管撤回等受控写场景，按 L1 模板审批 + 强制回滚（teardown）+ 回读验证执行。

### Journey C：赛事预测与搜索主链路核验
1. 访问 `/tips` 与搜索入口，输入真实球队/球员关键词验证搜索结果非空且与 API 返回一致。
2. 校验预测卡片展示完整（球队名、开赛时间无 `NaN`/错位、无越界弹窗）。

### Journey D：多镜像站与阿语 RTL 兼容性巡检
1. 覆盖 Test5 多站点矩阵（`g2/g3/g4/g5/to/g6/bball1/score_id/camel_is`）。
2. 重点检查阿语 `/ar` 的 `<html dir="rtl">` 与移动端视口排版。
