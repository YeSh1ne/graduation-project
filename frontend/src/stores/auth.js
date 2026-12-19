import { reactive } from 'vue'
import { authApi } from '../api/auth'
import {
  clearAuthStorage,
  getStoredToken,
  getStoredUser,
  storeAuth,
  storeUser,
} from '../api/storage'

export const auth = reactive({
  token: getStoredToken(),
  user: getStoredUser(),
  ready: false,
})

/** 刷新页面或首次打开时调用：有 JWT 就向 /auth/me 校验一次。 */
export async function restoreAuth() {
  auth.token = getStoredToken()
  auth.user = getStoredUser()

  if (auth.token) {
    try {
      const user = await authApi.me()
      auth.user = user
      storeUser(user)
    } catch (error) {
      if (error?.status === 401) {
        logoutUser()
      }
      // 后端暂时不可达时保留本地 token，进入聊天页后展示连接错误。
    }
  }

  auth.ready = true
}

function applyAuth(token, user) {
  auth.token = token
  auth.user = user
  storeAuth(token, user)
}

export async function loginUser(username, password) {
  const data = await authApi.login({ username, password })
  if (!data?.access_token) {
    throw new Error('登录响应缺少 access_token')
  }
  applyAuth(data.access_token, data.user)
  return data.user
}

export async function registerUser(username, password) {
  await authApi.register({ username, password })
  return loginUser(username, password)
}

export function logoutUser() {
  auth.token = ''
  auth.user = null
  clearAuthStorage()
}
