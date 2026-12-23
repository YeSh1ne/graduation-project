import { buildQuery, request } from './client'

export const accountApi = {
  getBalance: () => request('/account/balance'),
  getLedger: (params = {}) => request(`/account/ledger${buildQuery(params)}`),
  adminRecharge: (body) => request('/admin/recharge', { method: 'POST', body }),
  adminAccounts: (params = {}) => request(`/admin/accounts${buildQuery(params)}`),
  adminLedger: (params = {}) => request(`/admin/ledger${buildQuery(params)}`),
  adminReconcile: (userId) => request(`/admin/accounts/${userId}/reconcile`),
}