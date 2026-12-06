import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { SportsCandidate } from '@/api/sportsCandidates'
import type { SportsSuite } from '@/api/sportsQa'
import { createSportsBinding, launchSportsBinding, sportsBindingDetail, sportsBindings } from '@/api/sportsBindings'
import { Button } from '@/ui'

function MappingForm({ candidate, suite, versionTaskId, onSaved }: {
  candidate: SportsCandidate; suite: SportsSuite; versionTaskId: number; onSaved: (id: string) => void
}) {
  const [mapping, setMapping] = useState<Record<number, string>>({})
  const [note, setNote] = useState('')
  const [confirmed, setConfirmed] = useState(false)
  const [requestKey, setRequestKey] = useState(() => crypto.randomUUID())
  const cases = candidate.review?.cases ?? candidate.payload.cases
  const chosen = cases.map((_, index) => mapping[index + 1] ?? '')
  const ready = chosen.every(Boolean) && new Set(chosen).size === cases.length
  const save = useMutation({
    mutationFn: () => createSportsBinding({
      candidate_id: candidate.id, suite_id: suite.id, version_task_id: versionTaskId,
      expected_candidate_checksum: candidate.checksum, expected_review_checksum: candidate.review_checksum!,
      expected_suite_checksum: suite.checksum, confirmed: true, note, idempotency_key: requestKey,
      mappings: cases.map((_, i) => ({ candidate_index: i + 1, suite_case_id: mapping[i + 1] })),
    }),
    onSuccess: (result) => onSaved(result.id),
  })
  const reset = () => { save.reset(); setConfirmed(false); setRequestKey(crypto.randomUUID()) }
  return <div className="space-y-3 rounded border p-3">
    <p>版本任务 #{versionTaskId} · 套件 {suite.name} · 共{suite.definition.cases.length}条实际检查</p>
    {cases.map((c, i) => <label className="block" key={i}>候选{i + 1}：{c.title} · 预期：{c.expected}
      <select className="block w-full rounded border p-2" aria-label={`候选${i + 1}对应执行用例`}
        value={mapping[i + 1] ?? ''} disabled={save.isPending} onChange={(e) => { reset(); setMapping({ ...mapping, [i + 1]: e.target.value }) }}>
        <option value="">请选择对应的实际用例</option>
        {suite.definition.cases.map((s) => <option key={s.case_id} value={s.case_id}>{s.case_id} · {s.title}</option>)}
      </select>
    </label>)}
    <details><summary>核对套件的完整步骤与断言</summary><pre className="max-h-64 overflow-auto whitespace-pre-wrap text-xs">{JSON.stringify(suite.definition, null, 2)}</pre></details>
    <label className="block">关联依据<textarea className="block w-full rounded border p-2" aria-label="关联依据" value={note}
      maxLength={1000} disabled={save.isPending} onChange={(e) => { reset(); setNote(e.target.value) }} /></label>
    <label className="flex gap-2"><input type="checkbox" checked={confirmed} disabled={save.isPending}
      onChange={(e) => setConfirmed(e.target.checked)} />我已逐条核对候选与实际步骤、断言的对应关系，关联不批准运行。</label>
    <Button disabled={!ready || !confirmed || note.trim().length < 10 || !candidate.review_checksum || save.isPending || save.isSuccess}
      onClick={() => save.mutate()}>保存执行关联</Button>
    {save.isSuccess && <p role="status">执行关联已保存；未批准套件或启动运行。</p>}
    {save.error && <p role="alert">关联未完成：{save.error.message}</p>}
  </div>
}

export default function SportsCandidateBindings({ projectId, versionTaskId, candidates, suites, canManage, canExecute, onSession }: {
  projectId: number; versionTaskId?: number; candidates: SportsCandidate[]; suites: SportsSuite[]
  canManage: boolean; canExecute: boolean; onSession?: (id: string) => void
}) {
  const cache = useQueryClient()
  const [candidateId, setCandidateId] = useState('')
  const [suiteId, setSuiteId] = useState('')
  const [bindingId, setBindingId] = useState('')
  const [runKey, setRunKey] = useState(() => crypto.randomUUID())
  const list = useQuery({ queryKey: ['sports-bindings', projectId], queryFn: ({ signal }) => sportsBindings(signal) })
  const detail = useQuery({ queryKey: ['sports-binding', projectId, bindingId],
    queryFn: ({ signal }) => sportsBindingDetail(bindingId, signal), enabled: !!bindingId })
  const candidate = candidates.find((c) => c.id === candidateId && c.project_id === projectId && c.status === 'REVIEWED')
  const suite = suites.find((s) => s.id === suiteId)
  const binding = detail.data?.project_id === projectId && detail.data.id === bindingId ? detail.data : null
  const currentSuite = suites.find((s) => s.id === binding?.suite_id)
  const runnable = !!(binding && currentSuite && currentSuite.checksum === binding.payload.suite_checksum &&
    currentSuite.approved_by && currentSuite.expires_at && new Date(currentSuite.expires_at).getTime() > Date.now())
  const launch = useMutation({
    mutationFn: () => launchSportsBinding(bindingId, runKey),
    onSuccess: (result) => {
      onSession?.(result.session_id); setRunKey(crypto.randomUUID())
      void cache.invalidateQueries({ queryKey: ['sports-binding', projectId, bindingId] })
    },
  })
  const taskId = candidate?.version_task_id ?? versionTaskId
  return <section className="space-y-3 border-t pt-3" aria-label="候选执行关联">
    <h3 className="font-semibold">候选 → 套件 → 版本任务 → 执行报告</h3>
    <p>关联记录人工核对的对应关系；每次启动仍检查套件批准、资料与环境。候选覆盖和整套结果分别展示。</p>
    {canManage && <>
      <label className="block">已审核候选<select aria-label="已审核候选" className="block w-full rounded border p-2"
        value={candidateId} onChange={(e) => setCandidateId(e.target.value)}><option value="">请选择已审核候选</option>
        {candidates.filter((c) => c.project_id === projectId && c.status === 'REVIEWED').map((c) =>
          <option value={c.id} key={c.id}>{c.payload.goal} · {c.id.slice(0, 8)}</option>)}
      </select></label>
      {candidate && <label className="block">执行套件<select aria-label="执行套件" className="block w-full rounded border p-2"
        value={suiteId} onChange={(e) => setSuiteId(e.target.value)}><option value="">请选择现有执行套件</option>
        {suites.map((s) => <option value={s.id} key={s.id}>{s.name}</option>)}
      </select></label>}
      {candidate && !taskId && <p>请从版本任务进入体育测试页面后再关联。</p>}
      {candidate && suite && taskId && <MappingForm key={`${candidate.id}-${candidate.review_checksum}-${suite.id}-${suite.checksum}-${taskId}`}
        candidate={candidate} suite={suite} versionTaskId={taskId} onSaved={(id) => {
          setBindingId(id); void cache.invalidateQueries({ queryKey: ['sports-bindings', projectId] })
        }} />}
    </>}
    <div className="flex flex-wrap gap-2">{list.data?.filter((b) => b.project_id === projectId).map((b) =>
      <Button key={b.id} variant="outline" disabled={launch.isPending} aria-pressed={bindingId === b.id} onClick={() => {
        setBindingId(b.id); setRunKey(crypto.randomUUID()); launch.reset()
      }}>关联 {b.id.slice(0, 8)} · 版本任务 #{b.version_task_id}</Button>)}</div>
    {list.data?.length === 0 && <p>尚无执行关联。</p>}
    {binding && <div className="space-y-2 rounded border p-3">
      <p>候选 {binding.candidate_id} · 套件 {binding.suite_id} · 版本任务 #{binding.version_task_id}</p>
      <p>{binding.execution_note}</p>
      {binding.payload.mappings.map((m) => <p key={m.candidate_index}>候选{m.candidate_index} → {m.suite_case_id}</p>)}
      <p>近期运行（最多50条）：</p>
      {binding.runs?.map((r) => <Button key={r.session_id} variant="outline" onClick={() => onSession?.(r.session_id)}>
        查看报告 {r.session_id.slice(0, 8)} · 执行状态 {r.status}</Button>)}
      {!binding.runs?.length && <p>该关联尚未产生运行，不计为通过。</p>}
      {!runnable && <p>套件未批准、已到期或指纹变化，请先核对并批准套件；保存关联不会批准它。</p>}
      {canExecute && <Button disabled={!runnable || launch.isPending} onClick={() => launch.mutate()}>
        {launch.isPending ? '正在提交关联运行…' : '按此关联启动测试'}</Button>}
    </div>}
    {(list.error || detail.error || launch.error) && <p role="alert">关联操作未完成：{(launch.error ?? detail.error ?? list.error)?.message}</p>}
    <p className="text-sm text-muted-foreground">显示最近100个关联；未通过此关联发起的历史运行不会被补记为候选验证。</p>
  </section>
}
