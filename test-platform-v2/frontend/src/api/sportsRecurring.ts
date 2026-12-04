import client from './client'
export interface RecurringConfig {
  name: string; suite_id: string; version_task_id: number; start_at: string; end_at: string
  interval_minutes: number; max_runs: number; budget_seconds: number
}
export interface RecurringTemplate {
  id: string; suite_id: string; checksum: string; state: string; reason: string
  config: RecurringConfig; approved_by: number | null; approved_until: string | null
  next_at: string; dispatcher_enabled: boolean
  slots: { id: string; due_at: string; status: string; reason: string; session_id: string | null }[]
}
export interface ScopeReview { snapshot: Record<string, unknown>; scope_checksum: string }
export const listRecurring = (signal?: AbortSignal) => client.get('/sports-qa/recurring', { signal }) as unknown as Promise<RecurringTemplate[]>
export const createRecurring = (data: RecurringConfig) => client.post('/sports-qa/recurring', data) as unknown as Promise<RecurringTemplate>
export const reviewRecurring = (id: string) => client.get(`/sports-qa/recurring/${id}/review`) as unknown as Promise<ScopeReview>
export const approveRecurring = (row: RecurringTemplate, scope: ScopeReview) => client.post(`/sports-qa/recurring/${row.id}/approve`, { expected_checksum: row.checksum, expected_scope_checksum: scope.scope_checksum, valid_hours: 24 })
export const controlRecurring = (id: string, action: 'pause' | 'resume' | 'revoke') => client.post(`/sports-qa/recurring/${id}/control/${action}`)
export const triggerRecurring = (id: string, key: string) => client.post(`/sports-qa/recurring/${id}/trigger`, { idempotency_key: key }) as unknown as Promise<{ session_id: string }>
