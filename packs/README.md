# QA Agent Project Packs（声明式多项目配置包）

本目录将「项目特定业务配置与测试套件」与「平台通用 AI Agent 执行核心 (`app/qa_agent/`)」物理隔离。
**接入任何新项目都无需修改平台后端代码**，只需在 `packs/<project-slug>/` 新增一套 YAML 配置包（或在前端「项目配置包」页一键新建）。

## 目录结构规范

```text
packs/<project-slug>/
├── project.yaml          # 项目元信息、环境地址、域名安全白名单、禁写红线、L0/L1/L2 自治策略
├── auth.yaml             # 各端认证模板（仅写 ${SECRET:ENV_KEY} 凭据引用，严禁明文密码）
├── resolvers.yaml        # 可选：动态取数器（如按实时接口挑进行中赛事 ID）
├── sources.yaml          # Swagger/OpenAPI 源、蓝湖项目、业务规则 Oracle（注入给 AI Agent）
└── suites/*.yaml         # 声明式可执行套件（冒烟 / 后台全量巡检 / 多站多语 / 广告合规 / L1 回滚 / 跨端对账）
```

## 已内置配置包

| 配置包 | 说明 | 内置声明式套件 |
|---|---|---|
| `cameltv-sports` | CamelTv 体育平台（Test5 三端校准版） | **L0 只读（6 套）**：`smoke-core`（核心冒烟 + 实时动态选赛）、`sports-extended-27`（联赛/球队/球员/FAQ/热搜/关键词搜索/篮球/移动端）、`admin-66-menus`（`/nav` 动态发现 17 域 69 菜单巡检 + `finally` 强退出）、`multi-site-i18n`（9 镜像站 × 9 语种 RTL 与 `undefined` iframe 矩阵）、`ads-compliance`（广告素材 + 博彩弹窗 + UI 遮挡）、`cross-end-sync`（三端一致性对账）<br>**L1 受控写后回滚（3 套）**：`l1-favorites-cycle`（收藏→核对→取消回滚）、`l1-feedback-validation`（反馈边界校验→提交→归档清理）、`l1-admin-news-sync-rollback`（后台创建测试资讯→API 同步校验→`finally` 自动下架） |
| `futurewayu` | 未来娃屿 V4.0（多项目零代码复用示范） | `smoke-readonly`（C 端只读冒烟；已通过零代码全闭环端到端验证） |

## 5 步新项目零代码接入 SOP（1–2 天出真实价值）

1. **创建配置包**：在前端「项目配置包」新建 Pack 或新增 `packs/<slug>/project.yaml`，配置测试环境 URL、允许域名白名单与禁写红线。
2. **一键环境预检**：在「任务中心」点「一键环境预检」验证网络连通、密钥槽位注入状态、AI 模型与 Playwright 驱动。
3. **Slow-Track AI 自主探索**：在「任务中心」启动「AI 自主探索页面」，自动巡航新站点、抓 Console/HTTP 报错/坏图/异常 iframe，并在报告页**一键沉淀为永久回归 YAML 套件**。
4. **AI 变更编译 & 账号池 L1**：在「测试资产库 → AI 变更编译工坊」直接勾选项目已导入的 OpenAPI/需求/蓝湖任务编译可执行 YAML；如需测写操作，在「项目配置包 → 目标环境与账号池」登记密钥槽位引用（独占租约 + 单调 Fencing Token + 异常退出自动隔离）。
5. **挂入定时巡检与多模态诊断**：在「项目配置包 → 定时巡检」绑定 L0 套件定时自动巡检；失败自动触发 Gemini 多模态看图诊断、定位器自愈重跑验证与 L2 人工确认提 Bug 单。

## 风险分级自治（L0 / L1 / L2）

- **L0（测试环境只读）**：命中 `target_boundary.allowed_origins` 且未触碰 `denied_paths`，**免人工每次审批，自动放行执行**。
- **L1（测试环境受控写操作）**：必须声明 `teardown_steps` 回滚步骤；首次按模板确认一次即可长期复用，无需 24 小时重复重批。
- **L2（生产只读巡检 / 正式提 Bug 单 / 版本放行）**：必须人工显式确认；**任何生产写操作均硬禁止（`PROD_WRITE_FORBIDDEN`）**。

## Gemini 多模态模型接入说明

在前端 **「项目配置包 → AI 模型」** 中二选一配置：
1. **Google Gemini（原生多模态）**：选择 `Google Gemini（原生多模态）` 模板，填入 Google AI Studio API Key（支持直接发送失败页面 PNG 截图做视觉诊断）。
2. **本地 Gemini / OpenAI 兼容网关**：若本机运行了兼容 OpenAI `/v1/chat/completions` 的 Gemini 代理网关，选择 `本地 Gemini / OpenAI 兼容网关` 模板填入代理地址与模型名即可；也支持在后端 `.env` 设置 `GEMINI_API_KEY` 或 `QA_AGENT_GEMINI_BASE_URL` + `QA_AGENT_GEMINI_MODEL`。
