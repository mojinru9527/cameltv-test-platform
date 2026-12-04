import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router'
import Panel from './recurring'
const api = vi.hoisted(() => ({ listRecurring: vi.fn(), createRecurring: vi.fn(), reviewRecurring: vi.fn(), approveRecurring: vi.fn(), controlRecurring: vi.fn(), triggerRecurring: vi.fn() }))
vi.mock('@/api/sportsRecurring', () => api)
const config = { name: '周期测试', suite_id: 'suite', version_task_id: 1, start_at: '2026-12-04T09:00:00+08:00', end_at: '2026-12-05T09:00:00+08:00', interval_minutes: 60, max_runs: 3, budget_seconds: 900 }
const row = { id: 'template', suite_id: 'suite', checksum: 'a'.repeat(64), state: 'DRAFT', config, approved_by: null, approved_until: null, next_at: config.start_at, dispatcher_enabled: true, slots: [], reason: '' }
function mount(canManage = true, canExecute = true) {
 const suite = { id: 'suite', name: '体育', checksum: 'a'.repeat(64), approved_by: 1, expires_at: config.end_at, environment_id: 1, definition: { cases: [] } }
 return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><Panel suite={suite} projectId={1} versionTaskId={1} canManage={canManage} canExecute={canExecute} /></MemoryRouter></QueryClientProvider>)
}
beforeEach(() => { vi.resetAllMocks(); api.listRecurring.mockResolvedValue([row]); api.reviewRecurring.mockResolvedValue({ snapshot: { assets: 'verified' }, scope_checksum: 'b'.repeat(64) }); api.createRecurring.mockResolvedValue(row) })
describe('周期主流程授权与操作', () => {
 it('保存仅创建草稿，不能自动批准、启用或执行', async () => {
  mount(); fireEvent.click(screen.getByRole('button', { name: '保存周期回归草稿' }))
  await screen.findByText('草稿已保存，尚未授权或启动。')
  expect(api.createRecurring).toHaveBeenCalledWith(expect.objectContaining({ interval_minutes: 60, max_runs: 3, budget_seconds: 900, suite_id: 'suite', start_at: expect.stringContaining('+08:00') }))
  expect(api.approveRecurring).not.toHaveBeenCalled(); expect(api.controlRecurring).not.toHaveBeenCalled(); expect(api.triggerRecurring).not.toHaveBeenCalled()
 })
 it('先查看范围再明确勾选批准，批准不自动启用', async () => {
  mount(); fireEvent.click(await screen.findByRole('button', { name: '查看持续授权范围' }))
  const approve = await screen.findByRole('button', { name: '批准持续授权' }) as HTMLButtonElement
  expect(approve.disabled).toBe(true)
  fireEvent.click(screen.getByRole('checkbox')); fireEvent.click(approve)
  await screen.findByText('持续授权已批准，仍处于暂停状态；启用后才自动派发。')
  expect(api.approveRecurring).toHaveBeenCalledWith(row, expect.objectContaining({ scope_checksum: 'b'.repeat(64) }))
  expect(api.controlRecurring).not.toHaveBeenCalled()
 })
 it('暂停只暂停后续，不声称取消当前运行', async () => {
  mount(); fireEvent.click(await screen.findByRole('button', { name: '暂停后续派发' }))
  await screen.findByText('已暂停后续派发，当前运行仍继续；可在运行报告单独取消。')
  expect(api.controlRecurring).toHaveBeenCalledWith('template', 'pause')
 })
 it('只读用户不能创建批准或操作', async () => {
  mount(false, false); await screen.findByText('周期测试')
  expect(screen.queryByRole('button')).toBeNull()
 })
 it('服务端拒绝操作时给出可见原因', async () => {
  api.controlRecurring.mockRejectedValue(new Error('授权已过期')); mount()
  fireEvent.click(await screen.findByRole('button', { name: '启用周期回归' }))
  await screen.findByText('操作失败：授权已过期')
 })
})
