import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { candidateContracts, createSportsCandidate, reviewSportsCandidate, sportsCandidates, type SportsCandidate } from '@/api/sportsCandidates'
import { Badge, Button, Card, CardContent, CardHeader, CardTitle } from '@/ui'
import SportsCandidateBindings from './candidate-bindings'
import type { SportsSuite } from '@/api/sportsQa'

function CandidateCard({ item, canManage, onReviewed }: {
  item: SportsCandidate; canManage: boolean; onReviewed: () => void
}) {
  const [note, setNote] = useState('')
  const [confirmed, setConfirmed] = useState(false)
  const [cases, setCases] = useState(item.payload.cases)
  const [resolved, setResolved] = useState<Record<number, boolean>>({})
  const review = useMutation({
    mutationFn: (decision: 'REVIEWED' | 'REJECTED') => reviewSportsCandidate(item.id, {
      expected_checksum: item.checksum, decision, confirmed: true, note,
      cases: decision === 'REVIEWED' ? cases.map((c, i) => ({ ...c, questions: resolved[i] ? [] : c.questions })) : null,
    }),
    onSuccess: onReviewed,
  })
  const reviewed = item.status !== 'DRAFT'
  const ready = cases.every((c, i) => c.expected.trim() && (!c.questions.length || resolved[i]))
  const displayed = reviewed ? item.review?.cases ?? item.payload.cases : cases
  return <div className="space-y-3 rounded border p-3">
    <p><Badge>{item.status === 'DRAFT' ? '待内容审核' : item.status === 'REVIEWED' ? '内容已审核' : '已拒绝'}</Badge> {item.payload.goal}</p>
    <p>关联版本任务：{item.version_task_id ?? '未关联'} · 候选 {item.id.slice(0, 8)}</p>
    {displayed.map((c, i) => <div key={i} className="space-y-2 rounded border p-2">
      <p>{c.title} · 接口 #{c.endpoint_id}</p><p className="break-all text-sm">资料依据：{c.source_ref}</p>
      <label className="block">业务预期 {i + 1}<textarea className="block w-full rounded border p-2" aria-label={`业务预期 ${i + 1}`}
        value={c.expected} maxLength={2000} disabled={reviewed || !canManage || review.isPending}
        onChange={(e) => setCases(cases.map((value, index) => index === i ? { ...value, expected: e.target.value } : value))} /></label>
      {c.questions.map((q, index) => <p key={index}>待确认：{q}</p>)}
      {!reviewed && c.questions.length > 0 && canManage && <label className="flex gap-2"><input type="checkbox"
        checked={!!resolved[i]} disabled={review.isPending} onChange={(e) => setResolved({ ...resolved, [i]: e.target.checked })} />
        已补齐第{i + 1}项预期并核对待确认问题</label>}
    </div>)}
    <details><summary>查看冻结资料与原始建议</summary><pre className="max-h-72 overflow-auto whitespace-pre-wrap break-all text-xs">{JSON.stringify(item.payload, null, 2)}</pre></details>
    {reviewed && <p>审核人 #{item.reviewed_by} · {item.reviewed_at && new Date(item.reviewed_at).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai' })}（北京时间） · {item.review?.note}</p>}
    {!reviewed && canManage && <>
      <label className="block">审核说明<textarea className="block w-full rounded border p-2" aria-label="审核说明" value={note}
        minLength={10} maxLength={1000} disabled={review.isPending} onChange={(e) => setNote(e.target.value)} /></label>
      <label className="flex gap-2"><input type="checkbox" checked={confirmed} disabled={review.isPending}
        onChange={(e) => setConfirmed(e.target.checked)} />我已核对原始资料、预期和所有待确认问题；本次仅审核内容。</label>
      <div className="flex gap-3"><Button disabled={!confirmed || note.trim().length < 10 || !ready || review.isPending}
        onClick={() => review.mutate('REVIEWED')}>确认候选内容</Button>
      <Button variant="outline" disabled={!confirmed || note.trim().length < 10 || review.isPending}
        onClick={() => review.mutate('REJECTED')}>拒绝候选</Button></div>
    </>}
    {review.error && <p role="alert">审核未完成：{review.error.message}</p>}
    <p className="text-sm text-muted-foreground">{item.execution_note}</p>
  </div>
}

export default function SportsCandidatesPanel({ projectId, versionTaskId, canExecute, canManage, suites = [], onSession }: {
  projectId: number; versionTaskId?: number; canExecute: boolean; canManage: boolean
  suites?: SportsSuite[]; onSession?: (id: string) => void
}) {
  const cache = useQueryClient()
  const [goal, setGoal] = useState('')
  const [selected, setSelected] = useState<number[]>([])
  const [requestKey, setRequestKey] = useState(() => crypto.randomUUID())
  const contracts = useQuery({ queryKey: ['sports-candidate-contracts', projectId], queryFn: ({ signal }) => candidateContracts(signal) })
  const candidates = useQuery({ queryKey: ['sports-candidates', projectId], queryFn: ({ signal }) => sportsCandidates(signal) })
  const refresh = () => { void cache.invalidateQueries({ queryKey: ['sports-candidates', projectId] }) }
  const create = useMutation({
    mutationFn: () => createSportsCandidate({ goal, endpoint_ids: selected, version_task_id: versionTaskId, idempotency_key: requestKey }),
    onSuccess: () => { refresh(); setRequestKey(crypto.randomUUID()) },
  })
  return <Card><CardHeader><CardTitle>测试设计候选与内容审核</CardTitle></CardHeader><CardContent className="space-y-3">
    <p>选择本项目接口资料，生成并保存文字建议。待确认问题由人补齐，审核后再准备可执行资产及套件；不会自动运行。</p>
    {canExecute && <>
      <label className="block">测试目标<textarea aria-label="测试目标" className="block w-full rounded border p-2"
        value={goal} maxLength={2000} disabled={create.isPending} onChange={(e) => { setGoal(e.target.value); setRequestKey(crypto.randomUUID()) }} /></label>
      <details><summary>选择接口资料（最多30个）</summary><div className="max-h-64 space-y-2 overflow-auto">
        {contracts.data?.map((s) => <label className="flex gap-2" key={s.id}><input type="checkbox" checked={selected.includes(s.id)}
          disabled={create.isPending || (!selected.includes(s.id) && selected.length >= 30)} onChange={(e) => {
            setSelected(e.target.checked ? [...selected, s.id] : selected.filter((id) => id !== s.id)); setRequestKey(crypto.randomUUID())
          }} />#{s.id} {s.method} {s.path} · {s.summary}</label>)}
      </div></details>
      {contracts.data?.length === 0 && <p>当前项目没有可用接口资料，请先导入体育接口契约。</p>}
      <Button disabled={!goal.trim() || !selected.length || create.isPending} onClick={() => create.mutate()}>
        {create.isPending ? '正在生成并保存…' : '生成并保存候选'}</Button>
    </>}
    {(contracts.error || candidates.error || create.error) && <p role="alert">候选操作未完成：{(create.error ?? candidates.error ?? contracts.error)?.message}</p>}
    {create.isSuccess && <p role="status">候选已保存，等待内容审核；未创建测试运行。</p>}
    {candidates.data?.filter((c) => c.project_id === projectId).map((item) =>
      <CandidateCard key={`${item.id}-${item.status}`} item={item} canManage={canManage} onReviewed={refresh} />)}
    {candidates.data?.length === 0 && <p>尚无已保存候选。</p>}
    <p className="text-sm text-muted-foreground">显示最近20份候选；原建议与审核记录保留。请勿填写密码或Token。</p>
    <SportsCandidateBindings projectId={projectId} versionTaskId={versionTaskId} candidates={candidates.data ?? []}
      suites={suites} canManage={canManage} canExecute={canExecute} onSession={onSession} />
  </CardContent></Card>
}
