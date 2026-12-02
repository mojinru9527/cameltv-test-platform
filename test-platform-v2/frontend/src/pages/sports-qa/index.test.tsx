import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { useAuthStore } from '@/stores/auth'
import SportsQaPage from './index'

const mocks = vi.hoisted(() => ({
  sportsStatus: vi.fn(), sportsSuites: vi.fn(), sportsSessions: vi.fn(), sportsReport: vi.fn(),
  approveSportsSuite: vi.fn(), cancelSportsSession: vi.fn(), importSportsSuite: vi.fn(),
  launchSportsSuite: vi.fn(), sportsPreflight: vi.fn(),
}))
vi.mock('@/api/sportsQa', () => mocks)
vi.mock('sonner', () => ({ toast: { error: vi.fn() } }))

function mount() {
  const cache = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={cache}><MemoryRouter><SportsQaPage /></MemoryRouter></QueryClientProvider>)
}

beforeEach(() => {
  vi.clearAllMocks()
  useAuthStore.setState({ currentProjectId: 1, permissions: ['mission:list', 'mission:execute', 'execution:manage'] })
  mocks.sportsStatus.mockResolvedValue({ enabled: true })
  mocks.sportsSessions.mockResolvedValue([])
  mocks.sportsSuites.mockResolvedValue([{ id: 'suite-1', name: '体育基线', checksum: 'a'.repeat(64), approved_by: null, expires_at: null, environment_id: 1,
    definition: { cases: [{ case_id: 'S01', title: '赛事列表', platform: 'api', source_ref: 'REQ-SPORTS' }] } }])
  mocks.approveSportsSuite.mockResolvedValue({})
})

describe('体育专项入口', () => {
  it('未启用的项目不能导入或执行体育套件', async () => {
    mocks.sportsStatus.mockResolvedValue({ enabled: false })
    mount()
    await screen.findByText(/当前项目未启用/)
    expect(mocks.sportsSuites).not.toHaveBeenCalled()
    expect(screen.queryByText('开始体育冒烟')).toBeNull()
  })

  it('批准前要求明确审核，且未批准套件不能运行', async () => {
    mount()
    await screen.findByRole('option', { name: '体育基线' })
    fireEvent.change(screen.getByRole('combobox'), { target: { value: 'suite-1' } })
    const approve = screen.getByRole('button', { name: '批准套件' }) as HTMLButtonElement
    expect(approve.disabled).toBe(true)
    expect((screen.getByRole('button', { name: '开始体育冒烟' }) as HTMLButtonElement).disabled).toBe(true)
    fireEvent.click(screen.getByRole('checkbox'))
    fireEvent.click(approve)
    await waitFor(() => expect(mocks.approveSportsSuite).toHaveBeenCalledOnce())
    expect(mocks.launchSportsSuite).not.toHaveBeenCalled()
  })

  it('只读角色不能批准或启动运行', async () => {
    useAuthStore.setState({ permissions: ['mission:list'] })
    mount()
    await screen.findByRole('option', { name: '体育基线' })
    fireEvent.change(screen.getByRole('combobox'), { target: { value: 'suite-1' } })
    expect(screen.queryByRole('button', { name: '批准套件' })).toBeNull()
    expect(screen.queryByRole('button', { name: '开始体育冒烟' })).toBeNull()
  })
})
