# CamelTv 移动端 H5（Android Chrome / iPhone Safari）页面规范与交互验收基线

> 适用客户端：`android_real_chrome`（本地 Android 真机 Chrome）、`ios_real_safari`（本地 iPhone 真机 Safari）
> 对齐规范：ADR-0033（手机浏览器属于 Web 体系，与原生 App 账号/弹幕体系隔离）

## 1. 移动端核心页面路由与首屏布局规范

| 页面模块 | 路由示例 | 关键展示内容 | 移动端必检交互与布局项 |
|---|---|---|---|
| **足球首页** | `/` 或 `/en`、`/ar`、`/id`、`/es` | 顶部导航、球类 Tab（足球/篮球）、进行中/未开赛/已完场赛事列表、右侧或底部热门资讯与广告位 | `viewport_width <= 430` 无水平溢出（`scrollWidth <= innerWidth + 2`）；`meta[name=viewport]` 含 `viewport-fit=cover`；底部浮层/广告不遮挡主导航与赛事卡片 |
| **篮球频道** | `/basketball` | 篮球赛事列表（`/basketball-service/ee/sports_live/home_match`）、篮球资讯 | 切换足球/篮球 Tab 后，列表与资讯均应按球类隔离，严禁篮球页混入足球稿件或反之 |
| **比赛详情 & 直播间** | `/match/{matchId}` 或直播间路由 | 比分牌、实时状态/计时、直播播放器、阵容/技术统计/聊球 Tab | 真机 Chrome/Safari 播放器区域无黑屏报错或 `iframe src="https://undefined/..."`；Tab 切换流畅、聊球输入框不被底部键盘或悬浮广告遮挡 |
| **赛事预测 / Tips** | `/tips` 或预测页 | 赛事预测列表、胜平负/盘口预测卡片、免费/付费解锁入口 | 公开只读状态下列表正常渲染；严禁触发支付/充值写操作 |
| **新闻资讯列表 & 详情** | `/q/news`、`/news/{id}` | 按站点（`node`）与语种过滤的资讯卡片、封面图、标题与正文 | 严禁出现 `this is title` 占位文案；图片无大面积 404 破图；点击卡片可正常进入正文并返回 |
| **搜索页** | `/search` | 热门搜索词、搜索输入框、球队/球员/赛事/资讯分组结果 | 真机输入关键词并回车后正确返回结果，无 Console TypeError 或 5xx 接口报错 |

## 2. Android Chrome vs iPhone Safari 重点兼容性风险点

1. **Safari 专属兼容性**：
   - `100vh` 在 iOS Safari 地址栏折叠/展开时易导致底部按钮被裁切，应使用 `dvh` / `svh` 与 `env(safe-area-inset-bottom)`。
   - iOS Safari 视频自动播放必须带 `muted` + `playsinline`（`webkit-playsinline`），否则无法行内播放。
   - iOS Safari 日期解析不支持 `YYYY-MM-DD HH:mm:ss`（需 `YYYY/MM/DD` 或 ISO 8601），否则界面出现 `NaN` 开赛时间。
2. **Android Chrome 专属兼容性**：
   - 高 DPR（如 OPPO Find X3 `dpr=3`, `360x716` 视口）下横向滑动列表（联赛筛选条、球类 Tab）不应导致整个 `documentElement.scrollWidth` 溢出。
   - 广告位与弹窗（popunder）不得劫持页面跳转至非白名单域名，不得遮挡核心点击区。
3. **多语言 RTL（阿拉伯语 `/ar`）**：
   - `<html dir="rtl">` 必须正确生效，左右边距、返回箭头与比分牌方向不得错位或文字重叠。
