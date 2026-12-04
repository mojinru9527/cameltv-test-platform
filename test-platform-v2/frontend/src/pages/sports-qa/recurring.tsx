import { useState } from 'react'
import { Link } from 'react-router'
import { useQuery, useQueryClient, useMutation } from '@tanstack/react-query'
import { Button, Card, CardHeader, CardTitle, CardContent } from '@/ui'
import type { SportsSuite } from '@/api/sportsQa'
import { listRecurring, createRecurring, reviewRecurring, approveRecurring, controlRecurring, triggerRecurring } from '@/api/sportsRecurring'
import type { RecurringTemplate, ScopeReview } from '@/api/sportsRecurring'
const chinaInput = (date: Date) => new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).format(date).replace(' ', 'T')
const display = (time: string) => new Date(time).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai' })
const states: Record<string, string> = { DRAFT: '待授权', PAUSED: '已暂停', ACTIVE: '运行计划已启用', REVOKED: '授权已撤销', RUNNING: '执行中', PASS: '通过', FAIL: '失败', BLOCKED: '阻塞', SKIPPED: '跳过', CANCELED: '已取消' }
export default function SportsRecurringPanel({ suite, projectId, versionTaskId, canManage, canExecute }: { suite: SportsSuite; projectId: number; versionTaskId?: number; canManage: boolean; canExecute: boolean }) {
  const cache = useQueryClient()
  const [interval, setInterval] = useState(60)
  const [runs, setRuns] = useState(3)
  const [budget, setBudget] = useState(900)
  const [start, setStart] = useState(() => chinaInput(new Date(Date.now() + 60000)))
  const [end, setEnd] = useState(() => chinaInput(new Date(Date.now() + 86400000)))
  const [reviews, setReviews] = useState<Record<string, ScopeReview>>({})
  const [checked, setChecked] = useState<Record<string, boolean>>({})
  const [message, setMessage] = useState('')
  const rows = useQuery({ queryKey: ['sports-recurring', projectId], queryFn: ({ signal }) => listRecurring(signal), refetchInterval: 5000 })
  const action = useMutation({
    mutationFn: async ({ kind, row }: { kind: string; row?: RecurringTemplate }) => {
      setMessage('')
      if (kind === 'create') {
        if (!versionTaskId) throw new Error('请从版本任务进入后创建周期回归')
        await createRecurring({ name: `${suite.name}周期回归`.slice(0, 100), suite_id: suite.id, version_task_id: versionTaskId, interval_minutes: interval, max_runs: runs, budget_seconds: budget, start_at: start + '+08:00', end_at: end + '+08:00' })
        setMessage('草稿已保存，尚未授权或启动。')
      } else if (row) {
        if (kind === 'review') {
          const scope = await reviewRecurring(row.id)
          setReviews((old) => ({ ...old, [row.id]: scope }))
          setChecked((old) => ({ ...old, [row.id]: false }))
        } else if (kind === 'approve') {
          if (!checked[row.id] || !reviews[row.id]) throw new Error('请先核对持续授权范围')
          await approveRecurring(row, reviews[row.id]); setChecked((old) => ({ ...old, [row.id]: false }))
          setMessage('持续授权已批准，仍处于暂停状态；启用后才自动派发。')
        } else if (kind === 'trigger') {
          const result = await triggerRecurring(row.id, crypto.randomUUID())
          setMessage(`本次运行已派发：${result.session_id}`)
        } else if (kind === 'pause' || kind === 'resume' || kind === 'revoke') {
          await controlRecurring(row.id, kind)
          setMessage(kind === 'pause' ? '已暂停后续派发，当前运行仍继续；可在运行报告单独取消。' : '操作已保存。')
        }
      }
    },
    onSuccess: () => { void cache.invalidateQueries({ queryKey: ['sports-recurring', projectId] }); void cache.invalidateQueries({ queryKey: ['sports-sessions', projectId] }) },
    onError: (error: Error) => setMessage(`操作失败：${error.message}`),
  })
  return <Card><CardHeader><CardTitle>周期主流程回归</CardTitle></CardHeader><CardContent className="space-y-3">
    <p>北京时间 · 项目并发1 · 后台每次检查后退出 · 保存草稿不会启动。套件批准和持续授权分别核对，授权过期后停止新派发。</p>
    {canExecute && <div className="flex flex-wrap gap-3">
      <label>开始时间（北京时间）<input type="datetime-local" value={start} onChange={(e) => setStart(e.target.value)} /></label>
      <label>结束时间（北京时间）<input type="datetime-local" value={end} onChange={(e) => setEnd(e.target.value)} /></label>
      <label>间隔分钟<input type="number" min={1} max={10080} value={interval} onChange={(e) => setInterval(Number(e.target.value))} /></label>
      <label>最多运行轮数<input type="number" min={1} max={100} value={runs} onChange={(e) => setRuns(Number(e.target.value))} /></label>
      <label>每轮预算秒<input type="number" min={60} max={1800} value={budget} onChange={(e) => setBudget(Number(e.target.value))} /></label>
      <Button disabled={action.isPending || !versionTaskId} onClick={() => action.mutate({ kind: 'create' })}>保存周期回归草稿</Button>
    </div>}
    {rows.error && <p role="alert">{rows.error.message}</p>}
    {message && <p role="status">{message}</p>}
    {rows.data?.filter((row) => row.suite_id === suite.id).map((row) => <div key={row.id} className="rounded border p-3 space-y-2">
      <p><strong>{row.config.name}</strong> · {states[row.state] ?? row.state} · 每{row.config.interval_minutes}分钟 · 最多{row.config.max_runs}轮 · 每轮{row.config.budget_seconds}秒</p>
      <p>配置窗口：{display(row.config.start_at)} 至 {display(row.config.end_at)}</p>
      <p>下一次：{display(row.next_at)} · 授权人：{row.approved_by ?? '尚未批准'} · 授权到期：{row.approved_until ? display(row.approved_until) : '尚未批准'}</p>
      {!row.dispatcher_enabled && <p role="alert">体育周期派发器未启用，请联系本机维护人员。</p>}
      {row.reason && <p>{row.reason}</p>}
      {canManage && <Button variant="outline" disabled={action.isPending} onClick={() => action.mutate({ kind: 'review', row })}>查看持续授权范围</Button>}
      {reviews[row.id] && <><p>请核对上方套件的全部用例，以及本卡片的时间、轮数和预算。授权会绑定当前环境、账号角色、目标策略和执行资产，变化后需重新审核。</p><details><summary>查看完整冻结范围和执行资产指纹</summary><pre className="max-h-80 overflow-auto whitespace-pre-wrap text-xs">{JSON.stringify({ config: row.config, snapshot: reviews[row.id].snapshot }, null, 2)}</pre></details><label><input type="checkbox" checked={!!checked[row.id]} onChange={(e) => setChecked((old) => ({ ...old, [row.id]: e.target.checked }))} />我已核对套件、环境、执行资产、角色、频率、轮数和预算，批准该范围最多24小时。</label>{canManage && <Button disabled={!checked[row.id] || action.isPending} onClick={() => action.mutate({ kind: 'approve', row })}>批准持续授权</Button>}</>}
      {canExecute && <div className="flex flex-wrap gap-2">{(['resume', 'pause', 'trigger', 'revoke'] as const).map((kind) => <Button key={kind} variant="outline" disabled={action.isPending || (kind === 'resume' && !row.dispatcher_enabled)} onClick={() => action.mutate({ kind, row })}>{{ resume: '启用周期回归', pause: '暂停后续派发', trigger: '立即执行一轮', revoke: '撤销持续授权' }[kind]}</Button>)}</div>}
      {row.slots.map((slot) => <p key={slot.id}>{display(slot.due_at)} · {states[slot.status] ?? slot.status} · {slot.reason} {slot.session_id && <Link className="underline" to={`/sports-qa?versionTaskId=${versionTaskId ?? ''}&suiteId=${row.suite_id}&sessionId=${slot.session_id}`}>查看本轮报告与取消</Link>}</p>)}
    </div>)}
  </CardContent></Card>
}
