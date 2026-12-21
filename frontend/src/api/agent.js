import { buildQuery, request } from './client'

export const agentApi = {
  run(payload, { signal } = {}) {
    return request('/agent/run', { method: 'POST', body: payload, signal })
  },
  getRun(runId, { signal } = {}) {
    return request(`/agent-runs/${runId}`, { signal })
  },
  listRuns({ conversationId, limit = 50 } = {}, { signal } = {}) {
    return request(
      `/agent-runs${buildQuery({ conversation_id: conversationId, limit })}`,
      { signal },
    )
  },
}