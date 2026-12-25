import { buildQuery, request } from './client'

export const workflowsApi = {
  adminList: () => request('/admin/workflows'),
  adminDetail: (workflowId) =>
    request(`/admin/workflows/${encodeURIComponent(workflowId)}`),
  adminEnable: (workflowId) =>
    request(`/admin/workflows/${encodeURIComponent(workflowId)}/enable`, {
      method: 'POST',
    }),
  adminDisable: (workflowId) =>
    request(`/admin/workflows/${encodeURIComponent(workflowId)}/disable`, {
      method: 'POST',
    }),
  adminActivateVersion: (workflowId, version) =>
    request(
      `/admin/workflows/${encodeURIComponent(workflowId)}/versions/${encodeURIComponent(version)}/activate`,
      { method: 'POST' },
    ),
  adminRuns: (workflowId, params = {}) =>
    request(
      `/admin/workflows/${encodeURIComponent(workflowId)}/runs${buildQuery(params)}`,
    ),
  adminRunDetail: (runId) =>
    request(`/workflow-runs/${encodeURIComponent(runId)}`),
}