import client from './client'

export interface SportsEnvironmentCheck {
  project_id: number
  suite_id: string
  environment_id: number
  checked_at: string
  status: 'READY' | 'BLOCKED'
  headline: string
  issues: { code: string; message: string }[]
  checks: { key: string; label: string; url: string; status: string; http_status: number | null;
    business_status: number | null; record_count: number | null; message: string }[]
  gateway: { status: string; route_count: number | null; catalog_routes_absent: boolean; message: string }
  scope_note: string
  redis_note: string
}

export async function checkSportsEnvironment(suiteId: string): Promise<SportsEnvironmentCheck> {
  return client.post(`/sports-qa/suites/${suiteId}/environment-check`) as unknown as Promise<SportsEnvironmentCheck>
}

export interface PublicReadDiagnostic {
  public_selection?: { mode: string; status: string; candidate_rows: number; entity?: { id: string }; selected_at?: string } | null
  public_comparison?: { identity: { expected: unknown; actual: unknown }; fields: Record<string, { expected: unknown; actual: unknown }> } | null
  transport_error?: string | null
}

export interface SportsSuite {
  id: string
  name: string
  checksum: string
  approved_by: number | null
  expires_at: string | null
  environment_id: number
  definition: { excluded_cases?: { case_id: string; reason: string; source_ref: string }[]; match_selection?: { mode: string; max_age_seconds: number } | null; fixture_expires_at?: string | null; cases: { case_id: string; title: string; platform: string; source_ref: string; blocked_reason?: string | null }[] }
}

export interface SportsSessionSummary {
  session_id: string
  run_id: string
  status: string
  suite_id: string
  version_task_id?: number | null
}

export interface SportsReport extends SportsSessionSummary {
  candidate_trace?: { status: string; binding_id?: string; candidate_id?: string; version_task_id?: number; reason: string;
    cases: { candidate_index: number; title: string; expected: string; suite_case_id: string; outcome: string; first_outcome: string; artifact_ids: string[] }[] } | null
  terminal: boolean
  outcome: string
  total: number
  scope_total?: number
  excluded_cases?: { case_id: string; reason: string; source_ref: string }[]
  passed: number
  failed: number
  blocked: number
  not_run: number
  not_proven: number
  first_passed: number
  cleanup_status: string
  release_recommendation: string
  preflight: { issues?: { code: string; message: string }[] }
  match_selection?: { calendar_note?: string; status: string; message: string; selected_at: string; expires_at: string; match: { id: string; home: string; away: string; status_id: number } | null } | null
  cases: {
    case_id: string; title: string; platform: string; outcome: string; first_outcome: string
    reasons: string[]; artifact_ids: string[]; failure_category: string | null
    diagnostic?: PublicReadDiagnostic & { business_error?: { http_status: number; code: number | string | null; message: string; url: string; stage: string } | null; failure_stage?: string | null; resource_observations?: { stage: string; trace_bytes: number }[]; code: string; message: string; target_url: string; page_url: string; admin_session_cleanup?: { required: boolean; logout_verified: boolean } | null; news_mapping?: { node: string; sport_type: string; id: string; news_id?: string; page_url: string }[]; login_method?: string | null; account_scope?: string | null; search_results?: { category: string; title: string; entity_id: string }[]; sync_observations?: { status: string; samples: unknown[]; first_match_seconds: number | null; propagation_note: string }[] }
    evidence?: { id: string; type: string }[]
    assertions?: { key: string; status: string; expected: unknown; actual: unknown; error: string }[]
  }[]
  consistency: { rule_id: string; status: string; reason?: string }[]
  defect_drafts: { case_id: string; title: string; note: string }[]
}

export async function sportsStatus(signal?: AbortSignal): Promise<{ enabled: boolean }> {
  return client.get('/sports-qa/status', { signal }) as unknown as Promise<{ enabled: boolean }>
}

export async function sportsSuites(signal?: AbortSignal): Promise<SportsSuite[]> {
  return client.get('/sports-qa/suites', { signal }) as unknown as Promise<SportsSuite[]>
}

export async function importSportsSuite(data: unknown): Promise<SportsSuite> {
  return client.post('/sports-qa/suites', data) as unknown as Promise<SportsSuite>
}

export async function approveSportsSuite(suite: SportsSuite): Promise<SportsSuite> {
  return client.post(`/sports-qa/suites/${suite.id}/approve`, {
    expected_checksum: suite.checksum, valid_hours: 24,
  }) as unknown as Promise<SportsSuite>
}

export async function sportsPreflight(id: string): Promise<{ ok: boolean; issues: { code: string; message: string }[] }> {
  return client.get(`/sports-qa/suites/${id}/preflight`) as unknown as Promise<{ ok: boolean; issues: { code: string; message: string }[] }>
}

export async function launchSportsSuite(suiteId: string, versionTaskId?: number): Promise<SportsReport> {
  return client.post('/sports-qa/sessions', {
    suite_id: suiteId, version_task_id: versionTaskId,
    idempotency_key: crypto.randomUUID(),
  }) as unknown as Promise<SportsReport>
}

export async function sportsSessions(signal?: AbortSignal): Promise<SportsSessionSummary[]> {
  return client.get('/sports-qa/sessions', { signal }) as unknown as Promise<SportsSessionSummary[]>
}

export async function sportsReport(id: string, signal?: AbortSignal): Promise<SportsReport> {
  return client.get(`/sports-qa/sessions/${id}`, { signal }) as unknown as Promise<SportsReport>
}

export async function cancelSportsSession(id: string): Promise<SportsReport> {
  return client.post(`/sports-qa/sessions/${id}/cancel`) as unknown as Promise<SportsReport>
}

export async function releaseSportsResources(id: string, note: string): Promise<SportsReport> {
  return client.post(`/sports-qa/sessions/${id}/resource-release`, { confirmed: true, note }) as unknown as Promise<SportsReport>
}
