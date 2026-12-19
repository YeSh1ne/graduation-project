import { createApp } from 'vue'
import App from './App.vue'
import router from './router'
import { restoreAuth } from './stores/auth'
import './styles.css'

async function bootstrap() {
  // 先恢复本地 JWT 并通过 /auth/me 校验，再挂载路由，避免刷新后误跳登录页。
  await restoreAuth()
  createApp(App).use(router).mount('#app')
}

bootstrap()
