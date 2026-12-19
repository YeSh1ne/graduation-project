const TOKEN_KEY = 'agent_access_token'
const USER_KEY = 'agent_user'

function read(key) {
  try {
    return window.localStorage.getItem(key) || ''
  } catch {
    return ''
  }
}

function write(key, value) {
  try {
    window.localStorage.setItem(key, value)
  } catch {
    // 隐私模式或浏览器存储被禁用时忽略，当前页面仍可正常登录使用。
  }
}

function remove(key) {
  try {
    window.localStorage.removeItem(key)
  } catch {
    // 忽略
  }
}

export function getStoredToken() {
  return read(TOKEN_KEY)
}

export function getStoredUser() {
  const raw = read(USER_KEY)
  if (!raw) return null
  try {
    return JSON.parse(raw)
  } catch {
    return null
  }
}

export function storeUser(user) {
  if (user) {
    write(USER_KEY, JSON.stringify(user))
  } else {
    remove(USER_KEY)
  }
}

export function storeAuth(token, user) {
  write(TOKEN_KEY, token)
  storeUser(user)
}

export function clearAuthStorage() {
  remove(TOKEN_KEY)
  remove(USER_KEY)
}
