import { useMutation } from '@tanstack/react-query'
import { checkSportsEnvironment } from '@/api/sportsQa'
import { Badge, Button, Card, CardContent, CardHeader, CardTitle } from '@/ui'

export default function SportsEnvironmentPanel({ suiteId, projectId, canExecute }: {
  suiteId: string; projectId: number; canExecute: boolean
}) {
  const check = useMutation({ mutationFn: () => checkSportsEnvironment(suiteId) })
  const result = check.data?.suite_id === suiteId && check.data.project_id === projectId ? check.data : null
  return <Card>
    <CardHeader><CardTitle>环境诊断</CardTitle></CardHeader>
    <CardContent className="space-y-3">
      <p>手动核对联赛、球队、球员目录与网关路由，帮助区分环境阻塞和用例失败。</p>
      <Button variant="outline" disabled={!canExecute || check.isPending} onClick={() => check.mutate()}>
        {check.isPending ? '正在诊断…' : '诊断测试环境'}
      </Button>
      {check.error && <p role="alert">诊断未完成：{check.error.message}</p>}
      {result && <div className="space-y-3" role="status">
        <div className="flex flex-wrap items-center gap-2">
          <Badge>{result.status === 'READY' ? '目录可用' : '环境阻塞'}</Badge><strong>{result.headline}</strong>
        </div>
        <p>检查时间：{new Date(result.checked_at).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai' })}（北京时间）</p>
        {result.checks.map((item) => <div key={item.key} className="rounded border p-3">
          <p>{item.label}：{item.message}</p>
          <p>HTTP：{item.http_status ?? '未取得响应'} · 业务状态：{item.business_status ?? '未取得'}
            {item.record_count !== null && ` · 实体 ${item.record_count} 条`}</p>
          <details><summary>查看接口地址</summary><p className="break-all">{item.url}</p></details>
        </div>)}
        <p>{result.gateway.message}{result.gateway.route_count !== null && ` · 已观察路由 ${result.gateway.route_count} 条`}</p>
        <p>{result.scope_note}</p><p className="text-muted-foreground">{result.redis_note}</p>
      </div>}
    </CardContent>
  </Card>
}
