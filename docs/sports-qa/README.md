# 体育测试 Agent 运行手册

本分支：`feature/sports-qa-agent`。独立工作树：`F:/CamelTv/worktrees/codex-sports-qa-agent`。
前端端口 5367，后端端口 8367，数据库 `data/platform-sports-qa-agent.db`。

这是体育专项只读首用版：套件导入→人工审批→异步派发→API/Web/Admin真实执行→证据校验→一致性比较→报告/缺陷候选。其他项目默认禁用；不改原版本任务运行行为。体育真实环境尚需完成账号、页面与15条业务用例适配，不能将受控演示称为产品验收。

## 1. 一条命令验证完整本地执行链

在本工作树根目录运行：

```powershell
pwsh scripts/qa/start-sports-agent.ps1 -Mode demo -ProjectId 1 -Python F:/CamelTv/.venv312/Scripts/python.exe
```

demo 使用临时 SQLite、仅监听 127.0.0.1 的 HTTP 服务及真实 Chromium。它执行一个接口、一个用户端页面、一个需要独立 Cookie 的后台页面，经真实认领/上传/上报 API 回写结果；校验一致性，再故意篡改一份证据，验证报告由 PASS 变为 BLOCKED。没有访问体育生产系统，没有复用个人账号。项目 ID 1 仅是临时数据库中的夹具，不是指定线上项目。

输出在本工作树 `artifacts/sports-qa/`：`controlled-demo-report.json`、`controlled-demo-tampered.json`、截图及脱敏 Trace。该目录不作为产品通过的证明。演示依赖开发环境 pytest、httpx、Playwright 与 Chromium；缺浏览器时明确失败，先按锁文件安装依赖及 `python -m playwright install chromium`。

## 2. 接入真实体育测试项目

本机已依据 `F:/CamelTv/doc` 准备了一套独立实例：入口 `http://127.0.0.1:5367/sports-qa?versionTaskId=1`，本地登录账号与随机密码保存在被Git忽略的 `artifacts/sports-qa/local-runtime.private.json`。仅用于该独立SQLite，项目ID 1不是线上体育项目ID。首批7项Test5套件已建为Draft，未代替用户批准。

维护独立实例：`pwsh scripts/qa/start-sports-local.ps1 -Action status|stop|start`。首次或重建本地实例可运行 `python scripts/qa/bootstrap-sports-local.py`，该脚本校验工作树分支及端口，只配置本工作树数据库、测试目标和Draft，不批准Workflow。它使用已有私有后台storage_state文件，不保存生产账号，也不调用共享平台数据库。

本机Test5 DNS当前解析到内部测试地址192.168.50.170。已在此独立项目的三域名/HTTPS/GET-HEAD策略上加入单地址例外；重建时使用 `python scripts/qa/bootstrap-sports-local.py --test-cidr 192.168.50.170/32`。默认不允许私网地址，脚本仅接受显式单地址例外，不能用整个内网网段。换机器时重新核对DNS与测试网络，不能照搬例外。

文档中的Test5运营后台测试登录方式已实测可用；Konfi密码只指向WSL/环境变量，未在文档正文中找到，未尝试默认密码。Swagger网关根路径当前返回的是网关管理规格，不能作为体育业务契约导入；实际用户端网络观察确认业务API为 `https://camel-test5.elelive.cn`。赛事日期使用YYYYMMDD。

首批7项检查限定为配置/赛事只读API、首页静态模块和已登录后台导航。完整15条业务基线、数据记录一致性和交互流程仍需继续适配，不将首页可见替代数据链路成功。

Web首批只检查静态/SSR模块。只读策略会阻止匿名登录和广告请求等POST，这批检查不覆盖这些交互。完整测试与复测记录见 `work-logs/sports-qa-qa.md`，交付边界见 `work-logs/sports-qa-leader.md`。

1. 在本分支 `.env` 设置 `SPORTS_QA_PROJECT_IDS=<体育项目ID>`，默认空值。不要填未来娃屿的项目ID。
2. 使用独立数据库执行 `python -m alembic upgrade head`，启动 `uvicorn app.main:app --host 127.0.0.1 --port 8367`。前端使用 Node >=22.22，`npm ci` 后 `npm run dev -- --host 127.0.0.1`；`.env.local` 已绑定5367/8367。
3. 在平台里创建/确认体育测试 Environment、导入体育 API 契约。`GET /api/v1/sports-qa/contracts` 返回本项目真实导入端点，不读取平台自身 OpenAPI 计数。
4. 管理员通过既有 `POST /api/v1/aiqe/admin/target-policies` 配置该项目/测试环境允许的域名、端口和 GET/HEAD 方法。套件审批不能替代网络目标授权；任何生产 Environment 或与登记生产地址重合的目标被体育入口拒绝。不能自动给目标开白名单。
5. 按已有 AIQE 运维方式为 `sports-local` 登记能力清单：实际验证 `aiqe:http`、`aiqe:playwright` 与证据引用；启动 Runner 并维持能力心跳。只注册通用执行节点不等于完成能力预检，未就绪时 doctor 会列出原因。
6. 准备经过人工确认的体育套件，参照 `suite.example.json`。示例域名故意不可用，不是实际体育测试地址。每条用例要求 source_ref、机器断言与 oracle_ref，禁止只依赖 HTTP 200：仓库体育规格说明业务状态码也需要检查。
7. 登录后打开 `http://127.0.0.1:5367/sports-qa`；启用项目的版本任务详情也会显示“进入体育测试 Agent”。导入套件、核对完整审批范围、批准24小时，检查运行条件，再启动。

权限：`mission:list` 读取、`mission:execute` 导入/执行、`execution:manage` 审批；查看原始执行中心与证据文件还需 `menu:aiqe_runs`。审批记录绑定真实用户、冻结Hash和有效期，套件无更新接口，内容变更创建新套件重新审批。

套件的 `runner_node_id` 默认为 `sports-local`，与启动命令NodeId一致。任务只允许该项目的指定节点认领，其他通用节点和进程内消费者会跳过体育任务；预检检查该节点的项目归属、在线状态、能力和心跳。

## 3. 凭据与节点

控制平台JWT通过 `CAMELTV_JWT` 或交互密码登录；节点令牌通过 `CAMELTV_NODE_TOKEN`，不要把令牌放进命令行或报告。

API鉴权头可以写 `"Authorization": "${SECRET:SPORTS_API_AUTH}"`。令牌整体（包括需要的 Bearer 前缀）通过 Runner 的 `AIQE_SECRET_SPORTS_API_AUTH` 环境变量注入。

Web/Admin需要登录态时，套件只保存 `"sports_storage_state": "${SECRET:SPORTS_ADMIN_STATE}"`，对应 `AIQE_SECRET_SPORTS_ADMIN_STATE` 为 Playwright storage_state JSON 内容。每个页面节点创建独立浏览器Context，不共享用户端和管理员Cookie。拒绝直接传本地路径或明文会话文件内容。

当前复用的 AIQE 预检仍要求控制服务启动环境能解析引用的 Secret key。因此这些变量应通过本机受保护的运行环境分别注入 API 与 Runner 进程；不得写进受版本管理的 `.env.example`、套件、模型提示或日志。控制面中间数据只保留引用/脱敏值。后续可独立升级成纯 Runner 密钥可用性证明协议，不能把当前行为宣传成“控制面完全不接触 Secret”。

```powershell
# 在已注入本项目节点令牌的终端中启动，令牌不出现在参数里。
pwsh scripts/qa/start-sports-agent.ps1 -Mode worker -ProjectId <体育项目ID> -NodeId sports-local -Python <Python3.12路径>

# 在已注入平台JWT的另一个终端中运行。
pwsh scripts/qa/start-sports-agent.ps1 -Mode doctor -ProjectId <体育项目ID> -SuiteId <套件ID> -Python <Python3.12路径>
pwsh scripts/qa/start-sports-agent.ps1 -Mode run -ProjectId <体育项目ID> -SuiteId <套件ID> -Python <Python3.12路径>

# 已审批套件周期执行；每轮重新预检、检查授权，不自动续批。
pwsh scripts/qa/start-sports-agent.ps1 -Mode loop -ProjectId <体育项目ID> -SuiteId <套件ID> -MaxRuns 8 -IntervalSeconds 3600 -Python <Python3.12路径>
```

`--control-url`/`ControlBaseUrl` 是控制平台地址，与套件里的被测用户端/API/Admin地址不同。Python operator还支持 `--version-task-id`、可重用的 `--idempotency-key` 和 `watch`。同一幂等键换参数会拒绝，重复提交原参数复用既有Session。

退出码：0为确定性报告PASS；1为完成但不通过；2为配置/审批/接口错误；3为等待超时且已取消；130为用户停止等待。operator超时会取消运行，Ctrl+C停止等待后仍可从平台查看或取消。worker是单独进程，停止它不会批准或删除任务。

## 4. 结果与证据规则

执行COMPLETED不等于产品PASS。首轮结果保留；缺必需断言、证据、Hash不一致、实体身份不一致或未执行，不得PASS。API必需请求/响应证据，浏览器必需截图/Trace。报告按冻结用例清单作分母。

体育Runner的证据上传验证当前租约和fencing token；上报时重算bundle Hash、脱敏归档内容并写入AIQE证据表；报告重新读取文件校验Hash。脱敏后的Trace Hash与上传原始包Hash可以不同，两次Hash分别对应两个明确阶段。

跨端首版实现**只读采样一致性**：核对相同实体和字段。`sla_seconds` 在本版用于允许的观察时间差；超窗返回UNVERIFIABLE，不能据此推断后台写入后的真实同步耗时。写入事件锚点、SLA轮询、DELAYED与回滚属于下一阶段，尚未实现。

失败分类是可核查线索，证据不足允许Unknown。界面和报告中的缺陷草稿是候选，不会直接创建或关闭正式缺陷，也不会自动放行版本。

## 5. 已知范围与回滚

- 已实现：项目开关、目标契约读取、AI设计候选（只生成DRAFT）、受控套件、审批、持续授权有效期、异步执行、证据桥接、采样一致性、报告、CLI循环和取消。
- 未完成真实验收：体育15条基线、真实模型质量/变更召回率、长期稳定性、体育目标账号可用性。
- 尚未实现：写操作、账号池/业务数据恢复、配置变更台账、业务SLA轮询、原生Android/iOS、定位器修复发布与自动学习。这些不以本地demo替代。
- 原版本任务run/release默认逻辑保持原状。体育Session可关联版本任务，但当前结果在体育专项页复核，不自动改写既有版本放行结论。

停用方式：从 `SPORTS_QA_PROJECT_IDS` 移除体育项目ID并重启API，取消尚未完成Session，停止体育专用Runner；未来娃屿配置不动。新迁移只增两表，`alembic downgrade -1` 会删除体育套件和Session关联，因此先导出报告/备份；AIQE历史Run与证据表不删除。不要在其他分支的数据库上跑本分支迁移。
