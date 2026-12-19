<template>
  <div class="auth-page">
    <section class="brand-panel" aria-hidden="true">
      <div class="brand-top">
        <span class="brand-mark">A</span>
        <span class="brand-name">Agent Studio</span>
      </div>

      <div class="brand-content">
        <p class="eyebrow">GRADUATION PROJECT · 2027</p>
        <h1>让商业资讯<br />与客户服务<br />在同一条对话里发生。</h1>
        <p class="brand-lead">
          基于 Agent Skills、RAG 与 MCP 的企业助手。登录后即可开始一次带知识来源的流式问答。
        </p>
        <ul class="brand-points">
          <li>
            <span>01</span>
            <div>
              <strong>知识可追溯</strong>
              <p>每条回答附带检索片段与原文来源。</p>
            </div>
          </li>
          <li>
            <span>02</span>
            <div>
              <strong>过程可见</strong>
              <p>Token 用量、会话与链路 ID 都留在页面里。</p>
            </div>
          </li>
          <li>
            <span>03</span>
            <div>
              <strong>面向真实业务</strong>
              <p>商业资讯与客户服务双场景，后续接入工作流与工具。</p>
            </div>
          </li>
        </ul>
      </div>

      <p class="brand-foot">商业资讯与客户服务的 Agent 系统 · 毕业设计演示</p>
    </section>

    <section class="form-panel">
      <div class="form-card">
        <div class="mobile-brand">
          <span class="brand-mark">A</span>
          <span>Agent Studio</span>
        </div>

        <header class="form-head">
          <p class="form-kicker">{{ isRegister ? 'CREATE ACCOUNT' : 'WELCOME BACK' }}</p>
          <h2>{{ isRegister ? '创建你的演示账号' : '登录你的工作台' }}</h2>
          <p class="form-subtitle">
            {{
              isRegister
                ? '注册成功后会自动登录，直接进入聊天工作台。'
                : '使用账号密码登录，开始与你的知识库对话。'
            }}
          </p>
        </header>

        <form class="form" novalidate @submit.prevent="submit">
          <div class="field">
            <label for="login-username">用户名</label>
            <input
              id="login-username"
              v-model.trim="form.username"
              name="username"
              type="text"
              autocomplete="username"
              placeholder="3–64 位，不含空格"
              :disabled="loading"
              @input="clearError"
            />
          </div>

          <div class="field">
            <label for="login-password">密码</label>
            <div class="password-wrap">
              <input
                id="login-password"
                v-model="form.password"
                name="password"
                :type="showPassword ? 'text' : 'password'"
                :autocomplete="isRegister ? 'new-password' : 'current-password'"
                placeholder="至少 8 位"
                :disabled="loading"
                @input="clearError"
              />
              <button
                type="button"
                class="visibility-button"
                :aria-label="showPassword ? '隐藏密码' : '显示密码'"
                :disabled="loading"
                @click="showPassword = !showPassword"
              >
                {{ showPassword ? '隐藏' : '显示' }}
              </button>
            </div>
          </div>

          <div v-if="isRegister" class="field">
            <label for="login-confirm-password">确认密码</label>
            <input
              id="login-confirm-password"
              v-model="form.confirmPassword"
              name="confirmPassword"
              type="password"
              autocomplete="new-password"
              placeholder="再输入一次密码"
              :disabled="loading"
              @input="clearError"
            />
          </div>

          <p v-if="errorMessage" class="form-error" role="alert">{{ errorMessage }}</p>

          <button class="submit-button" type="submit" :disabled="loading">
            <span v-if="loading" class="button-spinner" aria-hidden="true"></span>
            {{
              loading
                ? isRegister
                  ? '正在创建账号…'
                  : '正在登录…'
                : isRegister
                  ? '注册并进入'
                  : '登录'
            }}
          </button>
        </form>

        <div class="divider"><span>或</span></div>

        <button type="button" class="demo-button" :disabled="loading" @click="fillDemo">
          填入演示账号 <span>demo / demo-password</span>
        </button>

        <p class="form-switch">
          {{ isRegister ? '已经有账号了？' : '还没有账号？' }}
          <button type="button" class="text-button" :disabled="loading" @click="toggleMode">
            {{ isRegister ? '直接登录' : '创建一个' }}
          </button>
        </p>

        <p class="form-note">
          演示账号首次登录时会自动注册；所有数据保存在本机开发数据库中。
        </p>
      </div>

      <p class="copyright">© 2026 Agent Studio · 毕业设计演示</p>
    </section>
  </div>
</template>

<script setup>
import { reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { loginUser, registerUser } from '../stores/auth'

const DEMO_USERNAME = 'demo'
const DEMO_PASSWORD = 'demo-password'

const route = useRoute()
const router = useRouter()

const isRegister = ref(false)
const loading = ref(false)
const showPassword = ref(false)
const errorMessage = ref(
  route.query.expired === '1' ? '登录状态已过期，请重新登录。' : '',
)
const form = reactive({
  username: '',
  password: '',
  confirmPassword: '',
})

function clearError() {
  errorMessage.value = ''
}

function toggleMode() {
  isRegister.value = !isRegister.value
  showPassword.value = false
  form.confirmPassword = ''
  clearError()
}

function fillDemo() {
  isRegister.value = false
  showPassword.value = false
  form.username = DEMO_USERNAME
  form.password = DEMO_PASSWORD
  form.confirmPassword = DEMO_PASSWORD
  clearError()
}

function validate() {
  const username = form.username.trim()
  if (username.length < 3 || username.length > 64) {
    return '用户名长度需要在 3–64 个字符之间。'
  }
  if (/\s/.test(username)) {
    return '用户名不能包含空格。'
  }
  if (form.password.length < 8) {
    return '密码至少需要 8 个字符。'
  }
  if (isRegister.value && new TextEncoder().encode(form.password).length > 72) {
    return '密码 UTF-8 长度不能超过 72 字节。'
  }
  if (isRegister.value && form.password !== form.confirmPassword) {
    return '两次输入的密码不一致。'
  }
  return ''
}

function errorText(error) {
  if (error?.status === 401) {
    return '用户名或密码不正确，请检查后重试。'
  }
  if (error?.status === 409) {
    return '这个用户名已经被使用，换一个试试，或直接登录。'
  }
  if (error?.status === 400) {
    const details = Array.isArray(error.data)
      ? error.data
          .map((item) => item?.msg)
          .filter(Boolean)
          .join('；')
      : ''
    return details || error?.message || '输入内容不符合要求。'
  }
  return error?.message || '请求失败，请稍后重试。'
}

async function loginWithDemoFallback(username, password) {
  try {
    return await loginUser(username, password)
  } catch (error) {
    // 演示账号第一次使用时，后端还没有这个用户：自动注册后再登录。
    if (
      error?.status === 401 &&
      username === DEMO_USERNAME &&
      password === DEMO_PASSWORD
    ) {
      try {
        return await registerUser(username, password)
      } catch (registerError) {
        if (registerError?.status === 409) throw error
        throw registerError
      }
    }
    throw error
  }
}

async function submit() {
  if (loading.value) return

  const validation = validate()
  if (validation) {
    errorMessage.value = validation
    return
  }

  loading.value = true
  errorMessage.value = ''

  try {
    const username = form.username.trim()
    if (isRegister.value) {
      await registerUser(username, form.password)
    } else {
      await loginWithDemoFallback(username, form.password)
    }

    const redirect = route.query.redirect
    const target =
      typeof redirect === 'string' && redirect.startsWith('/') && !redirect.startsWith('//')
        ? redirect
        : '/'
    await router.replace(target)
  } catch (error) {
    errorMessage.value = errorText(error)
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
.auth-page {
  min-height: 100vh;
  min-height: 100dvh;
  display: grid;
  grid-template-columns: minmax(0, 1.08fr) minmax(0, 0.92fr);
  background: var(--color-bg);
}

.brand-panel {
  position: relative;
  overflow: hidden;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  min-height: 100vh;
  min-height: 100dvh;
  padding: clamp(28px, 4.2vw, 58px);
  background:
    radial-gradient(circle at 18% 0%, rgba(123, 156, 255, 0.35), transparent 42%),
    linear-gradient(145deg, #0b1634 0%, #14285e 54%, #1f46bf 100%);
  color: #fff;
}

.brand-panel::before {
  content: '';
  position: absolute;
  inset: 0;
  background-image:
    linear-gradient(rgba(255, 255, 255, 0.055) 1px, transparent 1px),
    linear-gradient(90deg, rgba(255, 255, 255, 0.055) 1px, transparent 1px);
  background-size: 48px 48px;
  -webkit-mask-image: linear-gradient(to bottom, #000, transparent 84%);
  mask-image: linear-gradient(to bottom, #000, transparent 84%);
  pointer-events: none;
}

.brand-panel::after {
  content: '';
  position: absolute;
  right: -180px;
  bottom: -200px;
  width: 460px;
  height: 460px;
  border: 1px solid rgba(255, 255, 255, 0.16);
  border-radius: 50%;
  box-shadow:
    0 0 0 46px rgba(255, 255, 255, 0.035),
    0 0 0 92px rgba(255, 255, 255, 0.025),
    0 0 0 138px rgba(255, 255, 255, 0.015);
  pointer-events: none;
}

.brand-top,
.brand-content,
.brand-foot {
  position: relative;
  z-index: 1;
}

.brand-top {
  display: flex;
  align-items: center;
  gap: 12px;
}

.brand-mark {
  display: inline-grid;
  place-items: center;
  flex: none;
  width: 38px;
  height: 38px;
  border-radius: 12px;
  background: linear-gradient(135deg, #91abff, #3b62f1);
  color: #fff;
  font-size: 17px;
  font-weight: 700;
  letter-spacing: -0.03em;
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.35);
}

.brand-name {
  font-size: 15px;
  font-weight: 700;
  letter-spacing: 0.01em;
}

.brand-content {
  max-width: 620px;
  margin: 7vh 0;
}

.eyebrow {
  margin: 0 0 22px;
  color: rgba(255, 255, 255, 0.56);
  font-size: 11.5px;
  font-weight: 600;
  letter-spacing: 0.18em;
}

.brand-content h1 {
  margin: 0;
  font-size: clamp(38px, 4.1vw, 58px);
  font-weight: 700;
  line-height: 1.12;
  letter-spacing: -0.035em;
  text-wrap: balance;
}

.brand-lead {
  max-width: 520px;
  margin: 24px 0 0;
  color: rgba(255, 255, 255, 0.7);
  font-size: 14.5px;
  line-height: 1.85;
}

.brand-points {
  display: grid;
  gap: 18px;
  margin: 40px 0 0;
  padding: 0;
  list-style: none;
}

.brand-points li {
  display: flex;
  gap: 14px;
  align-items: flex-start;
}

.brand-points li > span {
  flex: none;
  min-width: 30px;
  padding-top: 2px;
  color: rgba(255, 255, 255, 0.5);
  font-size: 11px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  letter-spacing: 0.08em;
}

.brand-points strong {
  display: block;
  margin-bottom: 4px;
  color: #fff;
  font-size: 13.5px;
  font-weight: 600;
}

.brand-points p {
  margin: 0;
  color: rgba(255, 255, 255, 0.56);
  font-size: 12.5px;
  line-height: 1.7;
}

.brand-foot {
  margin: 0;
  color: rgba(255, 255, 255, 0.4);
  font-size: 11.5px;
  letter-spacing: 0.02em;
}

.form-panel {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 32px clamp(22px, 4vw, 56px) 60px;
  background:
    radial-gradient(circle at 90% 8%, #edf2ff, transparent 38%),
    #fff;
}

.form-card {
  position: relative;
  z-index: 1;
  width: min(100%, 410px);
}

.mobile-brand {
  display: none;
  align-items: center;
  gap: 10px;
  margin-bottom: 28px;
  color: var(--color-ink);
  font-size: 15px;
  font-weight: 700;
}

.mobile-brand .brand-mark {
  width: 34px;
  height: 34px;
  border-radius: 11px;
  font-size: 15px;
}

.form-kicker {
  margin: 0 0 12px;
  color: var(--color-primary);
  font-size: 11.5px;
  font-weight: 700;
  letter-spacing: 0.16em;
}

.form-head h2 {
  margin: 0 0 12px;
  color: var(--color-ink);
  font-size: clamp(28px, 3.2vw, 38px);
  font-weight: 700;
  line-height: 1.2;
  letter-spacing: -0.035em;
}

.form-subtitle {
  margin: 0 0 28px;
  color: var(--color-muted);
  font-size: 13.5px;
  line-height: 1.8;
}

.form {
  display: grid;
  gap: 16px;
}

.field {
  display: grid;
  gap: 8px;
}

.field > label {
  color: #4f5f7d;
  font-size: 12.5px;
  font-weight: 600;
}

.field input {
  width: 100%;
  height: 48px;
  padding: 0 14px;
  border: 1px solid #dfe6f3;
  border-radius: 12px;
  outline: none;
  background: #f8faff;
  color: var(--color-ink);
  font-size: 14px;
  transition:
    border-color 0.18s ease,
    background-color 0.18s ease,
    box-shadow 0.18s ease;
}

.field input:hover {
  border-color: #c8d5ef;
}

.field input:focus {
  border-color: #8aa2ff;
  background: #fff;
  box-shadow: 0 0 0 4px rgba(47, 91, 234, 0.1);
}

.field input::placeholder {
  color: #a6b0c4;
}

.field input:disabled {
  cursor: not-allowed;
  opacity: 0.65;
}

.password-wrap {
  position: relative;
}

.password-wrap input {
  padding-right: 58px;
}

.visibility-button {
  position: absolute;
  top: 50%;
  right: 8px;
  padding: 6px 8px;
  border: none;
  border-radius: 8px;
  background: transparent;
  color: var(--color-primary);
  font-size: 12px;
  font-weight: 600;
  transform: translateY(-50%);
}

.visibility-button:hover {
  background: var(--color-primary-soft);
}

.form-error {
  margin: 0;
  padding: 10px 12px;
  border: 1px solid #ffdada;
  border-radius: 10px;
  background: #fff4f4;
  color: #a53a3a;
  font-size: 12.5px;
  line-height: 1.65;
}

.submit-button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  height: 50px;
  margin-top: 4px;
  border: none;
  border-radius: 12px;
  background: linear-gradient(135deg, #5276ff, #2f5bea);
  color: #fff;
  font-size: 14px;
  font-weight: 700;
  box-shadow: 0 10px 22px rgba(47, 91, 234, 0.24);
  transition:
    transform 0.18s ease,
    box-shadow 0.18s ease,
    opacity 0.18s ease;
}

.submit-button:hover:not(:disabled) {
  transform: translateY(-1px);
  box-shadow: 0 14px 26px rgba(47, 91, 234, 0.28);
}

.submit-button:active:not(:disabled) {
  transform: translateY(0);
}

.submit-button:disabled {
  cursor: not-allowed;
  opacity: 0.68;
  box-shadow: none;
}

.button-spinner {
  width: 14px;
  height: 14px;
  border: 2px solid rgba(255, 255, 255, 0.35);
  border-top-color: #fff;
  border-radius: 50%;
  animation: spin 0.8s linear infinite;
}

.divider {
  display: flex;
  align-items: center;
  gap: 12px;
  margin: 20px 0 16px;
  color: #a1acc0;
  font-size: 11.5px;
}

.divider::before,
.divider::after {
  content: '';
  flex: 1;
  height: 1px;
  background: #e9eef8;
}

.demo-button {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  width: 100%;
  min-height: 44px;
  padding: 10px 14px;
  border: 1px solid #dfe7f7;
  border-radius: 12px;
  background: #f8faff;
  color: #44516d;
  font-size: 12.5px;
  transition:
    border-color 0.18s ease,
    background-color 0.18s ease;
}

.demo-button span {
  color: var(--color-primary);
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
  font-size: 11.5px;
}

.demo-button:hover:not(:disabled) {
  border-color: #bdcfff;
  background: #f1f5ff;
}

.demo-button:disabled {
  cursor: not-allowed;
  opacity: 0.62;
}

.form-switch {
  margin: 22px 0 0;
  color: var(--color-muted);
  font-size: 12.5px;
  line-height: 1.6;
  text-align: center;
}

.text-button {
  padding: 0 2px;
  border: none;
  background: none;
  color: var(--color-primary);
  font-size: inherit;
  font-weight: 700;
  text-decoration: underline;
  text-underline-offset: 3px;
}

.text-button:disabled {
  cursor: not-allowed;
  opacity: 0.6;
}

.form-note {
  margin: 18px 0 0;
  color: #a0acc1;
  font-size: 11px;
  line-height: 1.7;
}

.copyright {
  position: absolute;
  bottom: 22px;
  margin: 0;
  color: #a6b2c6;
  font-size: 11px;
}

@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}

@media (max-width: 1080px) {
  .brand-panel {
    padding: 34px 32px;
  }

  .brand-content h1 {
    font-size: clamp(34px, 4vw, 48px);
  }

  .brand-points {
    display: none;
  }
}

@media (max-width: 960px) {
  .auth-page {
    grid-template-columns: 1fr;
  }

  .brand-panel {
    display: none;
  }

  .form-panel {
    min-height: 100vh;
    min-height: 100dvh;
    padding: 36px 22px 52px;
  }

  .form-card {
    padding: 32px 30px;
    border: 1px solid #e2e9f7;
    border-radius: 24px;
    background: rgba(255, 255, 255, 0.92);
    box-shadow: var(--shadow-md);
  }

  .mobile-brand {
    display: flex;
  }

  .copyright {
    display: none;
  }
}

@media (max-width: 480px) {
  .form-panel {
    padding: 18px 14px 32px;
  }

  .form-card {
    padding: 26px 20px;
  }

  .form-head h2 {
    font-size: 27px;
  }

  .form-note {
    display: none;
  }

  .demo-button {
    flex-wrap: wrap;
    gap: 2px 8px;
  }
}

@media (prefers-reduced-motion: reduce) {
  .button-spinner {
    animation-duration: 2s;
  }

  .submit-button {
    transition: none;
  }
}
</style>
