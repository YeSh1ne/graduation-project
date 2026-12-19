import { request } from './client'

export const authApi = {
  login(payload) {
    return request('/auth/login', { method: 'POST', body: payload })
  },
  register(payload) {
    return request('/auth/register', { method: 'POST', body: payload })
  },
  me() {
    return request('/auth/me')
  },
}
