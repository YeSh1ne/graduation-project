import { buildQuery, request } from './client'

export const accountApi = {
  getBalance: () => request('/account/balance'),
  getLedger: (params = {}) => request(`/account/ledger${buildQuery(params)}`),
  adminRecharge: (body) => request('/admin/recharge', { method: 'POST', body }),
  adminAccounts: (params = {}) => request(`/admin/accounts${buildQuery(params)}`),
  adminLedger: (params = {}) => request(`/admin/ledger${buildQuery(params)}`),
  adminReconcile: (userId) => request(`/admin/accounts/${userId}/reconcile`),
  adminModels: () => request('/admin/models'),
  adminCreateModel: (body) => request('/admin/models', { method: 'POST', body }),
  adminUpdateModel: (id, body) => request(`/admin/models/${id}`, { method: 'PUT', body }),
  adminDeleteModel: (id) => request(`/admin/models/${id}`, { method: 'DELETE' }),
}