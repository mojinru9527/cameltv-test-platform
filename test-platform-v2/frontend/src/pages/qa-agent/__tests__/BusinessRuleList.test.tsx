import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import type { QaBusinessRule, QaRunCase } from '@/api/qaAgent'
import BusinessRuleList, { KnowledgeReferences } from '../BusinessRuleList'
import ComparisonSummary from '../ComparisonSummary'

const rules: QaBusinessRule[] = [
  { id: 'BR-1', title: '手工规则', detail: '未分层' },
  {
    id: 'CT-NEWS', title: '资讯跨端可见性', detail: '先核同一条记录', oracle_layer: 'REQ',
    scope: 'read_only', precondition: '固定站点和语言', negative: '不能以首行替代',
    boundary: '置顶并列', cross_end: '按记录标识比对', related_suites: ['cross-end-sync'],
    admin: ['资讯列表'], konfi: ['sport_live_news'], apis: ['GET /visible'],
    refs: ['T:news'], case_refs: ['V:TC16-NEWS-001'],
  },
  { id: 'CT-DB', title: '业务数据库', detail: '只查授权范围', scope: 'review', oracle_layer: 'STD' },
]

describe('可追溯的业务场景', () => {
  it('区分零命中、无目标样本、分角色重叠和去重统计', () => {
    const item: QaRunCase = {
      case_id: 'COMPARE', title: '交集', kind: 'cross_end_check', platform: 'cross_end',
      outcome: 'BLOCKED', reasons: [], assertions: [], artifact_ids: [], duration_ms: 2,
      detail: { left_count: 0 },
    }
    const { rerender } = render(<ComparisonSummary item={item} />)
    expect(screen.getByText(/缺少可比样本/)).toBeTruthy()
    expect(screen.queryByText(/命中 0 条/)).toBeNull()
    rerender(<ComparisonSummary item={{ ...item, outcome: 'PASS', detail: {
      left_count: 2, matched_count: 0, role_counts: { league: 0, home: 0, away: 0 }, combinations: { none: 2 },
    } }} />)
    expect(screen.getByText(/命中 0 条/)).toBeTruthy()
    expect(screen.getByText(/均未命中 2/)).toBeTruthy()
    rerender(<ComparisonSummary item={{ ...item, outcome: 'PASS', detail: {
      left_count: 2, matched_count: 1, role_counts: { league: 1, home: 1 }, combinations: { 'league+home': 1, none: 1 }, duplicates: 3,
    } }} />)
    expect(screen.getByText(/联赛 \+ 主队 1/)).toBeTruthy()
    expect(screen.getByText(/去除重复 3 条/)).toBeTruthy()
  })

  it('按多种引用检索，展开预期、反例与跨端条件，仅普通项目规则可以删除', () => {
    const onRemove = vi.fn()
    render(<BusinessRuleList rules={rules} onRemove={onRemove} />)
    const search = screen.getByRole('searchbox', { name: '搜索业务规则' })
    for (const value of ['ｃｔ－ｎｅｗｓ', '资讯列表', 'SPORT_LIVE_NEWS', '/visible', 'TC16-NEWS-001', '资讯 置顶']) {
      fireEvent.change(search, { target: { value } })
      expect(screen.getByRole('status').textContent).toBe('1 / 3 条')
      expect(screen.getByText('资讯跨端可见性')).toBeTruthy()
    }
    fireEvent.click(screen.getByText('资讯跨端可见性'))
    expect(screen.getByText('不能以首行替代')).toBeTruthy()
    expect(screen.getByText('按记录标识比对')).toBeTruthy()
    expect(screen.queryByRole('button', { name: /删除规则/ })).toBeNull()
    fireEvent.change(screen.getByLabelText('检查范围'), { target: { value: 'review' } })
    expect(screen.getByText(/没有匹配的规则/)).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: '清空筛选' }))
    fireEvent.change(screen.getByLabelText('依据类型'), { target: { value: 'note' } })
    fireEvent.click(screen.getByText('手工规则'))
    fireEvent.click(screen.getByRole('button', { name: '删除规则 手工规则' }))
    expect(onRemove).toHaveBeenCalledWith('BR-1')
  })

  it('完整问句未命中时用受控业务词推荐，保留范围和球种约束', () => {
    render(<BusinessRuleList rules={[
      ...rules,
      {
        id: 'CT-ADS-HALF', title: '中场广告恢复直播', detail: '分端验证', scope: 'review', oracle_layer: 'REQ',
        keyword_pairs: [['中场', '广告']], keywords: ['恢复直播'],
      },
      {
        id: 'CT-FOOTBALL-LIVE', title: '足球赛况', detail: '足球比赛', scope: 'read_only', oracle_layer: 'STD',
        keywords: ['比分榜', 'VAR'], exclude_terms: ['篮球', 'NBA'],
      },
    ]} />)
    const search = screen.getByRole('searchbox', { name: '搜索业务规则' })
    const find = (value: string) => fireEvent.change(search, { target: { value } })
    find('管理员在中场关掉广告，另一台手机为什么还在播？')
    expect(screen.getByText(/未找到完整匹配/)).toBeTruthy()
    expect(screen.getByText('匹配词 · 中场、广告')).toBeTruthy()
    fireEvent.change(screen.getByLabelText('检查范围'), { target: { value: 'read_only' } })
    expect(screen.getByText(/没有匹配的规则/)).toBeTruthy()
    for (const value of ['篮球页面的比分榜消失了', 'NBA 比分榜打不开', 'this is a variable']) {
      find(value)
      expect(screen.queryByText('足球赛况')).toBeNull()
    }
    find('why did VAR change it?')
    expect(screen.getByText('匹配词 · VAR')).toBeTruthy()
    find('CT-FOOTBALL-LIVE')
    expect(screen.getByText('足球赛况')).toBeTruthy()
    expect(screen.queryByText(/未找到完整匹配/)).toBeNull()
  })

  it('显示来源和人工复核标签，空结果不展示依据', () => {
    const { rerender } = render(<KnowledgeReferences items={rules.slice(1)} />)
    fireEvent.click(screen.getByText(/测试依据（2）/))
    expect(screen.getByText(/T:news/)).toBeTruthy()
    expect(screen.getByText(/人工复核/)).toBeTruthy()
    rerender(<KnowledgeReferences />)
    expect(screen.queryByText(/测试依据/)).toBeNull()
  })
})
