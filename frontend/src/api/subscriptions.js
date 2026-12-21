import { buildQuery, request } from './client'

export const subscriptionsApi = {
  list() {
    return request('/subscriptions')
  },
  get(subscriptionId) {
    return request(`/subscriptions/${subscriptionId}`)
  },
  create(payload) {
    return request('/subscriptions', { method: 'POST', body: payload })
  },
  update(subscriptionId, payload) {
    return request(`/subscriptions/${subscriptionId}`, { method: 'PATCH', body: payload })
  },
  disable(subscriptionId) {
    return request(`/subscriptions/${subscriptionId}/disable`, { method: 'POST' })
  },
  remove(subscriptionId) {
    return request(`/subscriptions/${subscriptionId}`, { method: 'DELETE' })
  },
  run(subscriptionId) {
    return request(`/subscriptions/${subscriptionId}/run`, { method: 'POST' })
  },
  runs(subscriptionId, limit = 20) {
    return request(`/subscription-runs${buildQuery({ subscription_id: subscriptionId, limit })}`)
  },
  deliveries(subscriptionId, limit = 20) {
    return request(`/deliveries${buildQuery({ subscription_id: subscriptionId, limit })}`)
  },
  retryDelivery(deliveryId) {
    return request(`/deliveries/${deliveryId}/retry`, { method: 'POST' })
  },
}
