import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { SportsCandidate } from '@/api/sportsCandidates'
import Panel from './candidates'

const api = vi.hoisted(() => ({ candidateContracts: vi.fn(), sportsCandidates: vi.fn(), createSportsCandidate: vi.fn(), reviewSportsCandidate: vi.fn() }))
vi.mock('@/api/sportsCandidates', () => api)
vi.mock('./candidate-bindings', () => ({ default: () => null }))
const candidate: SportsCandidate = {
  id: 'candidate-1', project_id: 1, version_task_id: 1, checksum: 'a'.repeat(64), status: 'DRAFT',
  payload: { goal: '主流程候选', source_checksum: 'b'.repeat(64), sources: [], cases: [
    { endpoint_id: 1, title: '赛事列表', expected: '', source_ref: 'api_endpoint:1:batch:0', questions: ['请确认列表字段'] },
  ] },
  review: null, reviewed_by: null, reviewed_at: null,
  execution_note: '内容审核不批准套件、不创建运行。',
}
function mount(canExecute = true, canManage = true, projectId = 1) {
  const cache = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })
  return render(<QueryClientProvider client={cache}><Panel projectId={projectId} versionTaskId={1} canExecute={canExecute} canManage={canManage} /></QueryClientProvider>)
}
beforeEach(() => {
  vi.clearAllMocks()
  api.candidateContracts.mockResolvedValue([{ id: 1, method: 'GET', path: '/matches', summary: '赛事接口' }])
  api.sportsCandidates.mockResolvedValue([])
  api.createSportsCandidate.mockResolvedValue(candidate)
  api.reviewSportsCandidate.mockResolvedValue({ ...candidate, status: 'REVIEWED' })
})
afterEach(cleanup)

describe('体育候选与内容审核', () => {
  it('生成前需要目标和资料，并关联版本任务；挂载不调用模型', async () => {
    mount()
    await screen.findByText('尚无已保存候选。')
    expect(api.createSportsCandidate).not.toHaveBeenCalled()
    fireEvent.change(screen.getByLabelText('测试目标'), { target: { value: '核对赛事主流程' } })
    fireEvent.click(screen.getByText('选择接口资料（最多30个）'))
    fireEvent.click(screen.getByRole('checkbox', { name: /赛事接口/ }))
    fireEvent.click(screen.getByRole('button', { name: '生成并保存候选' }))
    expect(await screen.findByRole('status')).toHaveProperty('textContent', '候选已保存，等待内容审核；未创建测试运行。')
    expect(api.createSportsCandidate).toHaveBeenCalledWith(expect.objectContaining({ goal: '核对赛事主流程', endpoint_ids: [1], version_task_id: 1 }))
    expect(screen.queryByRole('button', { name: /开始|运行套件|批准套件/ })).toBeNull()
  })
  it('审核需要明确预期、问题确认及审核说明，保留原始建议', async () => {
    api.sportsCandidates.mockResolvedValue([candidate])
    mount()
    await screen.findByText('待内容审核')
    const button = screen.getByRole('button', { name: '确认候选内容' }) as HTMLButtonElement
    expect(button.disabled).toBe(true)
    fireEvent.change(screen.getByLabelText('业务预期 1'), { target: { value: '按来源契约返回赛事列表字段' } })
    fireEvent.change(screen.getByLabelText('审核说明'), { target: { value: '已人工核对接口契约和列表业务字段' } })
    fireEvent.click(screen.getByRole('checkbox', { name: /我已核对原始资料/ }))
    expect(button.disabled).toBe(true)
    fireEvent.click(screen.getByRole('checkbox', { name: /已补齐第1项预期/ }))
    fireEvent.click(button)
    await waitFor(() => expect(api.reviewSportsCandidate).toHaveBeenCalledWith('candidate-1', expect.objectContaining({
      expected_checksum: candidate.checksum, decision: 'REVIEWED', confirmed: true,
      cases: [expect.objectContaining({ expected: '按来源契约返回赛事列表字段', questions: [] })],
    })))
    expect(candidate.payload.cases[0].questions).toEqual(['请确认列表字段'])
  })
  it('只读人员不显示生成和审核动作', async () => {
    api.sportsCandidates.mockResolvedValue([candidate]); mount(false, false)
    await screen.findByText('待内容审核')
    expect(screen.queryByRole('button')).toBeNull()
    expect((screen.getByLabelText('业务预期 1') as HTMLTextAreaElement).disabled).toBe(true)
  })
  it('拒绝保留理由且不要求猜测缺失预期', async () => {
    api.sportsCandidates.mockResolvedValue([candidate]); mount()
    await screen.findByText('待内容审核')
    fireEvent.change(screen.getByLabelText('审核说明'), { target: { value: '资料不充分请重新补齐后生成候选' } })
    fireEvent.click(screen.getByRole('checkbox', { name: /我已核对原始资料/ }))
    fireEvent.click(screen.getByRole('button', { name: '拒绝候选' }))
    await waitFor(() => expect(api.reviewSportsCandidate).toHaveBeenCalledWith('candidate-1', expect.objectContaining({ decision: 'REJECTED', cases: null })))
  })
  it('模型不可用时清楚显示失败并允许使用原请求标识重试', async () => {
    api.createSportsCandidate.mockRejectedValue(new Error('项目模型暂不可用')); mount()
    fireEvent.change(screen.getByLabelText('测试目标'), { target: { value: '检查赛事' } })
    fireEvent.click(screen.getByText('选择接口资料（最多30个）'))
    fireEvent.click(await screen.findByRole('checkbox', { name: /赛事接口/ }))
    fireEvent.click(screen.getByRole('button', { name: '生成并保存候选' }))
    expect(await screen.findByRole('alert')).toHaveProperty('textContent', '候选操作未完成：项目模型暂不可用')
    fireEvent.click(screen.getByRole('button', { name: '生成并保存候选' }))
    await waitFor(() => expect(api.createSportsCandidate).toHaveBeenCalledTimes(2))
    expect(api.createSportsCandidate.mock.calls[0][0].idempotency_key).toBe(api.createSportsCandidate.mock.calls[1][0].idempotency_key)
  })
  it('候选指纹变化或审核失败不显示成功', async () => {
    api.sportsCandidates.mockResolvedValue([candidate]); api.reviewSportsCandidate.mockRejectedValue(new Error('接口资料已变化')); mount()
    await screen.findByText('待内容审核')
    fireEvent.change(screen.getByLabelText('审核说明'), { target: { value: '人工复核后拒绝当前这份设计建议' } })
    fireEvent.click(screen.getByRole('checkbox', { name: /我已核对原始资料/ }))
    fireEvent.click(screen.getByRole('button', { name: '拒绝候选' }))
    expect(await screen.findByRole('alert')).toHaveProperty('textContent', '审核未完成：接口资料已变化')
  })
  it('不显示其他项目返回的候选', async () => {
    api.sportsCandidates.mockResolvedValue([{ ...candidate, project_id: 2 }]); mount()
    await waitFor(() => expect(api.sportsCandidates).toHaveBeenCalled())
    expect(screen.queryByText('主流程候选')).toBeNull()
  })
})
