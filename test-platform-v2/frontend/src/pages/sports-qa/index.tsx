import SportsRecurringPanel from './recurring'
import SportsEnvironmentPanel from './environment-check'
import SportsCandidatesPanel from './candidates'
import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { Badge, Button, Card, CardContent, CardHeader, CardTitle, PageShell } from '@/ui'
import { useAuthStore } from '@/stores/auth'
import {
  approveSportsSuite, cancelSportsSession, importSportsSuite, launchSportsSuite, releaseSportsResources,
  sportsPreflight, sportsReport, sportsSessions, sportsStatus, sportsSuites,
} from '@/api/sportsQa'

const labels: Record<string, string> = {
  PASS: '通过', FAIL: '失败', BLOCKED: '阻塞', NOT_PROVEN: '证据不足', NOT_RUN: '未执行',
  QUEUED: '排队中', RUNNING: '执行中', COMPLETED: '执行结束', CANCELED: '已取消', ERROR: '执行异常',
  CONSISTENT: '一致', INCONSISTENT: '不一致', UNVERIFIABLE: '无法验证',
}
const text = (value: string) => labels[value] ?? value
const publicModules: Record<string, string> = { public_competition: '联赛', public_team: '球队', public_player: '球员', public_faq: 'FAQ', season_context: '联赛赛季', team_roster: '球队阵容', player_season_stats: '球员赛季统计', faq_entry: 'FAQ页面入口', faq_pagination: 'FAQ翻页' }
const publicFields: Record<string, string> = { name: '名称', en_title: '英文标题', en_content: '英文内容', competition_id: '联赛ID', season_id: '赛季ID', season_ids: '本轮赛季', player_id: '球员ID', team_id: '球队ID', sample_player_ids: '抽样球员ID', returned_to_faq: '已返回FAQ', page: '页码', faq_id: 'FAQ标识' }
const previewValue = (value: unknown) => String(typeof value === 'string' ? value : JSON.stringify(value) ?? '缺失').slice(0, 160)

export function SportsQaEntry({ versionTaskId }: { versionTaskId: number }) {
  const projectId = useAuthStore((state) => state.currentProjectId)
  const [enabledProject, setEnabledProject] = useState<number | null>(null)
  useEffect(() => {
    const controller = new AbortController()
    if (projectId) void sportsStatus(controller.signal).then((result) => {
      if (!controller.signal.aborted) setEnabledProject(result.enabled ? projectId : null)
    }).catch(() => undefined)
    return () => controller.abort()
  }, [projectId])
  if (!projectId || enabledProject !== projectId) return null
  return <Link className="text-primary underline underline-offset-4" to={`/sports-qa?versionTaskId=${versionTaskId}`}>进入体育测试 Agent</Link>
}

function SportsWorkspace({ projectId }: { projectId: number }) {
  const cache = useQueryClient()
  const [search] = useSearchParams()
  const versionTaskId = Number(search.get('versionTaskId')) || undefined
  const [suiteId, setSuiteId] = useState(search.get('suiteId') ?? '')
  const [sessionId, setSessionId] = useState(search.get('sessionId') ?? '')
  const [reviewed, setReviewed] = useState(false)
  const [releaseNote, setReleaseNote] = useState('')
  const [releaseConfirmed, setReleaseConfirmed] = useState(false)
  const [preflightText, setPreflightText] = useState('')
  const [actionMessage, setActionMessage] = useState('')
  const permissions = useAuthStore((state) => state.permissions)
  const can = (permission: string) => permissions.includes('*') || permissions.includes(permission)
  const status = useQuery({ queryKey: ['sports-qa-enabled', projectId], queryFn: ({ signal }) => sportsStatus(signal) })
  const suites = useQuery({ queryKey: ['sports-suites', projectId], queryFn: ({ signal }) => sportsSuites(signal), enabled: status.data?.enabled === true })
  const sessions = useQuery({ queryKey: ['sports-sessions', projectId], queryFn: ({ signal }) => sportsSessions(signal), enabled: status.data?.enabled === true, refetchInterval: 5000 })
  const report = useQuery({
    queryKey: ['sports-report', projectId, sessionId], queryFn: ({ signal }) => sportsReport(sessionId, signal),
    enabled: Boolean(sessionId), refetchInterval: (query) => query.state.data?.terminal ? false : 3000,
  })
  const suite = suites.data?.find((item) => item.id === suiteId)
  const approved = Boolean(suite?.approved_by && suite.expires_at && new Date(suite.expires_at).getTime() > Date.now())
  const action = useMutation({
    mutationFn: async (kind: 'approve' | 'preflight' | 'launch' | 'cancel' | 'release') => {
      if (kind === 'cancel') return cancelSportsSession(sessionId)
      if (kind === 'release') {
        if (!releaseConfirmed || releaseNote.trim().length < 10) throw new Error('请人工确认账号已退出并填写核对说明')
        const result = await releaseSportsResources(sessionId, releaseNote)
        setReleaseConfirmed(false); setReleaseNote(''); return result
      }
      if (!suite) throw new Error('请先选择体育套件')
      setActionMessage('')
      if (kind === 'approve') {
        const updated = await approveSportsSuite(suite)
        if (updated.id) cache.setQueryData(['sports-suites', projectId], suites.data?.map((item) => item.id === updated.id ? updated : item))
        setReviewed(false)
        setPreflightText('')
        setActionMessage('套件已批准，授权有效期为 24 小时。可以检查运行条件并开始体育冒烟。')
        return
      }
      if (kind === 'preflight') {
        const result = await sportsPreflight(suite.id)
        setPreflightText(result.ok ? '预检通过，可以执行。' : result.issues.map((item) => `${item.code}：${item.message}`).join('\n'))
        return
      }
      const result = await launchSportsSuite(suite.id, versionTaskId)
      setSessionId(result.session_id)
    },
    onSuccess: () => { void cache.invalidateQueries({ queryKey: ['sports-suites', projectId] }); void cache.invalidateQueries({ queryKey: ['sports-sessions', projectId] }); void cache.invalidateQueries({ queryKey: ['sports-report', projectId] }) },
    onError: (error: Error) => { setActionMessage(`操作失败：${error.message}`); toast.error(error.message) },
  })
  const upload = useMutation({
    mutationFn: async (file: File) => importSportsSuite(JSON.parse(await file.text()) as unknown),
    onSuccess: (result) => { setSuiteId(result.id); setReviewed(false); void cache.invalidateQueries({ queryKey: ['sports-suites', projectId] }) },
    onError: (error: Error) => toast.error(error.message),
  })
  if (status.isPending) return <p role="status">正在读取体育项目配置…</p>
  if (status.error) return <p role="alert">{status.error.message}</p>
  if (!status.data?.enabled) return <p>当前项目未启用体育测试 Agent，请切换到已配置的体育项目。</p>
  return <div className="space-y-6">
    <p className="text-muted-foreground">审核已确认的测试范围后，自动执行接口、用户端和后台检查，并汇总证据。当前仅开放只读冒烟。{versionTaskId ? ` 本次关联版本任务 #${versionTaskId}。` : ''}</p>
    <Card><CardHeader><CardTitle>测试套件</CardTitle></CardHeader><CardContent className="space-y-4">
      {can('mission:execute') && <label className="block">导入审核用的套件文件 <input className="ml-3" type="file" accept="application/json,.json" aria-label="导入体育套件" disabled={upload.isPending} onChange={(event) => { const file = event.target.files?.[0]; if (file) upload.mutate(file) }} /></label>}
      <label className="block">选择套件 <select className="ml-3 rounded border bg-background p-2" value={suiteId} onChange={(event) => { setSuiteId(event.target.value); setReviewed(false); setPreflightText(''); setActionMessage('') }}><option value="">请选择</option>{suites.data?.map((item) => <option key={item.id} value={item.id}>{item.name.replace(/（待审核）$/, '')}</option>)}</select></label>
      {suites.error && <p role="alert">{suites.error.message}</p>}
      {suite && <>
        <p>共 {suite.definition.cases.length} 条用例 · 环境 #{suite.environment_id} · <strong>{approved ? '已批准' : suite.approved_by ? '授权已过期，需重新审核' : '待审批'}</strong>{suite.expires_at ? ` · 授权有效期至 ${new Date(suite.expires_at).toLocaleString()}` : ''}</p>
        {suite.definition.fixture_expires_at && <p className="text-sm">冻结业务数据有效期至 {new Date(suite.definition.fixture_expires_at).toLocaleString()}，数据到期后需要复核数据，批准续期不会延长此窗口。</p>}
        {suite.definition.match_selection && <p>每轮自动选择进行中的足球赛事，并在本轮固定同一ID。无合适比赛时阻塞赛事相关项，其他检查继续；下轮重新选赛。每轮数据窗口 {suite.definition.match_selection.max_age_seconds / 60} 分钟，规则授权仍需在有效期内。</p>}
        <ul className="space-y-1">{suite.definition.cases.map((item) => <li key={item.case_id}>{item.case_id} · {item.platform} · {item.title} <span className="text-muted-foreground">（依据：{item.source_ref.replace(/，待负责人审核$/, '')}）</span>{item.blocked_reason && <p className="break-words text-sm">前置阻塞：{item.blocked_reason}</p>}</li>)}</ul>
        {!!suite.definition.excluded_cases?.length && <div className="rounded border p-3"><p>本轮排除 {suite.definition.excluded_cases.length} 项，不计为通过：</p>{suite.definition.excluded_cases.map((item) => <p key={item.case_id}>{item.case_id}：{item.reason}（{item.source_ref}）</p>)}</div>}
        <details><summary className="cursor-pointer">核对目标、步骤与断言的完整审批范围</summary><pre className="max-h-80 overflow-auto whitespace-pre-wrap rounded border p-3 text-xs">{JSON.stringify(suite.definition, null, 2)}</pre></details>
        {can('execution:manage') && <label className="flex gap-2"><input type="checkbox" checked={reviewed} onChange={(event) => setReviewed(event.target.checked)} />我已核对套件文件的目标环境、完整步骤和预期依据，授权该冻结套件运行 24 小时。</label>}
        <div className="flex flex-wrap gap-3">
          {can('execution:manage') && <Button disabled={!reviewed || action.isPending} onClick={() => action.mutate('approve')}>{approved ? '重新批准并续期' : '批准套件'}</Button>}
          <Button variant="outline" disabled={action.isPending} onClick={() => action.mutate('preflight')}>检查运行条件</Button>
          {can('mission:execute') && <Button disabled={!approved || action.isPending} onClick={() => action.mutate('launch')}>开始体育冒烟</Button>}
        </div>
        {preflightText && <pre className="whitespace-pre-wrap text-sm" role="status">{preflightText}</pre>}
        {actionMessage && <p role="status">{actionMessage}</p>}
      </>}
    </CardContent></Card>
    <SportsCandidatesPanel key={`${projectId}-${versionTaskId}`} projectId={projectId} versionTaskId={versionTaskId}
      suites={suites.data ?? []} canExecute={can('mission:execute')} canManage={can('execution:manage')}
      onSession={(id) => { setSessionId(id); void cache.invalidateQueries({ queryKey: ['sports-sessions', projectId] }) }} />
    {suite && <SportsEnvironmentPanel key={`${projectId}-${suite.id}`} suiteId={suite.id} projectId={projectId} canExecute={can('mission:execute')} />}
    {suite && <SportsRecurringPanel key={suite.id} suite={suite} projectId={projectId} versionTaskId={versionTaskId} canManage={can('execution:manage')} canExecute={can('mission:execute')} />}
    <Card><CardHeader><CardTitle>运行记录</CardTitle></CardHeader><CardContent className="flex flex-wrap gap-2">
      {sessions.data?.map((item) => <Button key={item.session_id} aria-pressed={sessionId === item.session_id} variant={sessionId === item.session_id ? 'default' : 'outline'} onClick={() => setSessionId(item.session_id)}>{item.session_id.slice(0, 8)} · {text(item.status)}</Button>)}
      {!sessions.data?.length && <p>尚无运行记录。</p>}
      {sessions.error && <p role="alert">{sessions.error.message}</p>}
    </CardContent></Card>
    {report.error && <p role="alert">{report.error.message}</p>}
    {report.data && <Card><CardHeader><CardTitle>执行与证据</CardTitle></CardHeader><CardContent className="space-y-4">
      <div className="flex flex-wrap items-center gap-3"><Badge>{text(report.data.status)}</Badge><strong>{text(report.data.outcome)}</strong><span>通过 {report.data.passed}/{report.data.total} · 首轮通过 {report.data.first_passed}/{report.data.total}</span></div>
      <p>失败 {report.data.failed} · 阻塞 {report.data.blocked} · 未执行 {report.data.not_run} · 证据不足 {report.data.not_proven}</p>
      <p>{report.data.release_recommendation}</p>
      {report.data.candidate_trace && <div className="space-y-2 rounded border p-3">
        <strong>候选关联结果：{text(report.data.candidate_trace.status)}</strong>
        <p>候选 {report.data.candidate_trace.candidate_id ?? '来源待核对'} · 关联 {report.data.candidate_trace.binding_id ?? '待核对'} · 版本任务 #{report.data.candidate_trace.version_task_id ?? '待核对'}</p>
        <p>{report.data.candidate_trace.reason}</p>
        {report.data.candidate_trace.cases.map((c) => <p key={c.candidate_index}>候选{c.candidate_index} {c.title} → {c.suite_case_id}：{text(c.outcome)} · 首轮{text(c.first_outcome)} · 证据{c.artifact_ids.length}份</p>)}
      </div>}
      {!!report.data.excluded_cases?.length && <div className="rounded border p-3"><p>基线 {report.data.scope_total} 项，实际执行 {report.data.total} 项，按用户决定排除 {report.data.excluded_cases.length} 项：</p>{report.data.excluded_cases.map((item) => <p key={item.case_id}>{item.case_id}：{item.reason}</p>)}</div>}

      {report.data.match_selection && <div className="rounded border p-3"><p>本轮自动选赛：{report.data.match_selection.message}</p>{report.data.match_selection.calendar_note && <p>{report.data.match_selection.calendar_note}</p>}{report.data.match_selection.match && <p>{report.data.match_selection.match.home} vs {report.data.match_selection.match.away} · 赛事ID {report.data.match_selection.match.id} · 采样状态 {report.data.match_selection.match.status_id}</p>}<p>选赛时间 {new Date(report.data.match_selection.selected_at).toLocaleString()} · 本轮数据有效至 {new Date(report.data.match_selection.expires_at).toLocaleString()}</p></div>}
      {report.data.preflight.issues?.map((item, index) => <p key={`${item.code}-${index}`} role="alert">{item.code}：{item.message}</p>)}
      {report.data.cases.map((item) => <div key={item.case_id} className="rounded border p-3">
        <p><strong>{item.case_id} · {item.title}</strong> · {text(item.outcome)}</p>
        {item.reasons.length > 0 && <p className="break-words text-sm">{item.reasons.join('；')}</p>}
        {item.diagnostic?.code && <div className="space-y-1 break-words text-sm"><p>错误原因：{item.diagnostic.message || item.diagnostic.code}（{item.diagnostic.code}）</p><p>检查地址：{item.diagnostic.target_url}</p>{item.diagnostic.page_url && <p>实际页面：{item.diagnostic.page_url}</p>}</div>}
        {item.assertions?.filter((value) => value.status === 'FAIL').map((value) => <p key={value.key} className="break-words text-sm">断言 {value.key}：预期 {JSON.stringify(value.expected)}；实际 {JSON.stringify(value.actual)} {value.error}</p>)}
        {item.diagnostic?.admin_session_cleanup?.required && <p>后台账号释放：{item.diagnostic.admin_session_cleanup.logout_verified ? '已退出并验证' : '退出未确认，请核对占用'}</p>}
        {item.diagnostic?.news_mapping?.map((mapping) => <p key={`${mapping.sport_type}-${mapping.id}`}>资讯映射：node {mapping.node} · {mapping.sport_type} · {mapping.id === '***' ? `资讯标识 ${mapping.news_id ?? '***'}` : `ID ${mapping.id}`} · {mapping.page_url}</p>)}
        {item.diagnostic?.login_method && <p className="text-sm">{item.diagnostic.login_method}</p>}
        {item.diagnostic?.business_error && <p role="alert">接口业务错误：HTTP {item.diagnostic.business_error.http_status} · code {item.diagnostic.business_error.code} · {item.diagnostic.business_error.message} · {item.diagnostic.business_error.stage} · {item.diagnostic.business_error.url}</p>}
        {item.diagnostic?.failure_stage && <p>异常发生阶段：{item.diagnostic.failure_stage}（堆栈见步骤证据）</p>}
        {item.diagnostic?.resource_observations?.map((resource, index) => <p key={index}>资源观察：{resource.stage} · Trace {(resource.trace_bytes / 1024 / 1024).toFixed(2)} MiB</p>)}
        {item.diagnostic?.account_scope && <p className="text-sm">{item.diagnostic.account_scope}</p>}
        {item.diagnostic?.search_results?.map((result) => <p key={`${result.category}-${result.entity_id}`}>搜索结果：{result.category} · {result.title}（仅核对结果）</p>)}
        {item.diagnostic?.public_selection && <p>本轮自动选数：{publicModules[item.diagnostic.public_selection.mode] ?? '公开数据'} · 候选 {item.diagnostic.public_selection.candidate_rows} 条 · {item.diagnostic.public_selection.entity ? `选定 ID ${item.diagnostic.public_selection.entity.id}` : '没有可核对实体，详见阻塞原因'}</p>}
        {item.diagnostic?.public_comparison && <div className="space-y-1 break-words text-sm"><p>同一实体核对：预期 ID {previewValue(item.diagnostic.public_comparison.identity.expected)}；实际 ID {previewValue(item.diagnostic.public_comparison.identity.actual)}</p>{Object.entries(item.diagnostic.public_comparison.fields).map(([key, value]) => <p key={key}>{publicFields[key] ?? key}：预期 {previewValue(value.expected)}；实际 {previewValue(value.actual)}</p>)}<p>长内容在此显示前160字，完整对照见步骤证据。</p></div>}
        {item.diagnostic?.sync_observations?.map((observation, index) => <div key={index} className="text-sm"><p>同步观察：{text(observation.status)} · {observation.samples.length} 次采样 · 首次一致耗时 {observation.first_match_seconds === null ? '未观察到' : `${observation.first_match_seconds.toFixed(2)} 秒`}</p><p>{observation.propagation_note}</p></div>)}
        <p className="text-sm text-muted-foreground">{item.failure_category ? `待核查分类：${item.failure_category} · ` : ''}证据 {item.artifact_ids.length} 份</p>
        {item.evidence?.length ? <p className="text-sm">已保存：{[...new Set(item.evidence.map((value) => value.type))].join('、')} · <Link className="text-primary underline" to={`/runs/${report.data!.run_id}`}>查看步骤与证据</Link></p> : null}
      </div>)}
      {report.data.consistency.map((item) => <p key={item.rule_id}>{item.rule_id}：{text(item.status)} {item.reason ?? ''}</p>)}
      {report.data.defect_drafts.map((item) => <p key={item.case_id}>缺陷草稿：{item.title}（{item.note}）</p>)}
      {report.data.terminal && report.data.cleanup_status === 'PENDING_AUTH_RELEASE' && can('execution:manage') && <div className="space-y-2 border p-3"><p>仅在人工核对账号已退出、没有遗留浏览器后解除隔离，原失败记录保留。</p><label>人工核对说明（勿填密码）<textarea value={releaseNote} onChange={(e) => setReleaseNote(e.target.value)} /></label><label><input type="checkbox" checked={releaseConfirmed} onChange={(e) => setReleaseConfirmed(e.target.checked)} />我已人工确认本轮账号退出和浏览器清理</label><Button disabled={!releaseConfirmed || releaseNote.trim().length < 10 || action.isPending} onClick={() => action.mutate('release')}>记录人工确认并解除资源隔离</Button></div>}
      <p className="text-sm text-muted-foreground">资源处置：{report.data.cleanup_status === 'MANUALLY_CONFIRMED' ? '已人工确认退出，原失败记录保留' : report.data.cleanup_status === 'NOT_REQUIRED_READONLY' ? '只读运行，无业务数据需要恢复' : report.data.cleanup_status === 'PENDING_AUTH_RELEASE' ? '账号退出未确认，需人工核对' : '等待运行结束'}。原生 App 未纳入本套件。</p>
      <Link className="text-primary underline" to={`/runs/${report.data.run_id}`}>查看原始步骤、断言和证据文件</Link>
      {!report.data.terminal && can('mission:execute') && <Button variant="outline" disabled={action.isPending} onClick={() => action.mutate('cancel')}>取消本次运行</Button>}
    </CardContent></Card>}
  </div>
}

export default function SportsQaPage() {
  const projectId = useAuthStore((state) => state.currentProjectId)
  const [params] = useSearchParams()
  const workspaceKey = `${projectId}:${params.get('suiteId') ?? ''}:${params.get('sessionId') ?? ''}`
  return <PageShell title="体育测试 Agent"><Link className="text-primary underline" to="/version-tasks">返回版本任务</Link>{projectId ? <SportsWorkspace key={workspaceKey} projectId={projectId} /> : <p>请先选择体育项目。</p>}</PageShell>
}
