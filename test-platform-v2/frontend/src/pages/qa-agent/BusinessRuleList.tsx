import { useId, useMemo, useState } from 'react'
import type { QaBusinessRule, QaKnowledgeRef } from '@/api/qaAgent'
import { Badge, Button, Input } from '@/ui'
import { Trash2 } from '@/lib/icons'

const layers = { REQ: '需求依据', STD: '检查规范', PATTERN: '待核线索' }
const fields: [string, keyof QaBusinessRule][] = [
  ['前提', 'precondition'], ['预期', 'detail'], ['反例', 'negative'],
  ['边界', 'boundary'], ['多端核对', 'cross_end'], ['接口参考', 'apis'],
  ['后台菜单', 'admin'], ['Konfi 键', 'konfi'], ['部分覆盖套件', 'related_suites'],
  ['排除词', 'exclude_terms'], ['套件触发词', 'dispatch_terms'], ['依据', 'refs'], ['历史用例', 'case_refs'],
]

function ruleLabel(rule: QaKnowledgeRef) {
  const layer = rule.oracle_layer ? layers[rule.oracle_layer] : '通用规则'
  if (!rule.scope) return layer
  return layer + (rule.scope === 'review' ? ' · 人工复核' : ' · 只读设计')
}

export function KnowledgeReferences({ items }: { items?: QaKnowledgeRef[] }) {
  if (!items?.length) return null
  return (
    <details className="min-w-0 rounded-md border bg-background p-2 leading-relaxed">
      <summary className="cursor-pointer font-medium">
        测试依据（{items.length}） · {items.map((r) => r.id).join('、')}
      </summary>
      <ul className="mt-2 space-y-2">
        {items.map((rule) => (
          <li key={rule.id} className="[overflow-wrap:anywhere]">
            <p className="font-medium">{rule.id} · {rule.title}</p>
            <p className="text-muted-foreground">{ruleLabel(rule)} · {rule.refs?.join('、')}</p>
          </li>
        ))}
      </ul>
      <p className="mt-2 text-muted-foreground">以上资料用于设计测试。执行结论需要本次采集的证据。</p>
    </details>
  )
}

interface Props {
  rules: QaBusinessRule[]
  onRemove?: (id: string) => void
}

function normalize(text: string) {
  return text.normalize('NFKC').toLowerCase().trim()
}

function containsTerm(text: string, term: string) {
  const word = normalize(term)
  if (!word || !text.includes(word)) return false
  if (!/^[\x20-\x7e]+$/.test(word)) return true
  const escaped = word.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  return new RegExp('(?:^|[^a-z0-9_])' + escaped + '(?![a-z0-9_])').test(text)
}

// Only offer reading suggestions from curated labels. No remote query or task dispatch.
function relatedTerms(rule: QaBusinessRule, text: string) {
  if (!rule.oracle_layer || text.length < 6) return []
  const pair = rule.keyword_pairs?.find(([a, b]) => containsTerm(text, a) && containsTerm(text, b))
  if (pair) return pair
  const aliases = [rule.title, ...(rule.keywords ?? []), ...(rule.admin ?? []), ...(rule.konfi ?? [])]
  const matches = aliases.filter((term) => term.length >= 3 && containsTerm(text, term))
  return matches.sort((a, b) => b.length - a.length).slice(0, 1)
}

export default function BusinessRuleList({ rules, onRemove }: Props) {
  const label = useId()
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState('')
  const [scope, setScope] = useState('')
  const indexed = useMemo(() => rules.map((rule) => ({
    rule,
    search: normalize([rule.id, rule.title, rule.keywords, ...fields.map(([, key]) =>
      key === 'exclude_terms' ? undefined : rule[key],
    )].flat().join(' ')),
  })).sort((a, b) => Number(!!b.rule.oracle_layer) - Number(!!a.rule.oracle_layer)), [rules])

  const text = normalize(query)
  const words = text.split(/\s+/)
  const candidates = indexed.filter(({ rule }) =>
    (!filter || (rule.oracle_layer ?? 'note') === filter)
    && (!scope || scope === rule.scope)
    && !rule.exclude_terms?.some((term) => containsTerm(text, term)),
  )
  const direct = candidates.filter(({ search }) => words.every((w) => search.includes(w)))
  const visible = direct.length
    ? direct.map(({ rule }) => ({ rule, terms: [] as string[] }))
    : candidates.map(({ rule }) => ({ rule, terms: relatedTerms(rule, text) }))
      .filter(({ terms }) => terms.length)
      .sort((a, b) => b.terms.join('').length - a.terms.join('').length)
      .slice(0, 5)

  if (!rules.length) return <p className="text-muted-foreground">暂无业务规则</p>

  return (
    <section aria-labelledby={label} className="min-w-0 space-y-2 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-1">
        <h3 id={label} className="font-semibold">业务场景与规则</h3>
        <span className="tabular-nums text-muted-foreground" role="status">{visible.length} / {rules.length} 条</span>
      </div>
      <Input type="search" aria-label="搜索业务规则" className="h-8 text-xs" value={query}
        placeholder="输入业务问题、接口、菜单、Konfi 键或用例编号"
        onChange={(event) => setQuery(event.target.value)} />
      <div className="flex flex-wrap items-center gap-1.5">
        <select aria-label="依据类型" value={filter} onChange={(e) => setFilter(e.target.value)}
          className="h-8 rounded-md border bg-background px-2">
          <option value="">全部依据</option>
          {Object.entries(layers).map(([key, name]) => <option key={key} value={key}>{name}</option>)}
          <option value="note">通用规则</option>
        </select>
        <select aria-label="检查范围" value={scope} onChange={(e) => setScope(e.target.value)}
          className="h-8 rounded-md border bg-background px-2">
          <option value="">全部范围</option>
          <option value="read_only">只读设计</option>
          <option value="review">人工复核</option>
        </select>
        {(query || filter || scope) && (
          <Button size="sm" type="button" variant="ghost"
            onClick={() => { setQuery(''); setFilter(''); setScope('') }}>清空筛选</Button>
        )}
      </div>
      {!direct.length && !!visible.length && (
        <p className="text-muted-foreground">未找到完整匹配，按业务词推荐以下场景，最多显示 5 条。</p>
      )}
      <div className="max-h-96 space-y-1.5 overflow-y-auto pr-1">
        {visible.map(({ rule, terms }) => (
          <details key={rule.id} className="rounded-md border bg-background p-2 [overflow-wrap:anywhere]">
            <summary className="cursor-pointer leading-relaxed">
              <span className="font-medium">{rule.title}</span>
              <span className="mt-1 flex flex-wrap items-center gap-1.5 pl-3">
                <code className="text-[11px] text-muted-foreground">{rule.id}</code>
                <Badge variant="outline" className="text-[10px] font-normal">{ruleLabel(rule)}</Badge>
                {!!terms.length && <span className="text-muted-foreground">匹配词 · {terms.join('、')}</span>}
              </span>
            </summary>
            <dl className="mt-2 space-y-2 border-t pt-2 leading-relaxed">
              {fields.map(([name, key]) => {
                const value = rule[key]
                if (!value?.length) return null
                return (
                  <div key={key}>
                    <dt className="font-medium text-foreground">{name}</dt>
                    <dd className="text-muted-foreground">{Array.isArray(value) ? value.join('、') : value}</dd>
                  </div>
                )
              })}
            </dl>
            {!rule.oracle_layer && onRemove && (
              <Button type="button" size="sm" variant="ghost" className="mt-2 h-7" onClick={() => onRemove(rule.id)}
                aria-label={`删除规则 ${rule.title}`}><Trash2 className="mr-1 size-3" />删除规则</Button>
            )}
          </details>
        ))}
        {!visible.length && <p className="py-4 text-center text-muted-foreground">没有匹配的规则，请调整关键词或筛选范围。</p>}
      </div>
    </section>
  )
}
