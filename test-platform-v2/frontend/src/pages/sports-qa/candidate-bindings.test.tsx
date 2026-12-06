import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { SportsSuite } from '@/api/sportsQa'
import type { SportsCandidate } from '@/api/sportsCandidates'
import type { SportsBinding } from '@/api/sportsBindings'
import Panel from './candidate-bindings'

const api = vi.hoisted(() => ({ createSportsBinding: vi.fn(), launchSportsBinding: vi.fn(), sportsBindings: vi.fn(), sportsBindingDetail: vi.fn() }))
vi.mock('@/api/sportsBindings', () => api)
const candidate: SportsCandidate = {
  id: 'c1', project_id: 1, version_task_id: 1, status: 'REVIEWED', checksum: 'a'.repeat(64), review_checksum: 'b'.repeat(64),
  payload: { goal: '已审核赛事候选', source_checksum: 's', sources: [], cases: [
    { endpoint_id: 1, title: '赛事预期', expected: '接口返回已确认字段', source_ref: 'ref', questions: [] },
  ] }, review: null, reviewed_by: 1, reviewed_at: '2026-12-06T10:00:00Z', execution_note: '内容审核独立',
}
const suite: SportsSuite = { id: 'suite', name: '已存在的执行套件', checksum: 'd'.repeat(64), approved_by: 1,
  expires_at: '2050-01-01T00:00:00Z', environment_id: 1, definition: { cases: [
    { case_id: 'S01', title: '列表', platform: 'api', source_ref: 'ref' },
    { case_id: 'S02', title: '详情', platform: 'api', source_ref: 'ref2' },
  ] } }
const binding: SportsBinding = { id: 'binding1', project_id: 1, candidate_id: 'c1', suite_id: 'suite', version_task_id: 1,
  checksum: 'e'.repeat(64), payload: { cases: candidate.payload.cases, mappings: [{ candidate_index: 1, suite_case_id: 'S01' }],
    suite_checksum: suite.checksum, note: '已人工核对实际断言映射关系' }, execution_note: '关联不批准运行。',
  runs: [{ session_id: 'session1', run_id: 'run1', status: 'PASSED', version_task_id: 1 }] }
const onSession = vi.fn()
function mount(canManage = true, canExecute = true, selectedSuite = suite, items = [candidate]) {
  const cache = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })
  return render(<QueryClientProvider client={cache}><Panel projectId={1} versionTaskId={1} candidates={items}
    suites={[selectedSuite]} canManage={canManage} canExecute={canExecute} onSession={onSession} /></QueryClientProvider>)
}
async function openForm() {
  fireEvent.change(screen.getByLabelText('已审核候选'), { target: { value: 'c1' } })
  fireEvent.change(screen.getByLabelText('执行套件'), { target: { value: 'suite' } })
  await screen.findByLabelText('关联依据')
}
function confirm() {
  fireEvent.change(screen.getByLabelText('关联依据'), { target: { value: '已逐条核对候选预期和现有用例断言' } })
  fireEvent.click(screen.getByRole('checkbox', { name: /我已逐条核对/ }))
}
beforeEach(() => {
  vi.clearAllMocks()
  api.sportsBindings.mockResolvedValue([])
  api.sportsBindingDetail.mockResolvedValue(binding)
  api.createSportsBinding.mockResolvedValue(binding)
  api.launchSportsBinding.mockResolvedValue({ session_id: 'session-new' })
})
afterEach(cleanup)

describe('候选执行关联', () => {
  it('明确映射和人工确认后才保存，并冻结审核、套件及版本指纹', async () => {
    mount(); await openForm()
    expect((screen.getByRole('button', { name: '保存执行关联' }) as HTMLButtonElement).disabled).toBe(true)
    fireEvent.change(screen.getByLabelText('候选1对应执行用例'), { target: { value: 'S01' } }); confirm()
    fireEvent.click(screen.getByRole('button', { name: '保存执行关联' }))
    await waitFor(() => expect(api.createSportsBinding).toHaveBeenCalledWith(expect.objectContaining({
      candidate_id: 'c1', suite_id: 'suite', version_task_id: 1, expected_review_checksum: candidate.review_checksum,
      expected_candidate_checksum: candidate.checksum, expected_suite_checksum: suite.checksum,
      mappings: [{ candidate_index: 1, suite_case_id: 'S01' }], confirmed: true,
    })))
    expect(api.launchSportsBinding).not.toHaveBeenCalled()
  })
  it('不允许两个候选重复映射到同一用例', async () => {
    mount(true, true, suite, [{ ...candidate, payload: { ...candidate.payload, cases: [...candidate.payload.cases, ...candidate.payload.cases] } }])
    await openForm()
    for (const i of [1, 2]) fireEvent.change(screen.getByLabelText(`候选${i}对应执行用例`), { target: { value: 'S01' } })
    confirm()
    expect((screen.getByRole('button', { name: '保存执行关联' }) as HTMLButtonElement).disabled).toBe(true)
    fireEvent.change(screen.getByLabelText('候选2对应执行用例'), { target: { value: 'S02' } })
    fireEvent.click(screen.getByRole('checkbox', { name: /我已逐条核对/ }))
    expect((screen.getByRole('button', { name: '保存执行关联' }) as HTMLButtonElement).disabled).toBe(false)
  })
  it('未审核候选不提供执行关联选项', async () => {
    mount(true, true, suite, [{ ...candidate, status: 'DRAFT' }])
    expect(screen.queryByRole('option', { name: /已审核赛事候选/ })).toBeNull()
    expect(screen.queryByRole('button', { name: '保存执行关联' })).toBeNull()
  })
  it('只读人员可以查看真实运行但不显示关联或启动动作', async () => {
    api.sportsBindings.mockResolvedValue([binding]); mount(false, false)
    fireEvent.click(await screen.findByRole('button', { name: /关联 binding1/ }))
    fireEvent.click(await screen.findByRole('button', { name: /查看报告 session1/ }))
    expect(onSession).toHaveBeenCalledWith('session1')
    expect(screen.queryByRole('button', { name: '按此关联启动测试' })).toBeNull()
    expect(api.launchSportsBinding).not.toHaveBeenCalled()
  })
  it('启动使用固定关联，完成后定位到实际Session报告', async () => {
    api.sportsBindings.mockResolvedValue([binding]); mount(false, true)
    fireEvent.click(await screen.findByRole('button', { name: /关联 binding1/ }))
    fireEvent.click(await screen.findByRole('button', { name: '按此关联启动测试' }))
    await waitFor(() => expect(onSession).toHaveBeenCalledWith('session-new'))
    expect(api.launchSportsBinding).toHaveBeenCalledWith('binding1', expect.any(String))
  })
  it('保存关联不能绕过套件未批准或指纹变化', async () => {
    api.sportsBindings.mockResolvedValue([binding]); mount(false, true, { ...suite, checksum: 'changed', approved_by: null })
    fireEvent.click(await screen.findByRole('button', { name: /关联 binding1/ }))
    const button = await screen.findByRole('button', { name: '按此关联启动测试' }) as HTMLButtonElement
    expect(button.disabled).toBe(true)
    expect(screen.getByText(/套件未批准、已到期或指纹变化/)).toBeTruthy()
  })
  it('请求被拒绝时显示原因，不捏造运行结果', async () => {
    api.sportsBindings.mockResolvedValue([binding]); api.launchSportsBinding.mockRejectedValue(new Error('候选资料已变化'))
    mount(false, true); fireEvent.click(await screen.findByRole('button', { name: /关联 binding1/ }))
    fireEvent.click(await screen.findByRole('button', { name: '按此关联启动测试' }))
    expect(await screen.findByRole('alert')).toHaveProperty('textContent', '关联操作未完成：候选资料已变化')
    expect(onSession).not.toHaveBeenCalled()
  })
  it('不展示另一个项目的关联详情', async () => {
    api.sportsBindings.mockResolvedValue([binding]); api.sportsBindingDetail.mockResolvedValue({ ...binding, project_id: 2 })
    mount(false, false); fireEvent.click(await screen.findByRole('button', { name: /关联 binding1/ }))
    await waitFor(() => expect(api.sportsBindingDetail).toHaveBeenCalled())
    expect(screen.queryByText('关联不批准运行。')).toBeNull()
  })
})
