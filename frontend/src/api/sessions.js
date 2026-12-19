import { buildQuery, request } from './client'

export const sessionsApi = {
  list({ page = 1, pageSize = 100, includeArchived = false } = {}) {
    return request(
      `/sessions${buildQuery({ page, page_size: pageSize, include_archived: includeArchived })}`,
    )
  },
  messages(conversationId, { page = 1, pageSize = 100 } = {}) {
    return request(
      `/sessions/${conversationId}/messages${buildQuery({ page, page_size: pageSize })}`,
    )
  },
  archive(conversationId) {
    return request(`/sessions/${conversationId}`, { method: 'DELETE' })
  },
  rename(conversationId, title) {
    return request(`/sessions/${conversationId}`, { method: 'PATCH', body: { title } })
  },
}
