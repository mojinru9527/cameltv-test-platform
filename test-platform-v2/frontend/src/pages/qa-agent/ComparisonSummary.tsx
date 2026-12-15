import type { QaRunCase } from '@/api/qaAgent'

const labels: Record<string, string> = { league: '联赛', home: '主队', away: '客队', none: '均未命中' }

function describeCounts(value: unknown) {
  if (!value || typeof value !== 'object') return ''
  return Object.entries(value).filter(([, count]) => typeof count === 'number')
    .map(([key, count]) => key.split('+').map((name) => labels[name] || name).join(' + ') + ' ' + count)
    .join('、')
}

export default function ComparisonSummary({ item }: { item: QaRunCase }) {
  const data = item.detail
  if (!data || item.kind !== 'cross_end_check' || typeof data.left_count !== 'number') return null
  const roles = describeCounts(data.role_counts)
  const combinations = describeCounts(data.combinations)
  const sources = describeCounts(data.reference_counts)
  return (
    <div className="space-y-1 rounded border bg-muted/20 p-2 text-xs leading-relaxed [overflow-wrap:anywhere]">
      <p className="font-semibold">
        本轮样本 {data.left_count} 条
        {typeof data.matched_count === 'number' ? ' · 命中 ' + data.matched_count + ' 条' : ' · 缺少可比样本'}
        {typeof data.duplicates === 'number' && data.duplicates > 0 && ' · 去除重复 ' + data.duplicates + ' 条'}
      </p>
      {roles && <p>分别计数，可重叠 · {roles}</p>}
      {combinations && <p>每个对象只计一次 · {combinations}</p>}
      {sources && <p className="text-muted-foreground">参照目录 · {sources}</p>}
      {typeof data.scope === 'string' && <p className="text-muted-foreground">{data.scope}</p>}
    </div>
  )
}
