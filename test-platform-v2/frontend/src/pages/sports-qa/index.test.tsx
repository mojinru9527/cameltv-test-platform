import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { Link, MemoryRouter } from 'react-router'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { useAuthStore } from '@/stores/auth'
import SportsQaPage from './index'

const mocks = vi.hoisted(() => ({
  sportsStatus: vi.fn(), sportsSuites: vi.fn(), sportsSessions: vi.fn(), sportsReport: vi.fn(),
  approveSportsSuite: vi.fn(), cancelSportsSession: vi.fn(), importSportsSuite: vi.fn(),
  launchSportsSuite: vi.fn(), sportsPreflight: vi.fn(), releaseSportsResources: vi.fn(),
  checkSportsEnvironment: vi.fn(),
}))
vi.mock('@/api/sportsQa', () => mocks)
vi.mock('./recurring', () => ({ default: () => null }))
vi.mock('./candidates', () => ({ default: () => null }))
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
  it('候选映射结果和完整套件结论分别展示，保留首轮失败和证据数', async () => {
    mocks.sportsSessions.mockResolvedValue([{ session_id: 'session-bound', status: 'COMPLETED' }])
    mocks.sportsReport.mockResolvedValue({ terminal: true, status: 'COMPLETED', outcome: 'FAIL', run_id: 'run-bound',
      passed: 1, first_passed: 0, total: 2, preflight: {}, consistency: [], defect_drafts: [], cases: [],
      candidate_trace: { status: 'PASS', candidate_id: 'candidate', binding_id: 'binding', version_task_id: 1,
        reason: '仅汇总人工映射用例的实际结果', cases: [{ candidate_index: 1, title: '赛事候选', expected: '已确认预期',
          suite_case_id: 'S01', outcome: 'PASS', first_outcome: 'FAIL', artifact_ids: ['request', 'response'] }] },
    })
    mount(); fireEvent.click(await screen.findByRole('button', { name: /session-.*执行结束/ }))
    expect(await screen.findByText('候选关联结果：通过')).toBeTruthy()
    expect(screen.getByText(/候选1 赛事候选 → S01：通过 · 首轮失败 · 证据2份/)).toBeTruthy()
    expect(screen.getByText('失败', { selector: 'strong' })).toBeTruthy()
  })
  it('按业务名称展示赛季上下文的预期与实际', async () => {
    mocks.sportsSessions.mockResolvedValue([{ session_id: 'session-context', status: 'COMPLETED' }])
    mocks.sportsReport.mockResolvedValue({ terminal: true, status: 'COMPLETED', outcome: 'FAIL', run_id: 'run-context',
      passed: 0, first_passed: 0, total: 1, preflight: {}, consistency: [], defect_drafts: [],
      cases: [{ case_id: 'B05', title: '赛季上下文', outcome: 'FAIL', reasons: [], artifact_ids: [], diagnostic: {
        code: 'CONTEXT_ENTITY_MISMATCH', message: '赛季身份不符', target_url: 'https://test.example/season',
        public_selection: { mode: 'season_context', status: 'SELECTED', candidate_rows: 12, entity: { id: 'league-1' } },
        public_comparison: { identity: { expected: 'league-1', actual: 'league-1' }, fields: {
          season_ids: { expected: ['season-current', 'season-previous'], actual: ['season-current', 'wrong-season'] },
        } },
      } }] })
    mount()
    fireEvent.click(await screen.findByRole('button', { name: /session-.*执行结束/ }))
    expect(await screen.findByText(/本轮自动选数：联赛赛季/)).toBeTruthy()
    expect(screen.getByText(/本轮赛季：预期.*season-previous.*实际.*wrong-season/)).toBeTruthy()
  })
  it('展示本轮自动选数和同ID内容差异，长正文仅展示预览', async () => {
    mocks.sportsSessions.mockResolvedValue([{ session_id: 'session-public', status: 'COMPLETED' }])
    mocks.sportsReport.mockResolvedValue({ terminal: true, status: 'COMPLETED', outcome: 'FAIL', run_id: 'run-public',
      passed: 0, first_passed: 0, total: 1, preflight: {}, consistency: [], defect_drafts: [],
      cases: [{ case_id: 'B04', title: 'FAQ核对', outcome: 'FAIL', reasons: [], artifact_ids: [], diagnostic: {
        code: 'PUBLIC_ENTITY_MISMATCH', message: '本轮详情与列表不同', target_url: 'https://test.example/faq',
        public_selection: { mode: 'public_faq', status: 'SELECTED', candidate_rows: 3, entity: { id: 'faq-today' } },
        public_comparison: { identity: { expected: 'faq-today', actual: 'faq-other' }, fields: {
          en_title: { expected: 'How to watch', actual: 'Changed article' },
          en_content: { expected: 'A'.repeat(300), actual: 'B'.repeat(300) },
        } },
      } }] })
    mount()
    fireEvent.click(await screen.findByRole('button', { name: /session-.*执行结束/ }))
    expect(await screen.findByText(/本轮自动选数：FAQ · 候选 3 条 · 选定 ID faq-today/)).toBeTruthy()
    expect(screen.getByText(/预期 ID faq-today；实际 ID faq-other/)).toBeTruthy()
    expect(screen.getByText(/英文标题：预期 How to watch；实际 Changed article/)).toBeTruthy()
    expect(screen.getByText(/长内容在此显示前160字/)).toBeTruthy()
    expect(screen.queryByText('A'.repeat(300), { exact: false })).toBeNull()
  })
  it('区分搜索结果、运营账号访问和只读同步观察，不把采样耗时称为传播延迟', async () => {
    mocks.sportsSessions.mockResolvedValue([{ session_id: 'session-1', status: 'COMPLETED' }])
    mocks.sportsReport.mockResolvedValue({ terminal: true, status: 'COMPLETED', outcome: 'PASS', run_id: 'run-1',
      passed: 1, first_passed: 1, total: 1, preflight: {}, consistency: [], defect_drafts: [],
      cases: [{ case_id: 'S14', title: '同步观察', outcome: 'PASS', reasons: [], artifact_ids: [], diagnostic: {
        code: '', message: '', target_url: '', page_url: '', account_scope: '运营账号访问，不验证只读角色',
        search_results: [{ category: 'team', title: 'Liverpool', entity_id: 'team-1' }],
        sync_observations: [{ status: 'CONSISTENT', samples: [{}, {}], first_match_seconds: 0.25,
          propagation_note: '没有源变更，不宣称真实传播延迟' }],
      } }] })
    mount()
    fireEvent.click(await screen.findByRole('button', { name: /session-.*执行结束/ }))
    await screen.findByText(/搜索结果：team · Liverpool/)
    expect(screen.getByText('运营账号访问，不验证只读角色')).toBeTruthy()
    expect(screen.getByText(/2 次采样 · 首次一致耗时 0.25 秒/)).toBeTruthy()
    expect(screen.getByText('没有源变更，不宣称真实传播延迟')).toBeTruthy()
  })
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

  it('批准后显示成功和真实审批状态，不沿用名称中的待审核', async () => {
    const suite = { id: 'suite-1', name: '体育基线（待审核）', checksum: 'a'.repeat(64), approved_by: null,
      expires_at: null, environment_id: 1, definition: { cases: [] } }
    const approved = { ...suite, approved_by: 1, expires_at: new Date(Date.now() + 86400000).toISOString() }
    mocks.sportsSuites.mockResolvedValueOnce([suite]).mockResolvedValue([approved])
    mocks.approveSportsSuite.mockResolvedValue(approved)
    mount()
    await screen.findByRole('option', { name: '体育基线' })
    fireEvent.change(screen.getByRole('combobox'), { target: { value: 'suite-1' } })
    fireEvent.click(screen.getByRole('checkbox'))
    fireEvent.click(screen.getByRole('button', { name: '批准套件' }))
    await screen.findByText(/套件已批准，授权有效期为 24 小时/)
    expect(screen.getByText('已批准')).toBeTruthy()
    expect((screen.getByRole('button', { name: '开始体育冒烟' }) as HTMLButtonElement).disabled).toBe(false)
    expect(mocks.launchSportsSuite).not.toHaveBeenCalled()
  })

  it('运行失败时显示具体拦截原因与页面地址', async () => {
    mocks.sportsSessions.mockResolvedValue([{ session_id: 'session-1', status: 'COMPLETED' }])
    mocks.sportsReport.mockResolvedValue({ terminal: true, status: 'COMPLETED', outcome: 'FAIL', run_id: 'run-1',
      passed: 0, first_passed: 0, total: 1, preflight: {}, consistency: [], defect_drafts: [],
      cases: [{ case_id: 'P04', title: '首页', outcome: 'FAIL', reasons: [], artifact_ids: [], failure_category: 'Environment',
        diagnostic: { code: 'METHOD_NOT_ALLOWED', message: '不允许的 HTTP 方法: CONNECT', target_url: 'https://test.example/', page_url: 'chrome-error://chromewebdata/' } }] })
    mount()
    fireEvent.click(await screen.findByRole('button', { name: /session-.*执行结束/ }))
    await screen.findByText(/错误原因：不允许的 HTTP 方法: CONNECT/)
    expect(screen.getByText(/实际页面：chrome-error/)).toBeTruthy()
  })

  it('同路由切换套件链接会清除旧套件与旧审核勾选', async () => {
    const common = { checksum: 'a'.repeat(64), approved_by: null, expires_at: null, environment_id: 1,
      definition: { cases: [] } }
    mocks.sportsSuites.mockResolvedValue([{ ...common, id: 'suite-1', name: '原7条' }, { ...common, id: 'suite-2', name: '新15条' }])
    const cache = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(<QueryClientProvider client={cache}><MemoryRouter initialEntries={['/sports-qa?suiteId=suite-1']}>
      <SportsQaPage /><Link to="/sports-qa?suiteId=suite-2">打开修订套件</Link>
    </MemoryRouter></QueryClientProvider>)
    await screen.findByRole('option', { name: '原7条' })
    fireEvent.click(screen.getByRole('checkbox'))
    fireEvent.click(screen.getByRole('link', { name: '打开修订套件' }))
    await waitFor(() => expect((screen.getByRole('combobox') as HTMLSelectElement).value).toBe('suite-2'))
    expect((screen.getByRole('checkbox') as HTMLInputElement).checked).toBe(false)
    expect(mocks.approveSportsSuite).not.toHaveBeenCalled()
  })
  it('展示自动选赛规则和本轮选定赛事，未选择时保留明确原因', async () => {
    mocks.sportsSuites.mockResolvedValue([{ id: 'suite-1', name: '自动选赛', checksum: 'a'.repeat(64),
      approved_by: 1, expires_at: new Date(Date.now() + 86400000).toISOString(), environment_id: 1,
      definition: { cases: [], match_selection: { mode: 'live_football', max_age_seconds: 1800 } } }])
    mocks.sportsSessions.mockResolvedValue([{ session_id: 'session-1', status: 'COMPLETED' }])
    mocks.sportsReport.mockResolvedValue({ terminal: true, status: 'COMPLETED', outcome: 'BLOCKED', run_id: 'run-1',
      passed: 0, first_passed: 0, total: 15, preflight: {}, consistency: [], defect_drafts: [], cases: [],
      match_selection: { status: 'NO_LIVE_MATCH', message: '当前没有合适的进行中赛事；其他检查继续。',
        match: null, selected_at: new Date().toISOString(), expires_at: new Date(Date.now()+1800000).toISOString() } })
    mount()
    await screen.findByRole('option', { name: '自动选赛' })
    fireEvent.change(screen.getByRole('combobox'), { target: { value: 'suite-1' } })
    expect(screen.getByText(/每轮自动选择进行中的足球赛事/)).toBeTruthy()
    fireEvent.click(await screen.findByRole('button', { name: /session-.*执行结束/ }))
    await screen.findByText(/当前没有合适的进行中赛事；其他检查继续/)
    expect(mocks.approveSportsSuite).not.toHaveBeenCalled()
  })

  it('展示后台账号释放证明和资讯站点球类映射', async () => {
    mocks.sportsSessions.mockResolvedValue([{ session_id: 'session-1', status: 'COMPLETED' }])
    mocks.sportsReport.mockResolvedValue({ terminal: true, status: 'COMPLETED', outcome: 'PASS', run_id: 'run-1',
      passed: 1, first_passed: 1, total: 1, preflight: {}, consistency: [], defect_drafts: [], cleanup_status: 'NOT_REQUIRED_READONLY',
      cases: [{ case_id: 'S14', title: '资讯三端一致', outcome: 'PASS', reasons: [], artifact_ids: [], failure_category: null,
        diagnostic: { code: '', message: '', target_url: '', page_url: '', admin_session_cleanup: { required: true, logout_verified: true },
          news_mapping: [{ node: 'camel', sport_type: 'basketball', id: 'news-1', page_url: 'https://test.example/news/one' }] } }] })
    mount()
    fireEvent.click(await screen.findByRole('button', { name: /session-.*执行结束/ }))
    await screen.findByText('后台账号释放：已退出并验证')
    expect(screen.getByText(/资讯映射：node camel · basketball · ID news-1/)).toBeTruthy()
  })
  it('将用户排除项单列，不加入通过数', async () => {
    mocks.sportsSessions.mockResolvedValue([{ session_id: 'session-1', status: 'COMPLETED' }])
    mocks.sportsReport.mockResolvedValue({ terminal: true, status: 'COMPLETED', outcome: 'PASS', run_id: 'run-1',
      passed: 13, first_passed: 13, total: 13, scope_total: 15, failed: 0, blocked: 0, not_run: 0, not_proven: 0,
      preflight: {}, consistency: [], defect_drafts: [], cases: [],
      excluded_cases: [{ case_id: 'S09', reason: '用户确认搜索已知问题', source_ref: 'USER' },
        { case_id: 'S13', reason: '本轮不验只读角色', source_ref: 'USER' }] })
    mount()
    fireEvent.click(await screen.findByRole('button', { name: /session-.*执行结束/ }))
    await screen.findByText('基线 15 项，实际执行 13 项，按用户决定排除 2 项：')
    expect(screen.getByText('通过 13/13 · 首轮通过 13/13')).toBeTruthy()
    expect(screen.queryByText(/通过 15\/15/)).toBeNull()
  })

})


describe('账号隔离的人工处置', () => {
  it('只在终态且人工确认后提交释放记录，不批准其他授权', async () => {
    mocks.sportsSessions.mockResolvedValue([{ session_id: 'session-1', status: 'CANCELED' }])
    mocks.sportsReport.mockResolvedValue({ session_id: 'session-1', terminal: true, status: 'CANCELED', outcome: 'BLOCKED', run_id: 'run-1', passed: 0, first_passed: 0, total: 15, preflight: {}, consistency: [], defect_drafts: [], cases: [], cleanup_status: 'PENDING_AUTH_RELEASE' })
    mount(); fireEvent.click(await screen.findByRole('button', { name: /session-.*已取消/ }))
    const release = await screen.findByRole('button', { name: '记录人工确认并解除资源隔离' }) as HTMLButtonElement
    expect(release.disabled).toBe(true)
    fireEvent.change(screen.getByRole('textbox', { name: '人工核对说明（勿填密码）' }), { target: { value: '已经人工核对本轮用户账号退出和浏览器清理' } })
    fireEvent.click(screen.getByRole('checkbox', { name: '我已人工确认本轮账号退出和浏览器清理' }))
    fireEvent.click(release)
    await waitFor(() => expect(mocks.releaseSportsResources).toHaveBeenCalledOnce())
    expect(mocks.approveSportsSuite).not.toHaveBeenCalled()
    expect(mocks.launchSportsSuite).not.toHaveBeenCalled()
  })
})
