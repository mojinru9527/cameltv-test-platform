import client from './client'

export interface CandidateCase {
  endpoint_id: number; title: string; expected: string; source_ref: string; questions: string[]
}
export interface CandidateSource {
  id: number; method: string; path: string; summary: string; version: string; source_ref: string
}
export interface SportsCandidate {
  id: string; project_id: number; version_task_id: number | null; checksum: string
  status: 'DRAFT' | 'REVIEWED' | 'REJECTED'
  payload: { goal: string; sources: CandidateSource[]; source_checksum: string; cases: CandidateCase[] }
  review: CandidateReview | null; reviewed_by: number | null; reviewed_at: string | null; execution_note: string
  review_checksum?: string | null
}
export interface CandidateReview {
  expected_checksum: string; decision: 'REVIEWED' | 'REJECTED'; confirmed: true; note: string
  cases: CandidateCase[] | null
}
export interface CandidateRequest {
  goal: string; endpoint_ids: number[]; version_task_id?: number; idempotency_key: string
}
export const candidateContracts = (signal?: AbortSignal) =>
  client.get('/sports-qa/contracts', { signal }) as unknown as Promise<CandidateSource[]>
export const sportsCandidates = (signal?: AbortSignal) =>
  client.get('/sports-qa/candidates', { signal }) as unknown as Promise<SportsCandidate[]>
export const createSportsCandidate = (body: CandidateRequest) =>
  client.post('/sports-qa/candidates', body) as unknown as Promise<SportsCandidate>
export const reviewSportsCandidate = (id: string, body: CandidateReview) =>
  client.post(`/sports-qa/candidates/${id}/review`, body) as unknown as Promise<SportsCandidate>
