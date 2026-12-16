# 体育测试 Agent 运行手册

2026-12-16 [Test5 Web 真实验收](Test5-真实验收-20261216.md)覆盖两篇资讯与九站对照、发言前查禁言、聊天室撤回重进及单场中场广告主动关闭和停用。[多端业务核验](跨端业务核验.md)包含 Web 和原生 App 的独立接入要求，以及只读比赛详情与视频流检查方法。

2026-12-15 [Test5 真实验收记录](Test5-真实验收-20261215.md)包含按原稿 ID 复核球类和站点投放、Android 真机对照、同场聊天室重进、中场广告观察、专用账号回滚及未完成项。

2026-12-15 [多端业务核验](跨端业务核验.md)介绍任务中心的资讯、聊天和中场广告入口，以及 Test5 主站足球首屏混入篮球稿件的复核方法。

2026-12-06最新：[候选执行关联与结果追溯](候选执行关联与结果追溯说明.md)。已审核候选可逐项人工映射现有套件、绑定版本任务，独立套件批准后通过同一Session/Run链启动，报告显示首轮/最终结果及证据。126后端、29前端相关检查通过；受控实际API/Web/Admin3/3，证据篡改后候选为证据不足。本机实际入口已核对，旧报告未补挂；真实模型及Test5验收仍待配置/恢复，未增加业务覆盖或开启生产。

2026-12-06最新：[候选落库与内容审核](候选落库与内容审核说明.md)。已实现模型文字建议持久化、资料/建议指纹、版本任务关联、人工补预期/审核/拒绝、并发幂等与历史保留。100个不同后端相关测试、20个前端测试通过；真实页面和控制接口已验证模型不可用时不创建候选/套件/运行。体育本地项目尚未配置模型，真实生成待配置；T03完整编排、候选转执行资产、T05任务/运行关联及T08 A4仍待继续，业务覆盖数不变。

2026-12-06最新：[环境诊断与接口排查说明](环境诊断与接口排查说明.md)。新增手动诊断入口，显示目录HTTP/业务状态及网关路由；本机接口与页面真实联调显示三目录HTTP200/code404、2条文章路由、环境阻塞，不新增Session或审批。按用户选择暂停Test5恢复及新增3项实测；生产参考地址当前403。75个后端相关测试、23个前端测试通过，质量无新增；业务覆盖数不变，生产未启用。

2026-12-06下一批：[联赛球队球员页面说明](联赛球队球员页面执行说明.md)。B13—B15接口/当前可见入口交集选实体、同ID详情与实际页面身份检查已实现；16项新执行器+71项链路/回归通过，3项诊断重叠复核通过。当前Test5三个目录均HTTP200/code404、首页无实体链接，尚未真实验收；3项/组合30项草稿已导入。15局部片段实现、12历史真实通过，9父模板进行中/95未开始，104/254未完成，生产未启用。

2026-12-06正式复核：[B11/B12结果与证据](../../artifacts/sports-qa/20261206/navigation-v2-live/B11-B12正式复核报告.md)。用户批准修订2项后真实2/2通过，8份证据、18源码指纹已核对；篮球实际往返与共有模块、运营隐藏Prediction后的手机三入口/桌面检查均通过。旧两轮失败保留。12个局部片段具备真实通过记录，9父模板进行中/95未开始，104/254未完成；新版完整27项未批准或整套执行，生产未启用。

此前修订准备记录（正式结果见上）：[篮球与运营导航修订](篮球与运营导航修订说明.md)。已按用户确认修正篮球/game比赛路由并增加共有模块/错误球类检查；B12使用运营隐藏Prediction的新独立模式。旧两轮记录保留，真实基础切换诊断已完成往返，73项相关、18项资产及增强后12项重叠复核通过。修订2项638c6f41/80aa4a15和27项v2 a262bf18已导入待批准，未冒称新版正式实测通过。

2026-12-06：[27项真实测试与失败证据](../../artifacts/sports-qa/20261206/navigation-live/体育27项基线-真实测试与失败证据.md)。用户批准后两轮均25/27通过，476份证据已核对；B11篮球导航超时未解决，B12手机底部Prediction隐藏的预期待确认，桌面关键导航检查通过。Trace保留完整，未放宽预算。新增局部片段10项已具真实通过记录、2项未通过；9项父模板进行中、95项未开始，104/254未完成，生产未启用。

扩充批次：[赛季、阵容、统计及FAQ入口说明](赛季阵容统计与FAQ执行说明.md)。第六轮23/24通过、失败0、阻塞0、证据不足1。新增B05—B09第五轮已5/5真实通过，第六轮逐项结论见报告；加上先前4项，共9个局部片段已具Test5验证，5项父模板仍进行中，其余99模板未开始。 [查看六轮真实结果与证据](../../artifacts/sports-qa/20261205/context-baseline/体育24项扩充基线-真实测试报告.md)。生产定时未启用。

2026-12-05新增：[基线任务执行指南](基线任务执行指南.md)。104项新模板已整理为开发任务，后台展开共254个待完整验收检查点；原15项生成日常及7个模块套件。首批联赛/球队/球员/FAQ的4项只读API片段已由人批准并真实验证4/4，首轮问题及修正见[首批基线说明](首批公开只读基线.md)；完整模块与合并19项尚未验收，生产定时未启用。

本分支：`feature/sports-qa-agent`。独立工作树：`F:/CamelTv/worktrees/codex-sports-qa-agent`。
前端端口 5367，后端端口 8367，数据库 `data/platform-sports-qa-agent.db`。

这是体育专项只读首用版：套件导入→人工审批→异步派发→API/Web/Admin真实执行→证据校验→一致性比较→报告/缺陷候选。其他项目默认禁用；不改原版本任务运行行为。15条范围已冻结并真实执行一轮：8通过、1失败、6阻塞；其中5条仍是显式前置阻塞条目，不能将范围齐全称为全部可执行。

## 1. 一条命令验证完整本地执行链

在本工作树根目录运行：

```powershell
pwsh scripts/qa/start-sports-agent.ps1 -Mode demo -ProjectId 1 -Python F:/CamelTv/.venv312/Scripts/python.exe
```

demo 使用临时 SQLite、仅监听 127.0.0.1 的 HTTP 服务及真实 Chromium。它执行一个接口、一个用户端页面、一个需要独立 Cookie 的后台页面，经真实认领/上传/上报 API 回写结果；校验一致性，再故意篡改一份证据，验证报告由 PASS 变为 BLOCKED。没有访问体育生产系统，没有复用个人账号。项目 ID 1 仅是临时数据库中的夹具，不是指定线上项目。

输出在本工作树 `artifacts/sports-qa/`：`controlled-demo-report.json`、`controlled-demo-tampered.json`、截图及脱敏 Trace。该目录不作为产品通过的证明。演示依赖开发环境 pytest、httpx、Playwright 与 Chromium；缺浏览器时明确失败，先按锁文件安装依赖及 `python -m playwright install chromium`。

## 2. 接入真实体育测试项目

本机已依据 `F:/CamelTv/doc` 准备了一套独立实例：入口 `http://127.0.0.1:5367/sports-qa?versionTaskId=1`，本地登录账号与随机密码保存在被Git忽略的 `artifacts/sports-qa/local-runtime.private.json`。仅用于该独立SQLite，项目ID 1不是线上体育项目ID。首批7项及后续15项已按用户明确授权执行，原始记录保留；不自动续批。

维护独立实例：`pwsh scripts/qa/start-sports-local.ps1 -Action status|stop|start`。首次或重建本地实例可运行 `python scripts/qa/bootstrap-sports-local.py`，该脚本校验工作树分支及端口，只配置本工作树数据库、测试目标和Draft，不批准Workflow。它使用已有私有后台storage_state文件，不保存生产账号，也不调用共享平台数据库。

本机Test5 DNS当前解析到内部测试地址192.168.50.170。已在此独立项目的三域名/HTTPS/GET-HEAD策略上加入单地址例外；重建时使用 `python scripts/qa/bootstrap-sports-local.py --test-cidr 192.168.50.170/32`。默认不允许私网地址，脚本仅接受显式单地址例外，不能用整个内网网段。换机器时重新核对DNS与测试网络，不能照搬例外。

12月2日Test5后台会话可用，12月3日已失效；本轮按本机配置登录后受保护菜单校验仍未通过，后台项目保持阻塞。Konfi密码只指向WSL/环境变量，未在文档正文中找到，未尝试默认密码。Swagger网关根路径只返回管理规格；业务规格取自网关的 `/camel-service/v3/api-docs`，其SHA记录在fixtures中，未宣称已全部导入平台端点目录；实际用户端网络观察确认业务API为 `https://camel-test5.elelive.cn`。赛事日期使用YYYYMMDD。

原7项为历史冒烟。当前15项见 `suite.test5-15.json`；真实结果及阻塞范围见下方12月3日章节，不将首页可见替代数据链路成功。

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
- 未完成真实验收：15条中的6条阻塞项、真实模型质量/变更召回率、长期稳定性和体育目标账号可用性。
- 尚未实现：写操作、账号池/业务数据恢复、配置变更台账、业务SLA轮询、原生Android/iOS、定位器修复发布与自动学习。这些不以本地demo替代。
- 原版本任务run/release默认逻辑保持原状。体育Session可关联版本任务，但当前结果在体育专项页复核，不自动改写既有版本放行结论。

停用方式：从 `SPORTS_QA_PROJECT_IDS` 移除体育项目ID并重启API，取消尚未完成Session，停止体育专用Runner；未来娃屿配置不动。新迁移只增两表，`alembic downgrade -1` 会删除体育套件和Session关联，因此先导出报告/备份；AIQE历史Run与证据表不删除。不要在其他分支的数据库上跑本分支迁移。


## 6. 2026-12-03：15条范围与真实结果

按用户指定的进行中赛事 `l5ergphko9ljr8k` 完成真实Test5运行：8 PASS、1 FAIL、6 BLOCKED。Session `17c0d196-a31d-4552-9ca3-add89381d7ae`；Run `24b6ba2c-37b5-4a3d-8aa0-fd979d5edb06`。入口：<http://127.0.0.1:5367/sports-qa?versionTaskId=1&suiteId=a79a3753-83a7-469e-835f-1fba0347a944&sessionId=17c0d196-a31d-4552-9ca3-add89381d7ae>。

- S01/S02/S03/S04/S06/S07/S08/S15通过。赛事按ID遍历嵌套match组，资讯列表与同ID详情比较；不再取列表首项代替指定实体。
- S09失败：移动端搜索结果href指向Test5以外的 `web.camel1.live`。仅观察链接，未点击。截图、Trace和实际/期望保留为缺陷候选。
- S05/S10等待用户端账号与鉴权契约，S11后台登录健康检查未通过；S12/S14等待后台同ID查询契约及可用会话，S13等待独立只读角色与拒绝契约。前置缺失不会伪造通过。

固定数据有有效期。本轮30分钟数据窗已于2026-12-03 11:10:13（上海）到期；历史报告可看，新运行应先更新数据、编译新套件并由人批准。续审批不能延长数据有效期。进行中状态在浏览器步骤前复核，比赛结束或观察不到时阻塞。本版尚不支持每轮自动发现并冻结另一场进行中赛事。

编译器只产出套件，不批准或启动：

```powershell
python scripts/qa/build-sports-baseline.py --fixture docs/sports-qa/fixtures/test5-20261203-live.json --output docs/sports-qa/suite.test5-15.json
```

上例使用的是历史夹具；重编译不会刷新其有效期。v1/v2是已执行历史资产，v3为未执行提案，不能混淆为本轮结果。

只读POST需要目标策略显式批准，且仅允许固定注册的4个查询地址：news/list_visible、search/query、search/hot、search/recommend；快照保留完整路径限制。news/save、audit等不允许。其他项目不配置此字段时保持原策略行为。后台会话健康使用受保护的 `/nav`，不以公开 `/main` 外壳作为登录成功；可选本机 `SPORTS_QA_ADMIN_PROFILE` 仅执行正常登录，不强制踢人、不发送短信、不猜密码。当前真实环境续登录未通过，不能宣传为已解决账号可用性。

Runner记录启动时源码指纹；文件变更后拒绝继续执行并提示重启。体育PNG证据按结构、CRC及文本块扫描，避免随机压缩像素触发邮箱误报；已知密钥与文本敏感信息仍拒绝。报告展示动作失败、实际/期望、证据拒收原因；同一路由切换套件会刷新审批范围。原7项人工运行保持4 PASS/2 FAIL/1 NOT_PROVEN，未回填通过。

导出同一报告服务及Hash验证后的脱敏证据（在backend目录运行，连接本分支独立DB）：

```powershell
python ../../scripts/qa/export-sports-report.py --session-id 17c0d196-a31d-4552-9ca3-add89381d7ae --output ../../artifacts/sports-qa/20261203/live-round
```

完整分析：`artifacts/sports-qa/20261203/体育项目15条真实测试与失败分析.md`；四轮报告和证据保存在同目录，均不进入Git。代码验收记录见 `work-logs/sports-qa-qa.md`。无自动缺陷关闭、生产访问或版本放行。


## 7. 每轮自动选择进行中赛事（2026-12-03续）

当前推荐套件改为 `suite.test5-15.auto-live.json`。前文固定赛事套件和到期时间仅为历史记录；新模板不保存固定赛事ID、固定日期或固定数据截止时间。

每轮新Session：检查同一份规则审批和测试策略→按上海日期GET最新赛事API及Test5首页→筛选进行中足球→核对首页同ID详情链接位于Test5→确定本轮唯一赛事→绑定S01/S02/S06/S07/S09/S15的输入及断言预期→冻结本轮数据与运行图→派发。模板、原Workflow和审批指纹不被改写；幂等重试复用原Session，不会重新选赛。CLI loop每个新Session也走同一入口。

选赛要求：状态2—7、开赛时间在过去4小时内、同ID重复分组没有队伍/状态冲突、实时状态相符、记录未屏蔽、Test5首页有合法同ID足球直播路径。优先上半场，再按最近开赛时间和ID确定顺序。API不可用/截断、无合适赛事分别记录LIVE_SOURCE_UNAVAILABLE/NO_LIVE_MATCH；相关6项阻塞，其余检查继续，不回退到昨日比赛或生产链接。搜索也使用本轮主队与赛事ID。

每轮保存选赛时间、状态、队伍、ID、来源请求/响应及SHA256；报告显示本轮赛事。单轮数据窗仍为30分钟，防止积压后用过时快照执行；下一轮会自动重新查询并生成新窗口，无需为换场重新审批。轮内赛况改变时保留原始证据并阻塞，不悄悄换场。规则授权仍按现有24小时期限，需要人工续期；这与固定赛事到期不同。

编译规则模板（不批准、不运行）：

```powershell
python scripts/qa/build-sports-baseline.py --fixture docs/sports-qa/fixtures/test5-20261203-live.json --auto-live --output docs/sports-qa/suite.test5-15.auto-live.json
```

该参数只沿用原夹具中的资讯和其他业务范围，赛事字段替换为受控数据引用。资讯固定记录如后续下架仍可能失败，尚未实现自动选资讯。无写入/账号清理/生产访问，也不自动延长审批。

账号及查询规则见 [阻塞资料填写表](阻塞资料填写表.md)。被Git忽略的可填写副本位于 `artifacts/sports-qa/体育测试Agent-阻塞资料填写表.private.md`，实际凭据仅放本机私有文件。通常需要前端用户、后台专用管理员、后台只读角色三类账号；6条账号/契约阻塞未因此解除。


## 8. 互斥账号与资讯配置核对（2026-12-03）

当前15条资产为 `suite.test5-15.business.json`，编译参数 `--business-checks`；它保留每轮自动选赛规则，并补充真实用户鉴权、用户页面退出、后台记录及资讯投放配置核对。凭据只读本机忽略文件，启动脚本注入路径 `SPORTS_QA_USER_PROFILE` / `SPORTS_QA_ADMIN_PROFILE`；不写入套件或Git。

后台按每个需要它的检查建立独立作用域：正常登录→带来源页信息读取受保护菜单→执行检查→finally退出→再次访问main确认跳回登录。未复用个人会话、不强制踢人、未发送短信；互斥账号不跨用例长期占用。发现旧脚本缺少Referer，导致菜单和资源被跳回登录；实际 `/nav` 是有效菜单接口，补上后台来源页后已验证。S11/S12/S14各自记录释放证明与日志证据。业务异常仍退出；网络断连或进程被强制终止不能凭空证明释放，退出未确认时阻塞并提示核对。

资讯映射依据为真实前端运行配置X_NODE=camel、前端语言/球类查询代码，以及后台News表单/脚本：nodes、sport_live_news_show、audit_status、language、sportType。固定只读后台查询 `/ee/sports_live/News/query` 不放开任意后台POST。先选当前Test5同球类首页实际可见记录，再核对同ID后台记录、可见API详情与Web标题。S14分别检查足球和篮球各一条正向资讯；不宣称覆盖所有站点或隐藏/审核中资讯组合。生产别名只作为配置标签读取，未访问生产链接。

S05验证真实用户ID与有效/无效Token；S10用真实登录接口创建新会话，在My页核对身份，访问 `/my/setting` 点击页面退出，检查首页跳转及旧Token失效。尚未覆盖登录弹窗的填写提交。公开My页允许匿名显示Login，不能用“接口退出后重新打开My”代替退出按钮跳转验收。

S13仍需独立只读角色账号。运营管理员不能替代，只报告READONLY_ROLE_MISSING，不创建账号、不修改权限、不发送业务写请求。

单轮Trace扫描仅把实际认证Cookie作为密钥，语言/国家标志不作为短密钥；真实凭据和会话值仍脱敏/拒收。导航最多30秒，其他步骤仍最多10秒。新轮次再次选到同一进行中比赛时复用不可变图快照，每轮观察和有效期独立保存，避免重复快照冲突。


## 9. 当前验收范围（2026-12-04用户决定）

推荐资产改为 `suite.test5-current.json`，编译参数 `--test5-accepted-scope`。原15条资产和历史运行均保留；新套件实际执行13项，`excluded_cases`显式记录S09搜索跨生产已知问题、S13本轮不验证只读角色。排除项不当作通过，批准指纹覆盖理由和范围；后台仍使用现有专用账号且每次检查后退出，不改变实际角色权限或生产目标授权。

报告增加scope_total与excluded_cases，页面、导出文件同时展示基线15/实际13/排除2。排除只允许S09/S13，不能重复或与执行项重叠。其他项目默认行为不变，无SQL迁移。

午夜发现赛事API业务日期与上海日历不同。自动选赛会在二者相差至多一天时重新查询业务日期，记录两种日期和来源；仍严格验证近4小时开赛、进行中状态、未屏蔽和Test5首页同ID链接。超过相邻一天或复核失败仍阻塞，不随意翻历史日期。

当前真实Session9988420f-d30a-46f2-bdf6-c2c54a21ab39：13/13通过、0失败、0阻塞，另2项排除。报告及108份Hash验证证据在 `artifacts/sports-qa/20261204/`。跨天首轮8通过/5阻塞记录保留，未抹除。

## 10. 连续验收与中断恢复（2026-12-04）

当前阶段与原方案任务逐项对应见[开发进度](开发进度.md)。连续汇总新增`trial-progress.json`，区分流程完成和业务结论，并核对执行源码指纹、中断/恢复记录、实际执行项样本；排除项不计入样本。旧记录没有中断跟踪时显示未知，不回填为0。达到采样数量也仍需复核可比性，不自动计算稳定率或放行。

同版本试运行发现默认512 KiB响应保留上限截断了实际Test5赛事JSON与首页，不是无进行中赛事。体育独立环境改为4 MiB，保留原三域名、私网单地址、方法和只读POST限制，原策略版本仍可审计；未改公共默认上限。重建已有体育本机环境时可运行 `python scripts/qa/bootstrap-sports-local.py --response-budget-only --max-response-bytes 4194304`，仅对现有策略的响应字节上限创建新版本，不初始化套件、不批准或运行。可配置512 KiB—8 MiB，不能自动取消上限；同值更新不创建新版本。选赛和业务日期复核遇到`body_truncated`现在明确记录LIVE_SOURCE_TRUNCATED，禁止解析或采用被截断数据。

体育Runner恢复策略时保留服务端四项字节/超时预算，包含比默认更小的值；不从Workflow输入接收预算覆盖。状态复核和一致性对比发现截断时明确阻塞；复核失败但无法观察新状态时保留原产品失败，不将其改成“比赛状态变化”。其他项目的快照恢复路径保持原样。

体育工作区内执行以下命令，使用本机私有平台凭据，串行运行两轮已批准套件。套件ID需对应页面批准的当前范围；命令不会批准、续期或切换套件。每轮都是新Session，重新选取进行中赛事，同一轮固定赛事ID。

```powershell
./scripts/qa/start-sports-acceptance.ps1 -SuiteId ef17fe0c-56a8-4cd9-96c9-8b8cf18481cd -OutputDirectory artifacts/sports-qa/20261204/continuous-acceptance -Rounds 2 -IntervalSeconds 1
```

相同命令与输出目录用于恢复；新的验收批次使用新的输出子目录。已完成批次再次执行只读取已有结果，不额外派发。轮数、间隔、平台、项目、版本任务、套件或指纹变化时拒绝恢复。每批最多20轮，默认2轮、间隔60秒；本功能是有明确终点的连续验收，不创建常驻计划任务。

`batch-state.json`在派发前持久化幂等标识，连接中断后沿用原请求；已知Session只查询原任务。文件锁阻止同一批次被同时启动，进程结束后系统释放锁，无需删除锁文件。轮间再次预检，审批到期/节点离线时停止并保留原因。等待超时返回3，原任务继续运行，不提前声称后台已退出；原命令恢复观察，或在平台取消后核对退出证据。后台退出未确认时停止后续轮次，禁止自动重试登录。

输出包含逐轮JSON/Markdown及`连续验收汇总.md`：通过/失败/阻塞、实际分母、排除理由、本轮赛事、后台退出确认；失败项附实际/期望、诊断与证据ID。JSON由平台报告服务生成，保留证据验证结果；截图/Trace下载仍使用`export-sports-report.py`。失败轮不会被后续通过覆盖。退出码0=所有轮PASS，1=有非PASS轮，2=预检/恢复/释放阻塞，3=等待超时，130=中断。停止后原报告仍可在体育页面查看。

首次真实连续验收为13/13和12/13。第二轮S10的/my返回HTTP503，截图为Service temporarily unavailable；用户会话最终清理已确认。该失败保留在`artifacts/sports-qa/20261204/continuous-acceptance/连续验收-失败原因与证据.md`。已改进业务浏览器检查，HTTP错误直接显示地址和状态，不再只报告身份元素等待超时；未通过浏览器检查不会让整体业务断言显示通过。


## 11. 修订15项首用验收（2026-12-04）

范围及已知限制见[首用补齐验收](首用补齐验收.md)，资产为`suite.test5-completion.json`。用户已批准的套件为`df3b8c2f-61e6-4e65-a95d-3c22f74e8084`，批准有期限，运行前继续预检；不使用AI代批。

S09核对Test5移动端球队、联赛、资讯搜索结果，不点击结果；S10真实填写登录弹窗后退出；S13使用运营账号验证访问及匿名隔离，已撤回只读角色要求。S14/S15做15秒只读稳定性观察，保存连续采样；没有源变更时刻，不宣称真实传播延迟。没有合格的进行中赛事时，仅赛事相关项阻塞，其余继续。

故障注入只用于本机体育工作区：

```powershell
python scripts/qa/sports_recovery_acceptance.py --suite-id <已批准套件ID> --mode interrupt --rounds 2 --output artifacts/sports-qa/<日期>/interrupt
python scripts/qa/sports_recovery_acceptance.py --suite-id <已批准套件ID> --mode cancel-running --rounds 2 --output artifacts/sports-qa/<日期>/cancel
```

仅在未登录的S09搜索节点实际被Worker认领时中断或取消。中断只停止体育Worker，保留API/UI，等待租约自然到期后重领；旧尝试必须记为结果未知，新尝试追加，不覆盖旧记录。没有安全节点、另有活动任务或账号释放未确认则停止并保留记录。重复同一命令恢复原任务，不另建运行。注入轮的业务结果与恢复验收结果分别判断。

`start-sports-local.ps1`新增`worker-status`、`stop-worker`、`start-worker`，均按本工作区进程归属限定。故障控制器使用已有PowerShell 7及文件日志，不更改系统执行策略。默认租约300秒；测试期间如临时调整本机体育租约，必须留存调整记录、还原配置并重启后再进行正常轮验证。


## 12. 页面周期主流程回归（T12）

首次部署先应用`20261204_sports_recurring`迁移，再启用体育独立环境的`SPORTS_SCHEDULE_ENABLED=true`并重启。公共默认false；只开启SPORTS_QA_PROJECT_IDS中的项目。派发器每5秒做轻量检查，浏览器仍由既有体育Worker执行，API不持有浏览器。原plan/ui调度路径保持，sports类型须走体育专用入口。

本机体育库原由bootstrap建表，没有Alembic历史；已先备份，只通过该增量迁移添加sports_recurring、sports_recurring_slots、sports_project_gate三张表，没有伪造已有迁移记录或重跑历史升级。迁移及原表行数复核在本机recurring-development/local-migration.json。正常带迁移历史的部署使用标准alembic upgrade head。

### 操作步骤

1. 从版本任务进入体育Agent，选择15项套件。原套件仍需有效人工批准。
2. 在“周期主流程回归”填写北京时间开始/结束、间隔分钟、最大轮数和每轮预算，保存草稿。默认未授权、未启动。
3. 点击“查看持续授权范围”，核对完整配置、套件、目标环境、执行源码资产、角色和目标策略；勾选确认后“批准持续授权”。只有拥有审批权限的人可以批准；Agent不能代批。
4. 批准后仍是暂停状态，点击“启用周期回归”才运行。持续授权最多24小时，并与原套件期限及配置结束时间取较短者；资产/角色/环境/策略/套件变化后拒绝派发，须重新核对。修改配置请新建草稿，旧记录保留。
5. 逐轮查看结果和证据。“暂停后续派发”不取消当前任务；需要取消时进入该轮报告单独取消。立即执行与周期任务共享项目级互斥和总轮数上限。

同一计划时隙在数据库唯一，重复请求沿用原Session。错过一个以上执行间隔不突发补跑，保留SKIPPED原因；上一轮未结束或手动运行占用时跳过该时隙。节点/授权/账号问题暂停后续派发，原因可见；业务断言失败和无赛事阻塞保留真实结论，不自动改断言。

### 账号隔离与资源处置

后台账号每项正常登录后退出；前端用户也退出并验证。取消发生于S05/S10/S11～S14实际运行中时，将账号释放视为未知，停止新的项目运行。终态报告中的“人工核对说明”只能由有审批权限的人填写，并明确勾选已核对账号退出及浏览器清理后解除隔离。该操作是带身份/时间/说明的人工声明，不改变原失败/取消记录，不称为自动验证通过；仍在执行的任务不能解除隔离。

Trace压缩输入限定20MiB、总展开50MiB、单成员8MiB、单文本行1MiB；超过预算明确报错，不跳过必需证据算PASS。Trace处理失败仍关闭浏览器。报告增加接口HTTP状态、业务code/msg、异常阶段、堆栈证据和Trace大小。预算/授权到期停止新业务请求，已有用户会话仅允许凭本轮已知Token在固定logout地址做30秒内的退出清理，不扩展其他URL/方法权限。

### 验证、停用和回退

受控检查覆盖到期、撤销、配置/环境/角色/资产/策略变化、跨项目、数据库双连接同一时隙并发、手动互斥、漏跑、预算取消、资源释放未知、人工处置、Trace故障及迁移往返；真实连续运行结论另记，不能用受控夹具代替Test5验收。

停用先暂停所有体育模板，等当前运行终态并核对退出，再将SPORTS_SCHEDULE_ENABLED=false并重启体育服务。保留新表与历史证据即可回退功能开关；回退旧代码前备份。若确需downgrade迁移，应先导出模板/时隙记录并确认没有活动任务；不可直接删除表丢失执行历史。生产默认不启用此本机功能。

新增体育契约见`openapi.json`。接口：GET/POST recurring、GET recurring/{id}/review、POST recurring/{id}/approve、POST recurring/{id}/control/{pause|resume|revoke}、POST recurring/{id}/trigger、POST sessions/{id}/resource-release；均继承项目与权限校验。旧Session/Run/证据入口保持。


### 本轮统一验证结果

最终三轮同一执行版本cb26398均15/15、首轮通过数均15，无失败/阻塞/重试，45项匹配14份执行指纹；25个授权源文件未变化。每轮145份共435份证据逐份SHA256复验，含39截图、39Trace。后台12次退出、前端用户6次退出均确认，9组同步观察各2样本一致；无活动Job/未终态节点。

在首轮终态且账号退出确认后停止/重启体育API、前端和Worker；原模板、时隙、Session、Run、15个节点和尝试数均保留。恢复后两轮自动调度。期间是有界、明确的人为暂停及重启验证，不宣传无人接管长期稳定性。实际S09运行时手动启动409拒绝，原键重放返回同一Session，项目Session数44→44。

达到3轮次数上限后自动暂停，继续启用和派发第四轮均409/RECURRING_BUDGET_EXHAUSTED，时隙5→5；3个真实执行、2个上一轮未收口SKIPPED。最终已显式暂停收口并关闭通用调度关联开关，保留授权及全部历史。

[统一验收报告与失败证据](../../artifacts/sports-qa/20261204/recurring-development/周期回归1-4阶段-统一验收报告.md)。当前模板已用尽3轮额度，继续运行需在页面创建新的明确预算草稿并人工核对，不会自动续期或扩容。
