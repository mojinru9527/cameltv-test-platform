import AxeBuilder from '@axe-core/playwright'
import { expect, test, type Page, type Route } from '@playwright/test'

const VIEWPORTS = [
  { name: 'desktop', width: 1440, height: 900 },
  { name: 'tablet', width: 768, height: 1024 },
  { name: 'mobile', width: 390, height: 844 },
] as const

const SURFACES = [
  { path: '/login', heading: 'CamelTv 测试平台', authenticated: false },
  // Keep covering bookmarks. Assert the current destination as well as its heading.
  { path: '/apitest', destination: '/assets', heading: '测试资产库与 AI 用例编译工坊', authenticated: true },
  { path: '/uitest', destination: '/assets', heading: '测试资产库与 AI 用例编译工坊', authenticated: true },
  { path: '/tasks', heading: '任务中心 · 资深测试 AI Agent', authenticated: true },
  { path: '/knowledge', heading: '业务知识库', authenticated: true },
  { path: '/project-setup', heading: '项目配置包（多项目复用中心）', authenticated: true },
  { path: '/defect', heading: '缺陷管理', authenticated: true },
  { path: '/schedule', heading: '定时任务', authenticated: true },
  { path: '/release-bundles', destination: '/reports', heading: '报告与缺陷工作台', authenticated: true },
] as const

const EMPTY_PAGE = { total: 0, page: 1, page_size: 20, items: [] }

const ACTIVE_PACK = {
  slug: 'cameltv-sports', display_name: 'CamelTv 体育平台', description: '业务场景',
  db_bound: true, is_active: true, platforms: ['web', 'api', 'admin'], suites: [], suite_count: 0,
  environments: { test: { name: 'test', is_production: false, web_url: '', api_url: '', admin_url: '' } },
  target_boundary: {
    allowed_origins: [], prod_origins: [], denied_paths: [], allowed_read_post_paths: [],
    max_response_bytes: 4194304, default_headers: {},
  },
  risk_policy: {
    l0_auto_run: true, l1_require_template_approval: true, l1_require_teardown: true,
    l2_require_human_confirm: true, forbid_prod_writes: true,
  },
}

function ok(route: Route, data: unknown) {
  return route.fulfill({
    status: 200,
    contentType: 'application/json',
    body: JSON.stringify({ code: 0, msg: 'ok', data }),
  })
}

function responseFor(path: string) {
  if (path === '/qa-agent/packs') return [ACTIVE_PACK]
  if (path === '/qa-agent/packs/cameltv-sports') return {
    ...ACTIVE_PACK, auth_profiles: [], resolvers: [], suite_details: {},
    sources: {
      knowledge_docs: [], lanhu_project: '', swagger_urls: [], openapi_files: [],
      business_rules: [{
        id: 'CT-NEWS', title: '资讯跨端可见性', detail: '按同一条资讯比较', scope: 'read_only',
        oracle_layer: 'REQ', negative: '不能比较默认首行', refs: ['T:news'],
        apis: ['GET /camel-service/ee/news/get_visible'], konfi: ['sport_live_news'],
      }],
    },
  }
  if (path === '/qa-agent/packs/cameltv-sports/knowledge-overview') {
    return { knowledge_files: [], api_catalog_total: 1, api_services: { 'camel-service': 1 } }
  }
  if (path === '/qa-agent/sources') return { endpoints: [], requirements: [], lanhu_jobs: [] }
  if (path === '/knowledge/overview') return {
    source_count: 1, chunk_count: 1, entity_count: 0, pending_artifact_count: 0, recent_sources: [],
    health: { deprecated_sources: 0, sourceless_chunks: 0, low_confidence_relations: 0, unreviewed_relations: 0, agent_total_runs: 0 },
  }
  if (path === '/system/menus') return []
  if (path === '/apitest/services') return []
  if (path === '/apitest/endpoints') return EMPTY_PAGE
  if (path === '/ui-tests') return EMPTY_PAGE
  if (path === '/ui-tests/scripts') return { available_specs: [] }
  if (path === '/environments') return []
  // 平台简化批次：/reports* 与 /notify/channels 随报告中心/通知配置删除，mock 分支一并移除
  if (path === '/schedules') return EMPTY_PAGE
  if (path === '/test-plans') return EMPTY_PAGE
  if (path === '/defects') return EMPTY_PAGE
  if (path === '/release-bundles') return { ...EMPTY_PAGE, page_size: 200 }
  return []
}

async function installFixture(page: Page, authenticated: boolean) {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  if (authenticated) {
    await page.addInitScript(() => {
      localStorage.setItem('cameltv-auth', JSON.stringify({
        state: {
          user: { id: 61, username: 'a11y-admin', nickname: 'A11y Admin', email: '' },
          projects: [{ id: 61, code: 'batch61', name: 'Batch 61 A11y 项目' }],
          permissions: ['*'],
          currentProjectId: 61,
          mustChangePassword: false,
          projectThemeMap: {},
        },
        version: 0,
      }))
    })
  }
  await page.route('**/api/v1/**', async (route) => {
    const request = route.request()
    const path = new URL(request.url()).pathname.replace(/^\/api\/v1/, '')
    if (request.method() !== 'GET') return ok(route, null)
    return ok(route, responseFor(path))
  })
}

test.describe('Batch 61 keyboard, responsive and axe baseline', () => {
  for (const surface of SURFACES) {
    for (const viewport of VIEWPORTS) {
      test(`${surface.path} ${viewport.name}`, async ({ page }) => {
        await installFixture(page, surface.authenticated)
        await page.setViewportSize(viewport)
        await page.goto(surface.path)
        if ('destination' in surface) await expect(page).toHaveURL(new RegExp(surface.destination + '$'))
        await expect(page.getByRole('heading', { level: 1, name: surface.heading })).toBeVisible()
        if (surface.path === '/knowledge') {
          await page.getByRole('searchbox', { name: '搜索业务规则' }).fill('CT-NEWS')
          await page.getByText('资讯跨端可见性', { exact: true }).click()
          await expect(page.getByText('不能比较默认首行')).toBeVisible()
        }

        const overflow = await page.evaluate(
          () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
        )
        expect(overflow, 'global viewport overflow').toBeLessThanOrEqual(1)

        await page.keyboard.press('Tab')
        const focused = await page.evaluate(() => ({
          tag: document.activeElement?.tagName,
          name: document.activeElement?.getAttribute('aria-label')
            || document.activeElement?.getAttribute('name')
            || document.activeElement?.textContent?.trim(),
        }))
        expect(focused.tag).not.toBe('BODY')
        expect(focused.name).toBeTruthy()

        const axe = await new AxeBuilder({ page })
          .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
          .analyze()
        expect(axe.violations.map(({ id, nodes }) => ({
          id,
          targets: nodes.map((node) => node.target),
        }))).toEqual([])
      })
    }
  }
})
