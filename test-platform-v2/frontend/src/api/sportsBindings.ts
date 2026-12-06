import client from './client'
import type { SportsReport } from './sportsQa'
import type { CandidateCase } from './sportsCandidates'

export interface CandidateMapping { candidate_index: number; suite_case_id: string }
export interface SportsBinding {
  id: string; project_id: number; candidate_id: string; suite_id: string; version_task_id: number; checksum: string
  payload: { cases: CandidateCase[]; mappings: CandidateMapping[]; suite_checksum: string; note: string }
  execution_note: string
  runs?: { session_id: string; run_id: string | null; status: string; version_task_id: number }[]
}
export interface BindingCreate {
  candidate_id: string; suite_id: string; version_task_id: number; expected_candidate_checksum: string
  expected_review_checksum: string; expected_suite_checksum: string; mappings: CandidateMapping[]
  note: string; confirmed: true; idempotency_key: string
}
export const sportsBindings = (signal?: AbortSignal) =>
  client.get('/sports-qa/candidate-bindings', { signal }) as unknown as Promise<SportsBinding[]>
export const sportsBindingDetail = (id: string, signal?: AbortSignal) =>
  client.get(`/sports-qa/candidate-bindings/${id}`, { signal }) as unknown as Promise<SportsBinding>
export const createSportsBinding = (body: BindingCreate) =>
  client.post('/sports-qa/candidate-bindings', body) as unknown as Promise<SportsBinding>
export const launchSportsBinding = (id: string, key: string) =>
  client.post(`/sports-qa/candidate-bindings/${id}/launch`, { idempotency_key: key }) as unknown as Promise<SportsReport>
