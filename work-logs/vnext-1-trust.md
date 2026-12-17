# VNext.1 评测可信性与错误放行整改

基线为 main 的 9f2a279。本次复核以 2026-12-17 评估中的 16 个场景为准。测试使用构造数据和回环地址，未连接业务环境或真实手机。

## 验收结果与复查入口

| 场景 | 预期行为 | 回归测试入口 |
| --- | --- | --- |
| 01、02 需求提取 | 保留 20 条分行需求、3 个同句分项和长句尾部。超过 300 个验收点、60000 字或 100 页蓝湖输入时明确要求拆分。模型输入过长时使用完整规则生成。 | test_full_coverage_and_compound_requirements、test_explicit_limit_instead_of_silent_truncation |
| 03、15 审核冻结 | 低于 80 分或缺验收点时禁止批准。冻结摘要包括前置身份、环境、项目、目标版本、来源、知识版本、有效端、断言与审核人。 | test_quality_and_precondition_gate、test_missing_ac_and_stale_verdict |
| 04、16 验收证据 | 逐项展示检查目标、期望值、实测值和结论。HTTP 200 无法单独证明业务通过。缺失断言、回放、合成状态、设备连接探测均不能证明实测通过。 | test_probe_checks_real_observations、test_chromium_real_page_bad_layout_and_console_fail_despite_http_200、test_declared_check_must_be_forwarded_and_verified |
| 05、06、12 多端执行 | 按冻结端逐一比对。缺记录、跨项目、端不匹配或派发失败阻塞，排队等待，明确失败禁止上线并生成防复发知识草案。 | test_every_target_must_report、test_legacy_run_lists_do_not_discard_unmatched_or_failed_runs、test_all_devices_with_verified_data_pass_then_unavailable_blocks |
| 07、11、13 结果回填 | 已派发的人工项须记录实际表现或证据。服务端追加执行者和时间。不能使用回填接口修改自动项、指定运行记录或清除首败。 | test_api_manual_history、test_api_protects_automatic_and_hard_gate、test_manual_and_waiver_guards |
| 08、09、14 豁免 | P0 和硬门禁不得豁免。口径变更进入知识审核，批准后创建独立复测草稿，改动项需人工核验。列表和详情读取时处理失效风险单。 | test_expired_on_read、test_retest_and_spec_approval_leave_original_failure、test_generate_review_freeze_waive_and_kb_evolution_end_to_end |
| 10 重复派发 | 状态条件更新与冻结摘要约束同一次批准。重复请求返回现有进度，显式复测新建草稿，保留父评测集编号和摘要，不复用结果与豁免。 | test_concurrent_dispatch_and_restart_are_idempotent |

## 使用和限制

- 在评测工作台审核验收条件。自动检查可填 `horizontal_overflow == false, broken_images == 0` 等受支持的条件。没有可用采集器的业务规则可在冻结前转人工核验。冻结后修改口径需重新审核、复测。
- 旧版缺少可信证据的通过结论会在读取时重新评估。冻结摘要已变化或证据不足时应新建复测草稿。审批、派发和结果记录沿用现有数据库表。
- 评测集的自动项采用逐端判定。人工项保存评测项级的人工记录，执行者仍需说明实际核验范围。未覆盖设备、真实业务数据及线上故障恢复需另行实测。
- 本次同时将五个专项测试文件加入主干工作流。完整测试入口见 `.github/workflows/main-quality-gate.yml`。前端交互回归见 `src/pages/knowledge/__tests__/EvalKnowledgeActions.test.tsx`。
