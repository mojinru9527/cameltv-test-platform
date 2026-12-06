import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import Panel from './environment-check'

const api = vi.hoisted(() => ({ checkSportsEnvironment: vi.fn() }))
vi.mock('@/api/sportsQa', () => api)
const blocked = {
  project_id: 1, suite_id: 'suite', environment_id: 1, checked_at: '2026-12-06T12:00:00Z', status: 'BLOCKED',
  headline: '当前网关未见目录对应的业务路由，请先核对网关配置',
  checks: [{ key: 'league', label: '联赛目录', url: 'https://test.example/catalog', status: 'BLOCKED',
    http_status: 200, business_status: 404, record_count: null, message: 'HTTP正常返回，但业务报告未找到接口' }],
  gateway: { status: 'OBSERVED', route_count: 2, catalog_routes_absent: true, message: '已读取当前路由列表' },
  scope_note: '仅核对目录，不代表页面或套件通过', redis_note: '无法据此确认具体Redis key', issues: [],
}
function mount(canExecute = true) {
  return render(<QueryClientProvider client={new QueryClient()}>
    <Panel suiteId="suite" projectId={1} canExecute={canExecute} />
  </QueryClientProvider>)
}
beforeEach(() => { vi.resetAllMocks(); api.checkSportsEnvironment.mockResolvedValue(blocked) })

describe('体育环境诊断', () => {
  it('只在手动点击时诊断，并区分HTTP与业务状态', async () => {
    mount()
    expect(api.checkSportsEnvironment).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: '诊断测试环境' }))
    expect(await screen.findByText('环境阻塞')).toBeTruthy()
    expect(screen.getByText(/HTTP：200 · 业务状态：404/)).toBeTruthy()
    expect(screen.getByText(/已观察路由 2 条/)).toBeTruthy()
    expect(screen.getByText(blocked.redis_note)).toBeTruthy()
    expect(api.checkSportsEnvironment).toHaveBeenCalledWith('suite')
  })
  it('目录可用也不显示套件通过或自动启动', async () => {
    api.checkSportsEnvironment.mockResolvedValue({ ...blocked, status: 'READY', headline: '三个目录可用' })
    mount(); fireEvent.click(screen.getByRole('button', { name: '诊断测试环境' }))
    expect(await screen.findByText('目录可用')).toBeTruthy()
    expect(screen.getByText(blocked.scope_note)).toBeTruthy()
    expect(screen.queryByRole('button', { name: /运行|批准|启动/ })).toBeNull()
  })
  it('只读账号不能发起诊断', () => {
    mount(false)
    const button = screen.getByRole('button', { name: '诊断测试环境' }) as HTMLButtonElement
    expect(button.disabled).toBe(true)
    fireEvent.click(button)
    expect(api.checkSportsEnvironment).not.toHaveBeenCalled()
  })
  it('请求失败清楚显示未完成', async () => {
    api.checkSportsEnvironment.mockRejectedValue(new Error('当前项目未启用'))
    mount(); fireEvent.click(screen.getByRole('button', { name: '诊断测试环境' }))
    expect(await screen.findByRole('alert')).toHaveProperty('textContent', '诊断未完成：当前项目未启用')
  })
  it('不展示另一个套件或项目的结果', async () => {
    api.checkSportsEnvironment.mockResolvedValue({ ...blocked, suite_id: 'other', project_id: 2 })
    mount(); fireEvent.click(screen.getByRole('button', { name: '诊断测试环境' }))
    await vi.waitFor(() => expect(api.checkSportsEnvironment).toHaveBeenCalledOnce())
    expect(screen.queryByText('环境阻塞')).toBeNull()
  })
})
