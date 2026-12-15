# Camel Live 站点、渠道与服务

## 先确定在测的哪一个站点

[线上公开首页](https://www.camel1.tv/) 对应体育站点。自然语言里只说“骆驼首页”时，测试设计默认以 Test5 G3 为样本，执行前确认目标环境。线上和 Test5 的栏目、赛事分布、语言、广告及开关可能不同。线上观察只用于识别公开入口。

站点、请求头 `node`、页面语言、地区、终端、版本和业务日期共同决定结果。相同后端服务不保证页面相同，同一 `node` 也可能对应不同域。保存原始路径、最终路径、响应跳转、HTML 语言、渲染后的方向与用户选择。清空缓存与复用会话是两种不同测试前提。

## 九个测试站点

下表的渠道、生产站与语言取自历史配置。最后一列是 2026-12-14 根路径首个响应，不跟随重定向。完整地址以项目包环境配置为准。语言列描述默认路由预期，不能直接拿根路径的 HTML 属性判定语言功能失败。

| Test5 主机前缀 | 渠道 | 线上站点 | 历史语言 | 根路径样本 |
|---|---|---|---|---|
| camelive-g2-test5 | camel1_g2 | www.camelscore.live | id | 200，en |
| camelive-g3-test5 | camel | www.camel1.tv | en | 200，en |
| camelive-g4-test5 | camel2 | www.camel2.live | id | 200，en |
| camel-g5-test5 | camel1_g5 | www.goals365.live | id | 200，en |
| camel-to-test5 | camel3 | www.camel1.to | en | 200，en |
| camel-g6-test5 | camel_g6 | www.camellofutbol.com | es | 307 到 /es |
| camel-bball-test5 | bball1 | www.bball.is | en | 200，en |
| scoreid-test5 | camel1_id | www.camelscore.id | id | 200，id |
| camel-is-test5 | camel | www.camellive.is | en | 200，en |

## 显式语言路径巡检

2026-12-14 14:41（北京时间）对 [声明的 29 个组合](../suites/multi-site-i18n.yaml) 逐项读取，使用站点各自的 `node`、请求语言和独立会话。25 个组合在三跳内返回 200 且 HTML 语言一致，阿语样本带 RTL。其余 4 个与本地历史 14 轮巡检的异常组合一致。完整记录见 [H:locale-matrix](evidence/test5-20261214.json) 的 `controls.locale_matrix`。

| 站点 | 语言路径 | 本次响应 | 复核重点 |
|---|---|---|---|
| G6 | /en | 307 → /es/en → 404 | 默认西语前缀与显式英文是否应叠加 |
| BBall | /es | 404 | 对照站点实际支持语种及入口配置 |
| ScoreID | /en | 404 | 区分英文未启用与路由缺失 |
| ScoreID | /id | 308，Location 为空或缺失 | 单跳就无法收敛。根路径为 200，不能替代 /id |

重复出现不能证明是哪一层的故障。先按发布范围确认站点语言，再对照前端路由、网关重写和配置下发。保留未达预期项，不能用统一跳转成功或缺省语言代替。此巡检仅校验静态 HTML，布局、缓存、文本语言与用户切换后的持久性需浏览器另测。资讯分类存在十组语言字段，分别涵盖 en、ar、hi、bn、id、es、pt-BR、pt-PT、tr、ru。字段存在不代表该站已启用该语言。

## 服务与接口目录

`api_catalog.json` 共 901 个方法与路径条目。`readonly_hint` 只用于发现。查到接口不授予执行权限，尤其要核实历史 GET 中的动作端点。按当前环境的契约、请求样本、授权与执行策略核验。

| 服务 | 条目 | 主要业务 |
|---|---:|---|
| studio-service | 416 | 房间、切片、主播、直播封禁、录制 |
| camel-service | 197 | 足球、资料库、资讯、UGC、预测、搜索、回放、FAQ |
| account-service | 162 | 身份、资料、账户、装扮、任务、广告、风控 |
| live-platform | 45 | 线路、流调度、客户端配置、区域与画质 |
| camel-mimo | 34 | 消息、聊天室和会话 |
| payment-service | 26 | 仅观察已有订单与渠道证据，禁止发起支付 |
| api-gateway-service | 17 | 网关路由与健康信息 |
| basketball-service | 3 | 篮球首页、联赛和热门球队 |
| konfi-service | 1 | 公开专题下发，未包含受保护的配置后台 |

目录与实际部署可能不同。见 [Test5 抽样与接口差异](05_evidence_and_contracts.md) 和 [跨端取证](07_cross_device_playbook.md)。
