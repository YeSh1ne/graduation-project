<template>
  <div class="chat-shell">
    <div class="chat-layout" :class="{ 'sidebar-open': sidebarOpen }">
      <aside
        id="session-sidebar"
        class="sidebar"
        aria-label="会话列表"
        v-bind="sidebarAttrs"
      >
        <div class="sidebar-head">
          <div class="brand-lockup">
            <span class="brand-mark">A</span>
            <div>
              <strong>Agent Studio</strong>
              <span>商业资讯 · 客户服务</span>
            </div>
          </div>
          <button
            type="button"
            class="icon-button"
            title="退出登录"
            aria-label="退出登录"
            @click="handleLogout"
          >
            <svg
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              stroke-width="1.8"
              stroke-linecap="round"
              stroke-linejoin="round"
              aria-hidden="true"
            >
              <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4" />
              <path d="m16 17 5-5-5-5" />
              <path d="M21 12H9" />
            </svg>
          </button>
        </div>

        <div class="sidebar-actions">
          <button
            type="button"
            class="new-session-button"
            :disabled="busy"
            aria-label="新建会话"
            @click="createSession"
          >
            <svg
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              stroke-width="1.8"
              stroke-linecap="round"
              aria-hidden="true"
            >
              <path d="M12 5v14M5 12h14" />
            </svg>
            新建会话
          </button>
        </div>

        <router-link class="subscription-entry" :to="{ name: 'subscriptions' }">
          <span class="subscription-entry-icon" aria-hidden="true">
            <svg
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              stroke-width="1.8"
              stroke-linecap="round"
              stroke-linejoin="round"
            >
              <path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9" />
              <path d="M10 21h4" />
            </svg>
          </span>
          <span class="subscription-entry-copy">
            <strong>订阅推送</strong>
            <small>定时摘要 · 飞书机器人</small>
          </span>
          <svg
            class="subscription-entry-arrow"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="1.8"
            stroke-linecap="round"
            stroke-linejoin="round"
            aria-hidden="true"
          >
            <path d="m9 18 6-6-6-6" />
          </svg>
        </router-link>

        <router-link class="subscription-entry" :to="{ name: 'account' }">
          <span class="subscription-entry-icon" aria-hidden="true">
            <svg
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              stroke-width="1.8"
              stroke-linecap="round"
              stroke-linejoin="round"
            >
              <rect x="2.5" y="5.5" width="19" height="13" rx="3" />
              <path d="M2.5 10h19" />
              <path d="M16 15h2" />
            </svg>
          </span>
          <span class="subscription-entry-copy">
            <strong>账户与额度</strong>
            <small>Token 余额 · 流水</small>
          </span>
          <svg
            class="subscription-entry-arrow"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="1.8"
            stroke-linecap="round"
            stroke-linejoin="round"
            aria-hidden="true"
          >
            <path d="m9 18 6-6-6-6" />
          </svg>
        </router-link>

        <router-link v-if="isAdmin" class="subscription-entry" :to="{ name: 'skills' }">
          <span class="subscription-entry-icon" aria-hidden="true">
            <svg
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              stroke-width="1.8"
              stroke-linecap="round"
              stroke-linejoin="round"
            >
              <path d="M12 3 3 8l9 5 9-5-9-5Z" />
              <path d="m3 13 9 5 9-5" />
              <path d="m3 18 9 5 9-5" />
            </svg>
          </span>
          <span class="subscription-entry-copy">
            <strong>Skill 管理</strong>
            <small>动态安装 · 角色权限</small>
          </span>
          <svg
            class="subscription-entry-arrow"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="1.8"
            stroke-linecap="round"
            stroke-linejoin="round"
            aria-hidden="true"
          >
            <path d="m9 18 6-6-6-6" />
          </svg>
        </router-link>

        <router-link v-if="isAdmin" class="subscription-entry" :to="{ name: 'workflows' }">
          <span class="subscription-entry-icon" aria-hidden="true">
            <svg
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              stroke-width="1.8"
              stroke-linecap="round"
              stroke-linejoin="round"
            >
              <rect x="3" y="4" width="6" height="5" rx="1" />
              <rect x="15" y="4" width="6" height="5" rx="1" />
              <rect x="9" y="15" width="6" height="5" rx="1" />
              <path d="M6 9v3h12V9M12 12v3" />
            </svg>
          </span>
          <span class="subscription-entry-copy">
            <strong>工作流管理</strong>
            <small>定义 · 版本 · 执行记录</small>
          </span>
          <svg
            class="subscription-entry-arrow"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="1.8"
            stroke-linecap="round"
            stroke-linejoin="round"
            aria-hidden="true"
          >
            <path d="m9 18 6-6-6-6" />
          </svg>
        </router-link>

        <div class="session-tabs" role="tablist" aria-label="会话分类">
          <button
            type="button"
            class="session-tab"
            :class="{ 'is-active': sidebarTab === 'active' }"
            role="tab"
            :aria-selected="sidebarTab === 'active'"
            @click="switchSidebarTab('active')"
          >
            最近会话
            <span class="session-count">{{ sessions.length }}</span>
          </button>
          <button
            type="button"
            class="session-tab"
            :class="{ 'is-active': sidebarTab === 'archived' }"
            role="tab"
            :aria-selected="sidebarTab === 'archived'"
            @click="switchSidebarTab('archived')"
          >
            已归档
            <span v-if="archivedLoaded" class="session-count">{{ archivedTotal }}</span>
          </button>
        </div>

        <div v-if="sidebarTab === 'active'" class="session-list" role="list">
          <div v-if="sessionsLoading" class="sidebar-state">正在加载会话…</div>
          <div v-else-if="!sessions.length" class="sidebar-empty">
            还没有会话
            <span>点击“新建会话”开始第一次提问。</span>
          </div>
          <template v-else>
            <div
              v-for="session in sessions"
              :key="session.id"
              class="session-item"
              :class="{ 'is-active': session.id === activeSessionId }"
              role="listitem"
            >
              <button
                type="button"
                class="session-main"
                :disabled="busy"
                :title="session.title || '新会话'"
                @click="selectSession(session.id)"
              >
                <span class="session-title">{{ session.title || '新会话' }}</span>
                <span class="session-meta">{{ formatCompactTime(session.updated_at) }}</span>
              </button>
              <button
                type="button"
                class="session-archive"
                title="归档会话"
                :aria-label="`归档会话 ${session.title || '新会话'}`"
                :disabled="busy || Boolean(archivingSessionId)"
                @click="requestArchive(session)"
              >
                <svg
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  stroke-width="1.8"
                  stroke-linecap="round"
                  stroke-linejoin="round"
                  aria-hidden="true"
                >
                  <path d="M3 7h18v13H3z" />
                  <path d="M3 7l2-3h14l2 3" />
                  <path d="M9 11h6" />
                </svg>
              </button>
            </div>
          </template>
        </div>

        <div v-else class="session-list" role="list">
          <div v-if="archivedLoading" class="sidebar-state">正在加载已归档会话…</div>
          <div v-else-if="!archivedSessions.length" class="sidebar-empty">
            暂无已归档会话
            <span>归档后的会话会出现在这里，可查看或恢复。</span>
          </div>
          <template v-else>
            <div
              v-for="session in archivedSessions"
              :key="session.id"
              class="session-item session-item--archived"
              :class="{ 'is-active': session.id === activeSessionId }"
              role="listitem"
            >
              <button
                type="button"
                class="session-main"
                :disabled="busy"
                :title="session.title || '新会话'"
                @click="selectSession(session.id)"
              >
                <span class="session-title">{{ session.title || '新会话' }}</span>
                <span class="session-meta">已归档 · {{ formatCompactTime(session.updated_at) }}</span>
              </button>
              <button
                type="button"
                class="session-restore"
                :title="`恢复会话 ${session.title || '新会话'}`"
                :aria-label="`恢复会话 ${session.title || '新会话'}`"
                :disabled="Boolean(restoringSessionId)"
                @click="restoreSession(session)"
              >
                {{ restoringSessionId === session.id ? '…' : '恢复' }}
              </button>
            </div>
          </template>
        </div>

        <div class="sidebar-footer">
          <div class="user-card">
            <span class="user-avatar">{{ userInitial }}</span>
            <div class="user-meta">
              <strong>{{ displayName }}</strong>
              <span>{{ roleName }}</span>
            </div>
          </div>
          <p class="sidebar-hint">JWT 会话已启用 · 本机演示环境</p>
        </div>
      </aside>

      <button
        v-if="sidebarOpen"
        type="button"
        class="sidebar-scrim"
        aria-label="关闭会话列表"
        @click="sidebarOpen = false"
      ></button>

      <main class="chat-main">
        <header class="chat-header">
          <div class="header-left">
            <button
              type="button"
              class="menu-button"
              aria-label="打开会话列表"
              aria-controls="session-sidebar"
              :aria-expanded="sidebarOpen"
              @click="sidebarOpen = true"
            >
              <svg
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                stroke-width="1.8"
                stroke-linecap="round"
                aria-hidden="true"
              >
                <path d="M4 7h16M4 12h16M4 17h16" />
              </svg>
            </button>
            <div class="conversation-heading">
              <h1>{{ pageTitle }}</h1>
              <p>{{ headerSubtitle }}</p>
            </div>
          </div>

          <div class="header-actions">
            <span
              class="status-pill"
              :class="{ 'status-pill--busy': streaming || messagesLoading || sessionsLoading }"
            >
              <span class="status-dot" aria-hidden="true"></span>{{ statusLabel }}
            </span>
            <button
              type="button"
              class="new-session-button new-session-button--light"
              :disabled="busy"
              aria-label="新建会话"
              @click="createSession"
            >
              <svg
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                stroke-width="1.8"
                stroke-linecap="round"
                aria-hidden="true"
              >
                <path d="M12 5v14M5 12h14" />
              </svg>
              <span>新建会话</span>
            </button>
          </div>
        </header>

        <section ref="messageScroller" class="message-scroller">
          <div v-if="messagesLoading" class="page-state">正在加载对话记录…</div>

          <div v-else-if="messages.length" class="message-list">
            <ChatMessage
              v-for="message in messages"
              :key="message._key"
              :message="message"
              :streaming="Boolean(message._streaming)"
              :confirmable="isConfirmable(message)"
              @agent-confirm="sendAgentConfirm"
            />
          </div>

          <div v-else class="empty-chat">
            <div class="empty-orbit" aria-hidden="true"><span></span></div>
            <p class="empty-kicker">ONLINE · KNOWLEDGE READY</p>
            <h2>{{ isArchivedSession ? '该归档会话暂无消息' : '今天想查点什么？' }}</h2>
            <p class="empty-lead">
              {{
                isArchivedSession
                  ? '你可以在左侧“已归档”列表中恢复该会话后继续使用。'
                  : '向知识库提问，回答会附带检索到的资料和来源。也可以从下面的推荐问题开始。'
              }}
            </p>
            <div v-if="!isArchivedSession" class="prompt-list">
              <button
                v-for="(prompt, index) in samplePrompts"
                :key="prompt"
                type="button"
                class="prompt-card"
                :disabled="busy || isArchivedSession"
                @click="sendSample(prompt)"
              >
                <span class="prompt-number">0{{ index + 1 }}</span>
                <span>{{ prompt }}</span>
                <svg
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  stroke-width="1.8"
                  stroke-linecap="round"
                  stroke-linejoin="round"
                  aria-hidden="true"
                >
                  <path d="M5 12h14" />
                  <path d="m13 6 6 6-6 6" />
                </svg>
              </button>
            </div>
          </div>
        </section>

        <footer class="composer-area" :class="{ 'composer-area--archived': isArchivedSession }">
          <div v-if="isArchivedSession" class="archived-notice">
            <div class="archived-notice-copy">
              <strong>已归档会话</strong>
              <span>当前为只读查看，恢复后才能继续提问。</span>
            </div>
            <button
              type="button"
              class="archived-restore-button"
              :disabled="Boolean(restoringSessionId)"
              @click="restoreSession(activeSession)"
            >
              {{ restoringSessionId === activeSessionId ? '恢复中…' : '恢复会话' }}
            </button>
          </div>
          <form v-else class="composer" @submit.prevent="submitMessage">
            <div class="composer-top">
              <label class="agent-toggle" :class="{ 'is-on': agentMode, 'is-disabled': streaming }">
                <input
                  v-model="agentMode"
                  type="checkbox"
                  class="agent-toggle-input"
                  :disabled="streaming"
                />
                <span class="agent-toggle-track" aria-hidden="true">
                  <span class="agent-toggle-thumb"></span>
                </span>
                <span class="agent-toggle-copy">智能体模式</span>
                <small>工具调用 · 写操作确认</small>
              </label>
              <span v-if="streaming" class="stop-hint">正在生成，可随时停止。</span>
            </div>

            <div class="composer-input-row">
              <textarea
                ref="textareaRef"
                v-model="draft"
                rows="1"
                maxlength="4000"
                :disabled="busy"
                placeholder="问点什么，例如：最近人工智能行业有哪些重要融资事件？"
                aria-label="输入问题"
                @input="resizeTextarea"
                @keydown="onComposerKeydown"
              ></textarea>

              <button
                v-if="streaming"
                type="button"
                class="send-button send-button--stop"
                aria-label="停止生成"
                @click="stopGeneration"
              >
                <svg viewBox="0 0 24 24" aria-hidden="true">
                  <rect x="7" y="7" width="10" height="10" rx="2" fill="currentColor" />
                </svg>
                停止
              </button>
              <button
                v-else
                type="submit"
                class="send-button"
                :disabled="!canSend"
                aria-label="发送问题"
              >
                <svg
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  stroke-width="1.8"
                  stroke-linecap="round"
                  stroke-linejoin="round"
                  aria-hidden="true"
                >
                  <path d="m4 12 16-8-5 16-3.5-6.5L4 12Z" />
                </svg>
              </button>
            </div>

            <div class="composer-foot">
              <span>Enter 发送 · Shift + Enter 换行</span>
              <span>{{ draft.length }}/4000</span>
            </div>
          </form>
          <p v-if="errorMessage" class="banner-error" role="alert">{{ errorMessage }}</p>
        </footer>
      </main>
    </div>

    <div
      v-if="archiveTarget"
      class="archive-overlay"
      role="presentation"
      @click.self="cancelArchive"
    >
      <div
        class="archive-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="archive-dialog-title"
      >
        <h2 id="archive-dialog-title">归档会话</h2>
        <p>
          确定归档会话“{{ archiveTarget.title || '新会话' }}”吗？归档后会从“最近会话”移入“已归档”，可随时查看或恢复。
        </p>
        <div class="archive-dialog-actions">
          <button
            type="button"
            class="archive-dialog-button archive-dialog-cancel"
            :disabled="Boolean(archivingSessionId)"
            @click="cancelArchive"
          >
            取消
          </button>
          <button
            type="button"
            class="archive-dialog-button archive-dialog-confirm"
            :disabled="Boolean(archivingSessionId)"
            @click="confirmArchive"
          >
            {{ archivingSessionId ? '归档中…' : '确定归档' }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import ChatMessage from '../components/ChatMessage.vue'
import { agentApi } from '../api/agent'
import { streamChat } from '../api/chat'
import { sessionsApi } from '../api/sessions'
import { auth, logoutUser } from '../stores/auth'
import { formatCompactTime, formatDateTime } from '../utils/format'

const router = useRouter()

const sessions = ref([])
const sessionsLoading = ref(false)
const activeSessionId = ref(null)
const messages = ref([])
const messagesLoading = ref(false)
const draft = ref('')
const streaming = ref(false)
const agentMode = ref(false)
const agentRunning = ref(false)
const sidebarOpen = ref(false)
const sidebarTab = ref('active')
const archiveTarget = ref(null)
const archivingSessionId = ref(null)
const restoringSessionId = ref(null)
const archivedSessions = ref([])
const archivedLoading = ref(false)
const archivedLoaded = ref(false)
const archivedTotal = ref(0)
const errorMessage = ref('')
const messageScroller = ref(null)
const textareaRef = ref(null)
const isMobile = ref(
  typeof window !== 'undefined' && window.matchMedia('(max-width: 860px)').matches,
)

let abortController = null
let mobileMediaQuery = null
let sessionsRequestSeq = 0
let archivedRequestSeq = 0

const samplePrompts = [
  '最近人工智能行业有哪些重要融资事件？',
  '新能源汽车行业最近有什么动态？',
  '消费市场最近有哪些新趋势？',
  '跨境电商和出海营销最近有哪些动态？',
]

const busy = computed(
  () => streaming.value || agentRunning.value || messagesLoading.value || sessionsLoading.value,
)

const canSend = computed(
  () =>
    !busy.value &&
    !isArchivedSession.value &&
    draft.value.trim().length > 0 &&
    draft.value.length <= 4000,
)

const activeSession = computed(
  () =>
    sessions.value.find((session) => session.id === activeSessionId.value) ||
    archivedSessions.value.find((session) => session.id === activeSessionId.value) ||
    null,
)

const isArchivedSession = computed(() => activeSession.value?.status === 'ARCHIVED')

const pageTitle = computed(() => activeSession.value?.title || '新的对话')

const headerSubtitle = computed(() => {
  if (isArchivedSession.value) {
    return `已归档 · 更新于 ${formatDateTime(activeSession.value?.updated_at)}`
  }
  if (agentMode.value) {
    return '智能体模式：自动路由并调用工具，写操作会先确认'
  }
  if (activeSession.value) {
    return `更新于 ${formatDateTime(activeSession.value.updated_at)}`
  }
  return '直接提问，回答会附带知识库引用'
})

const latestPendingKey = computed(() => {
  const last = messages.value[messages.value.length - 1]
  if (
    last?.role === 'assistant' &&
    last.agentRun?.status === 'WAITING_CONFIRMATION' &&
    last.agentRun?.state?.pending
  ) {
    return last._key
  }
  return null
})

const statusLabel = computed(() => {
  if (streaming.value) return '生成中'
  if (messagesLoading.value || sessionsLoading.value) return '读取中'
  if (isArchivedSession.value) return '已归档'
  return '就绪'
})

const displayName = computed(() => auth.user?.username || 'demo')
const isAdmin = computed(() => auth.user?.role === 'ADMIN')

const userInitial = computed(() => displayName.value.slice(0, 1).toUpperCase())

const roleName = computed(() => {
  const role = String(auth.user?.role || '').toLowerCase()
  if (role === 'admin') return '管理员'
  return '普通用户'
})

const sidebarAttrs = computed(() => {
  if (isMobile.value && !sidebarOpen.value) {
    return { inert: '', 'aria-hidden': 'true' }
  }
  return {}
})

function createTempKey(prefix) {
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`
}

function resizeTextarea() {
  const el = textareaRef.value
  if (!el) return
  el.style.height = 'auto'
  el.style.height = `${Math.min(el.scrollHeight, 180)}px`
}

function focusComposer() {
  nextTick(() => textareaRef.value?.focus())
}

function scrollToBottom(smooth = false) {
  nextTick(() => {
    const el = messageScroller.value
    if (!el) return
    el.scrollTo({ top: el.scrollHeight, behavior: smooth ? 'smooth' : 'auto' })
  })
}

function normalizeMessage(message) {
  const agentCall = (Array.isArray(message.tool_calls) ? message.tool_calls : []).find(
    (item) => item?.tool === 'agent',
  )
  const agentRun = agentCall
    ? {
        run_id: agentCall.agent_run_id,
        status: agentCall.status,
        intent: agentCall.intent,
        conversation_id: message.conversation_id,
        state: {
          steps: Array.isArray(agentCall.steps) ? agentCall.steps : [],
          pending: agentCall.pending || null,
          workflow_run_id: agentCall.workflow_run_id || null,
          subscription_id: agentCall.subscription_id || null,
          delivery_id: agentCall.delivery_id || null,
        },
      }
    : null
  return {
    ...message,
    agentRun,
    citations: Array.isArray(message.citations) ? message.citations : [],
    _key: `message-${message.id ?? createTempKey('m')}`,
    _streaming: false,
  }
}

function isConfirmable(message) {
  return (
    !busy.value &&
    !isArchivedSession.value &&
    latestPendingKey.value === message._key
  )
}

function sendAgentConfirm(decision) {
  if (busy.value) return
  sendQuestion(decision, { forceAgent: true })
}

function handleAuthError(error) {
  if (error?.status !== 401) return false
  stopGeneration()
  logoutUser()
  router.replace({ name: 'login', query: { expired: '1' } })
  return true
}

function handleViewportChange(event) {
  isMobile.value = event.matches
  if (!event.matches) sidebarOpen.value = false
}

function handleEscape(event) {
  if (event.key !== 'Escape') return
  if (archiveTarget.value) {
    cancelArchive()
    return
  }
  sidebarOpen.value = false
}

async function refreshSessionsSilently() {
  const seq = ++sessionsRequestSeq
  try {
    const data = await sessionsApi.list({ page: 1, pageSize: 100, includeArchived: false })
    // 丢弃早于归档或其他刷新发出的过期响应，避免已归档会话被旧列表“复活”。
    if (seq !== sessionsRequestSeq) return
    sessions.value = data?.items || []
  } catch (error) {
    if (handleAuthError(error)) return
    // 列表刷新失败不打断正在进行的回答。
  }
}

async function loadSessions(autoSelect = false) {
  const seq = ++sessionsRequestSeq
  sessionsLoading.value = true
  try {
    const data = await sessionsApi.list({ page: 1, pageSize: 100, includeArchived: false })
    if (seq !== sessionsRequestSeq) return
    sessions.value = data?.items || []

    if (activeSessionId.value && !sessions.value.some((item) => item.id === activeSessionId.value)) {
      activeSessionId.value = null
      messages.value = []
    }

    if (autoSelect && !activeSessionId.value && sessions.value.length) {
      await selectSession(sessions.value[0].id, { force: true })
    }
  } catch (error) {
    if (handleAuthError(error)) return
    errorMessage.value = error?.message || '加载会话列表失败，请稍后重试。'
  } finally {
    sessionsLoading.value = false
  }
}

async function loadMessages(conversationId) {
  messagesLoading.value = true
  errorMessage.value = ''
  try {
    const data = await sessionsApi.messages(conversationId, { page: 1, pageSize: 100 })
    messages.value = (data?.items || []).map(normalizeMessage)
    scrollToBottom()
  } catch (error) {
    if (handleAuthError(error)) return
    messages.value = []
    errorMessage.value = error?.message || '加载对话记录失败，请稍后重试。'
  } finally {
    messagesLoading.value = false
  }
}

async function loadArchivedSessions() {
  const seq = ++archivedRequestSeq
  archivedLoading.value = true
  try {
    const data = await sessionsApi.list({
      page: 1,
      pageSize: 100,
      status: 'ARCHIVED',
    })
    if (seq !== archivedRequestSeq) return
    archivedSessions.value = data?.items || []
    archivedTotal.value = Number.isFinite(Number(data?.total))
      ? Number(data.total)
      : archivedSessions.value.length
    archivedLoaded.value = true
  } catch (error) {
    if (handleAuthError(error)) return
    errorMessage.value = error?.message || '加载已归档会话失败，请稍后重试。'
  } finally {
    if (seq === archivedRequestSeq) archivedLoading.value = false
  }
}

function switchSidebarTab(tab) {
  sidebarTab.value = tab
  if (tab === 'archived' && !archivedLoaded.value && !archivedLoading.value) {
    loadArchivedSessions()
  }
}

async function selectSession(conversationId, { force = false } = {}) {
  if (!force && busy.value) return
  activeSessionId.value = conversationId
  sidebarOpen.value = false
  errorMessage.value = ''
  await loadMessages(conversationId)
  if (!isArchivedSession.value) focusComposer()
}

function createSession() {
  if (busy.value) return
  activeSessionId.value = null
  messages.value = []
  draft.value = ''
  errorMessage.value = ''
  sidebarTab.value = 'active'
  sidebarOpen.value = false
  nextTick(() => {
    resizeTextarea()
    textareaRef.value?.focus()
  })
}

function requestArchive(session) {
  if (busy.value || archivingSessionId.value !== null) return
  archiveTarget.value = session
}

function cancelArchive() {
  if (archivingSessionId.value !== null) return
  archiveTarget.value = null
}

async function confirmArchive() {
  const session = archiveTarget.value
  if (!session || busy.value || archivingSessionId.value !== null) return

  archivingSessionId.value = session.id
  errorMessage.value = ''
  try {
    const archived = await sessionsApi.archive(session.id)
    // 使归档前发出的会话列表请求失效，防止旧响应把已归档会话重新放回列表。
    sessionsRequestSeq += 1
    sessions.value = sessions.value.filter((item) => item.id !== session.id)
    if (archivedLoaded.value) {
      archivedSessions.value = [
        { ...session, ...(archived || {}), status: 'ARCHIVED' },
        ...archivedSessions.value.filter((item) => item.id !== session.id),
      ]
      archivedTotal.value = Math.max(archivedTotal.value + 1, archivedSessions.value.length)
    }
    if (activeSessionId.value === session.id) {
      activeSessionId.value = null
      messages.value = []
      errorMessage.value = ''
    }
    archiveTarget.value = null
    sidebarOpen.value = false
  } catch (error) {
    if (handleAuthError(error)) return
    errorMessage.value = error?.message || '归档会话失败，请稍后重试。'
    archiveTarget.value = null
  } finally {
    archivingSessionId.value = null
  }
}

async function restoreSession(session) {
  if (!session || restoringSessionId.value !== null) return
  restoringSessionId.value = session.id
  errorMessage.value = ''
  try {
    const restored = await sessionsApi.restore(session.id)
    archivedRequestSeq += 1
    archivedSessions.value = archivedSessions.value.filter((item) => item.id !== session.id)
    archivedTotal.value = Math.max(archivedSessions.value.length, archivedTotal.value - 1)
    sessionsRequestSeq += 1
    sessions.value = [
      { ...session, ...(restored || {}), status: 'ACTIVE' },
      ...sessions.value.filter((item) => item.id !== session.id),
    ]
    sidebarTab.value = 'active'
    if (activeSessionId.value === session.id) {
      nextTick(() => focusComposer())
    }
    // 后台同步会话排序；即使失败，本地已恢复会话仍可继续使用。
    refreshSessionsSilently()
  } catch (error) {
    if (handleAuthError(error)) return
    errorMessage.value = error?.message || '恢复会话失败，请稍后重试。'
  } finally {
    restoringSessionId.value = null
  }
}

function stopGeneration() {
  if (!streaming.value) return
  abortController?.abort()
}

function handleLogout() {
  stopGeneration()
  logoutUser()
  router.replace({ name: 'login' })
}

function onComposerKeydown(event) {
  if (event.key !== 'Enter' || event.shiftKey || event.isComposing) return
  event.preventDefault()
  if (canSend.value) submitMessage()
}

function submitMessage() {
  if (!canSend.value) return
  sendQuestion(draft.value)
}

function sendSample(prompt) {
  if (busy.value) return
  sendQuestion(prompt)
}

function sendQuestion(rawText, { forceAgent = false } = {}) {
  if (isArchivedSession.value) return
  if (agentMode.value || forceAgent) {
    sendAgentQuestion(rawText)
    return
  }
  sendStreamQuestion(rawText)
}

async function sendAgentQuestion(rawText) {
  const text = (rawText ?? '').trim()
  if (!text || busy.value) return
  if (text.length > 4000) {
    errorMessage.value = '单条问题不能超过 4000 个字符。'
    return
  }
  errorMessage.value = ''
  draft.value = ''
  await nextTick()
  resizeTextarea()

  const userKey = createTempKey('user')
  const assistantKey = createTempKey('assistant')
  const now = new Date().toISOString()
  messages.value.push(
    {
      id: null,
      role: 'user',
      content: text,
      citations: [],
      created_at: now,
      _key: userKey,
      _streaming: false,
    },
    {
      id: null,
      role: 'assistant',
      content: '',
      citations: [],
      created_at: now,
      _key: assistantKey,
      _streaming: true,
      agentRun: null,
    },
  )

  const assistantOf = () => messages.value.find((message) => message._key === assistantKey)
  streaming.value = true
  agentRunning.value = true
  scrollToBottom(true)
  const controller = new AbortController()
  abortController = controller
  let seenConversationId = null
  let authFailed = false

  try {
    const data = await agentApi.run(
      {
        message: text,
        conversation_id: activeSessionId.value,
        confirm: false,
      },
      { signal: controller.signal },
    )
    const assistant = assistantOf()
    if (assistant) {
      const usage = data?.state?.usage || {}
      assistant.content = data?.state?.answer || ''
      assistant.citations = Array.isArray(data?.state?.citations) ? data.state.citations : []
      assistant.trace_id = data?.trace_id || ''
      assistant.prompt_tokens = usage.prompt_tokens ?? null
      assistant.completion_tokens = usage.completion_tokens ?? null
      assistant.agentRun = data
      assistant.finish_reason = data?.status === 'SUCCEEDED' ? 'stop' : data?.status || ''
      if (data?.status === 'FAILED') {
        assistant.error = data?.state?.answer || 'Agent 执行失败，请稍后重试。'
      }
    }
    if (typeof data?.conversation_id === 'number') {
      seenConversationId = data.conversation_id
      if (!activeSessionId.value) {
        activeSessionId.value = data.conversation_id
        refreshSessionsSilently()
      }
    }
  } catch (error) {
    const assistant = assistantOf()
    if (error?.name === 'AbortError') {
      if (assistant) {
        assistant.finish_reason = 'cancel'
        if (!assistant.content && !assistant.error) assistant.error = '已停止等待。'
      }
    } else if (handleAuthError(error)) {
      authFailed = true
    } else if (assistant) {
      assistant.error = error?.message || 'Agent 请求失败，请稍后重试。'
      assistant.error_code = error?.code ?? ''
      assistant.trace_id = error?.trace_id || assistant.trace_id
    } else {
      errorMessage.value = error?.message || '发送失败，请稍后重试。'
    }
  } finally {
    const assistant = assistantOf()
    if (assistant) assistant._streaming = false
    streaming.value = false
    agentRunning.value = false
    abortController = null
    if (seenConversationId && !authFailed) {
      refreshSessionsSilently()
    }
    scrollToBottom()
  }
}

async function sendStreamQuestion(rawText) {
  const text = (rawText ?? '').trim()
  if (!text || busy.value) return
  if (text.length > 4000) {
    errorMessage.value = '单条问题不能超过 4000 个字符。'
    return
  }

  errorMessage.value = ''
  draft.value = ''
  await nextTick()
  resizeTextarea()

  const userKey = createTempKey('user')
  const assistantKey = createTempKey('assistant')
  const now = new Date().toISOString()

  messages.value.push(
    {
      id: null,
      role: 'user',
      content: text,
      citations: [],
      created_at: now,
      _key: userKey,
      _streaming: false,
    },
    {
      id: null,
      role: 'assistant',
      content: '',
      citations: [],
      created_at: now,
      _key: assistantKey,
      _streaming: true,
    },
  )

  const userOf = () => messages.value.find((message) => message._key === userKey)
  const assistantOf = () => messages.value.find((message) => message._key === assistantKey)

  streaming.value = true
  scrollToBottom(true)

  const controller = new AbortController()
  abortController = controller
  let seenConversationId = null
  let doneReceived = false
  let authFailed = false

  try {
    await streamChat(
      {
        conversation_id: activeSessionId.value,
        message: text,
        workflow_id: null,
        client_request_id: createTempKey('client'),
      },
      {
        signal: controller.signal,
        onEvent(event, data) {
          const assistant = assistantOf()
          if (!assistant) return

          if (event === 'start') {
            if (typeof data?.conversation_id === 'number') {
              seenConversationId = data.conversation_id
              if (!activeSessionId.value) {
                activeSessionId.value = data.conversation_id
                refreshSessionsSilently()
              }
            }
            if (data?.assistant_message_id) assistant.id = data.assistant_message_id
            if (data?.trace_id) assistant.trace_id = data.trace_id
            const user = userOf()
            if (user && data?.user_message_id) user.id = data.user_message_id
          } else if (event === 'citation') {
            if (data) assistant.citations.push({ ...data })
          } else if (event === 'token') {
            if (data?.delta) {
              assistant.content += data.delta
              scrollToBottom()
            }
          } else if (event === 'usage') {
            assistant.prompt_tokens = data?.prompt_tokens ?? 0
            assistant.completion_tokens = data?.completion_tokens ?? 0
          } else if (event === 'done') {
            doneReceived = true
            if (data?.message_id) assistant.id = data.message_id
            if (data?.trace_id) assistant.trace_id = data.trace_id
            if (data?.finish_reason) assistant.finish_reason = data.finish_reason
          } else if (event === 'error') {
            doneReceived = true
            assistant.error = data?.message || '生成回答失败，请稍后重试。'
            assistant.error_code = data?.code ?? ''
            if (data?.trace_id) assistant.trace_id = data.trace_id
          }
        },
      },
    )

    const assistant = assistantOf()
    if (assistant && !doneReceived && !assistant.error) {
      assistant.error = '连接提前结束，回答可能不完整。'
    }
  } catch (error) {
    const assistant = assistantOf()
    if (error?.name === 'AbortError') {
      if (assistant) {
        assistant.finish_reason = 'cancel'
        if (!assistant.content && !assistant.error) {
          assistant.error = '已停止生成。'
        }
      }
    } else if (handleAuthError(error)) {
      authFailed = true
    } else if (assistant) {
      assistant.error = error?.message || '生成回答失败，请稍后重试。'
      assistant.error_code = error?.code ?? ''
      assistant.trace_id = error?.trace_id || assistant.trace_id
    } else {
      errorMessage.value = error?.message || '发送失败，请稍后重试。'
    }
  } finally {
    const assistant = assistantOf()
    if (assistant) assistant._streaming = false
    streaming.value = false
    abortController = null
    if (seenConversationId && !authFailed) {
      refreshSessionsSilently()
    }
    scrollToBottom()
  }
}

onMounted(async () => {
  mobileMediaQuery = window.matchMedia('(max-width: 860px)')
  isMobile.value = mobileMediaQuery.matches
  mobileMediaQuery.addEventListener('change', handleViewportChange)
  window.addEventListener('keydown', handleEscape)
  await loadSessions(true)
  void loadArchivedSessions()
})

onBeforeUnmount(() => {
  stopGeneration()
  mobileMediaQuery?.removeEventListener('change', handleViewportChange)
  window.removeEventListener('keydown', handleEscape)
})
</script>

<style scoped>
.chat-shell {
  height: 100vh;
  height: 100dvh;
  padding: 16px;
  background:
    radial-gradient(circle at 10% 0%, rgba(123, 156, 255, 0.22), transparent 30%),
    radial-gradient(circle at 92% 100%, rgba(123, 156, 255, 0.16), transparent 32%),
    #eef2fb;
}

.chat-layout {
  position: relative;
  display: grid;
  grid-template-columns: 296px minmax(0, 1fr);
  height: 100%;
  max-width: 1520px;
  margin: 0 auto;
  overflow: hidden;
  border: 1px solid rgba(255, 255, 255, 0.72);
  border-radius: 24px;
  background: #fff;
  box-shadow: 0 24px 60px rgba(20, 33, 61, 0.13);
}

.sidebar {
  position: relative;
  z-index: 2;
  display: flex;
  flex-direction: column;
  min-height: 0;
  padding: 20px 14px 14px;
  color: #fff;
  background:
    radial-gradient(circle at 16% 0%, rgba(105, 138, 255, 0.34), transparent 38%),
    linear-gradient(180deg, #0e1937 0%, #101e46 58%, #0b1632 100%);
}

.sidebar-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.brand-lockup {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.brand-mark {
  display: inline-grid;
  place-items: center;
  flex: none;
  width: 35px;
  height: 35px;
  border-radius: 11px;
  background: linear-gradient(135deg, #92acff, #3d63f1);
  color: #fff;
  font-size: 15px;
  font-weight: 700;
  letter-spacing: -0.03em;
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.35);
}

.brand-lockup strong {
  display: block;
  color: #fff;
  font-size: 13px;
  font-weight: 700;
  line-height: 1.35;
  letter-spacing: 0.01em;
}

.brand-lockup span:not(.brand-mark) {
  display: block;
  margin-top: 2px;
  color: rgba(255, 255, 255, 0.48);
  font-size: 10.5px;
}

.icon-button {
  display: grid;
  place-items: center;
  flex: none;
  width: 34px;
  height: 34px;
  padding: 0;
  border: none;
  border-radius: 10px;
  background: rgba(255, 255, 255, 0.06);
  color: rgba(255, 255, 255, 0.65);
  transition:
    background-color 0.18s ease,
    color 0.18s ease;
}

.icon-button:hover {
  background: rgba(255, 255, 255, 0.12);
  color: #fff;
}

.icon-button svg {
  width: 16px;
  height: 16px;
}

.sidebar-actions {
  margin-top: 22px;
}

.subscription-entry {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 12px;
  padding: 11px 12px;
  border: 1px solid rgba(255, 255, 255, 0.12);
  border-radius: 12px;
  background: rgba(255, 255, 255, 0.06);
  color: #fff;
  text-decoration: none;
  transition:
    background 0.18s ease,
    border-color 0.18s ease;
}

.subscription-entry:hover {
  border-color: rgba(255, 255, 255, 0.24);
  background: rgba(255, 255, 255, 0.1);
}

.subscription-entry-icon {
  display: grid;
  flex: none;
  width: 30px;
  height: 30px;
  place-items: center;
  border-radius: 9px;
  background: rgba(115, 146, 255, 0.26);
  color: #c7d5ff;
}

.subscription-entry-icon svg,
.subscription-entry-arrow {
  width: 16px;
  height: 16px;
}

.subscription-entry-copy {
  display: flex;
  flex: 1;
  min-width: 0;
  flex-direction: column;
  gap: 3px;
}

.subscription-entry-copy strong {
  font-size: 12px;
  font-weight: 600;
}

.subscription-entry-copy small {
  color: rgba(255, 255, 255, 0.56);
  font-size: 10px;
  white-space: nowrap;
}

.subscription-entry-arrow {
  flex: none;
  color: rgba(255, 255, 255, 0.42);
}

.new-session-button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  width: 100%;
  min-height: 44px;
  padding: 10px 14px;
  border: none;
  border-radius: 12px;
  background: linear-gradient(135deg, #7392ff, #3e66f2);
  color: #fff;
  font-size: 13px;
  font-weight: 600;
  box-shadow: 0 8px 20px rgba(24, 46, 134, 0.3);
  transition:
    transform 0.18s ease,
    box-shadow 0.18s ease,
    opacity 0.18s ease;
}

.new-session-button:hover:not(:disabled) {
  transform: translateY(-1px);
  box-shadow: 0 10px 24px rgba(24, 46, 134, 0.38);
}

.new-session-button:disabled {
  cursor: not-allowed;
  opacity: 0.48;
  box-shadow: none;
}

.new-session-button svg {
  flex: none;
  width: 16px;
  height: 16px;
}

.new-session-button--light {
  width: auto;
  min-height: 38px;
  padding: 8px 14px;
  border: 1px solid #dfe7f9;
  background: #f1f5ff;
  color: #3c5bcc;
  font-size: 12px;
  box-shadow: none;
}

.new-session-button--light:hover:not(:disabled) {
  background: #e8efff;
  box-shadow: 0 4px 12px rgba(47, 91, 234, 0.08);
}

.session-label-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin: 24px 6px 8px;
}

.session-tabs {
  display: flex;
  gap: 4px;
  margin: 20px 2px 8px;
  padding: 3px;
  border-radius: 11px;
  background: rgba(255, 255, 255, 0.055);
}

.session-tab {
  display: flex;
  flex: 1;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 7px 8px;
  border: none;
  border-radius: 8px;
  background: transparent;
  color: rgba(255, 255, 255, 0.52);
  font-size: 11px;
  font-weight: 600;
  transition:
    background-color 0.18s ease,
    color 0.18s ease;
}

.session-tab:hover {
  color: rgba(255, 255, 255, 0.82);
}

.session-tab.is-active {
  background: rgba(255, 255, 255, 0.12);
  color: #fff;
}

.session-tab .session-count {
  color: inherit;
  opacity: 0.65;
}

.sidebar-label {
  margin: 0;
  color: rgba(255, 255, 255, 0.45);
  font-size: 10.5px;
  font-weight: 600;
  letter-spacing: 0.1em;
}

.session-count {
  color: rgba(255, 255, 255, 0.35);
  font-size: 10.5px;
  font-variant-numeric: tabular-nums;
}

.session-list {
  flex: 1;
  min-height: 0;
  margin: 0 -4px;
  padding: 2px 4px 8px;
  overflow-y: auto;
}

.session-item {
  display: flex;
  align-items: center;
  gap: 2px;
  margin-bottom: 4px;
  border-radius: 12px;
  transition: background-color 0.18s ease;
}

.session-item:hover {
  background: rgba(255, 255, 255, 0.055);
}

.session-item.is-active {
  background: rgba(255, 255, 255, 0.12);
  box-shadow: inset 2px 0 0 #8ea8ff;
}

.session-main {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
  padding: 10px 4px 10px 12px;
  border: none;
  border-radius: 12px;
  background: transparent;
  color: inherit;
  text-align: left;
}

.session-main:disabled {
  cursor: not-allowed;
  opacity: 0.55;
}

.session-title {
  overflow: hidden;
  color: rgba(255, 255, 255, 0.9);
  font-size: 12.5px;
  font-weight: 600;
  line-height: 1.5;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.session-meta {
  overflow: hidden;
  color: rgba(255, 255, 255, 0.42);
  font-size: 10.5px;
  line-height: 1.4;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.session-archive {
  display: grid;
  place-items: center;
  flex: none;
  width: 28px;
  height: 28px;
  margin-right: 4px;
  padding: 0;
  border: none;
  border-radius: 8px;
  background: transparent;
  color: rgba(255, 255, 255, 0.4);
  opacity: 0.5;
  transition:
    background-color 0.18s ease,
    color 0.18s ease,
    opacity 0.18s ease;
}

.session-item:hover .session-archive,
.session-item:focus-within .session-archive {
  opacity: 1;
}

.session-archive:hover:not(:disabled) {
  background: rgba(255, 255, 255, 0.08);
  color: #ffb9b9;
}

.session-archive:disabled {
  cursor: not-allowed;
}

.session-archive svg {
  width: 15px;
  height: 15px;
}

.session-item--archived .session-title {
  color: rgba(255, 255, 255, 0.72);
}

.session-restore {
  flex: none;
  margin-right: 5px;
  padding: 5px 8px;
  border: 1px solid rgba(142, 168, 255, 0.3);
  border-radius: 8px;
  background: rgba(142, 168, 255, 0.08);
  color: #b8c8ff;
  font-size: 10.5px;
  font-weight: 600;
  line-height: 1.2;
  transition:
    background-color 0.18s ease,
    color 0.18s ease,
    opacity 0.18s ease;
}

.session-restore:hover:not(:disabled) {
  background: rgba(142, 168, 255, 0.18);
  color: #fff;
}

.session-restore:disabled {
  cursor: not-allowed;
  opacity: 0.55;
}

.sidebar-state,
.sidebar-empty {
  padding: 28px 10px;
  color: rgba(255, 255, 255, 0.45);
  font-size: 12px;
  line-height: 1.8;
  text-align: center;
}

.sidebar-empty span {
  display: block;
  margin-top: 4px;
  color: rgba(255, 255, 255, 0.3);
  font-size: 10.5px;
}

.sidebar-footer {
  margin-top: auto;
  padding: 14px 4px 0;
  border-top: 1px solid rgba(255, 255, 255, 0.1);
}

.user-card {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.user-avatar {
  display: grid;
  place-items: center;
  flex: none;
  width: 34px;
  height: 34px;
  border-radius: 50%;
  background: linear-gradient(135deg, #8ea8ff, #5478ff);
  color: #fff;
  font-size: 13px;
  font-weight: 700;
}

.user-meta {
  min-width: 0;
}

.user-meta strong {
  display: block;
  overflow: hidden;
  color: rgba(255, 255, 255, 0.9);
  font-size: 12.5px;
  font-weight: 600;
  line-height: 1.4;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.user-meta span {
  display: block;
  margin-top: 2px;
  color: rgba(255, 255, 255, 0.42);
  font-size: 10.5px;
}

.sidebar-hint {
  margin: 12px 0 0;
  color: rgba(255, 255, 255, 0.28);
  font-size: 10px;
  line-height: 1.5;
}

.sidebar-scrim {
  display: none;
  position: fixed;
  inset: 0;
  z-index: 25;
  padding: 0;
  border: none;
  background: rgba(8, 15, 34, 0.48);
  -webkit-backdrop-filter: blur(2px);
  backdrop-filter: blur(2px);
}

.chat-main {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  background:
    radial-gradient(circle at 80% 0%, #eef3ff 0, transparent 34%),
    #fff;
}

.chat-header {
  z-index: 1;
  display: flex;
  flex: none;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 18px clamp(18px, 3vw, 30px);
  border-bottom: 1px solid rgba(228, 233, 245, 0.9);
  background: rgba(255, 255, 255, 0.82);
  -webkit-backdrop-filter: blur(10px);
  backdrop-filter: blur(10px);
}

.header-left {
  display: flex;
  align-items: center;
  gap: 11px;
  min-width: 0;
}

.menu-button {
  display: none;
  place-items: center;
  flex: none;
  width: 38px;
  height: 38px;
  padding: 0;
  border: 1px solid #e0e8f8;
  border-radius: 12px;
  background: #f8faff;
  color: #4d5d7c;
}

.menu-button svg {
  width: 18px;
  height: 18px;
}

.conversation-heading {
  min-width: 0;
}

.conversation-heading h1 {
  max-width: min(48vw, 560px);
  margin: 0;
  overflow: hidden;
  color: var(--color-ink);
  font-size: 15.5px;
  font-weight: 700;
  line-height: 1.4;
  letter-spacing: -0.01em;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.conversation-heading p {
  max-width: min(55vw, 640px);
  margin: 3px 0 0;
  overflow: hidden;
  color: var(--color-muted);
  font-size: 11.5px;
  line-height: 1.5;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.header-actions {
  display: flex;
  flex: none;
  align-items: center;
  gap: 10px;
}

.status-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 5px 9px;
  border-radius: 999px;
  background: #edf7f1;
  color: #287650;
  font-size: 10.5px;
  font-weight: 600;
  line-height: 1.4;
  white-space: nowrap;
}

.status-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #35a06b;
}

.status-pill--busy {
  background: #fff5e5;
  color: #9a650d;
}

.status-pill--busy .status-dot {
  background: #e39122;
  animation: status-pulse 1.2s ease-in-out infinite;
}

@keyframes status-pulse {
  0%,
  100% {
    opacity: 0.4;
  }
  50% {
    opacity: 1;
  }
}

.message-scroller {
  flex: 1;
  min-height: 0;
  padding: 26px clamp(18px, 4vw, 44px) 28px;
  overflow-y: auto;
}

.message-list {
  display: flex;
  flex-direction: column;
  gap: 24px;
  max-width: 900px;
  margin: 0 auto;
}

.page-state {
  padding: 70px 20px;
  color: var(--color-muted);
  font-size: 13px;
  line-height: 1.7;
  text-align: center;
}

.empty-chat {
  display: flex;
  flex-direction: column;
  align-items: center;
  max-width: 760px;
  margin: 0 auto;
  padding: clamp(28px, 7vh, 72px) 0 20px;
  text-align: center;
}

.empty-orbit {
  position: relative;
  display: grid;
  place-items: center;
  width: 64px;
  height: 64px;
  margin-bottom: 18px;
  border: 1px solid #dce5ff;
  border-radius: 50%;
}

.empty-orbit::before {
  content: '';
  position: absolute;
  inset: -10px;
  border: 1px dashed #d7e1ff;
  border-radius: 50%;
  animation: orbit-spin 20s linear infinite;
}

.empty-orbit::after {
  content: '';
  position: absolute;
  top: -5px;
  left: 50%;
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #7e9bff;
  box-shadow: 0 0 0 3px rgba(126, 155, 255, 0.15);
  transform: translateX(-50%);
}

.empty-orbit span {
  width: 26px;
  height: 26px;
  border-radius: 9px;
  background: linear-gradient(135deg, #7898ff, #345cf0);
  box-shadow: 0 0 0 8px rgba(47, 91, 234, 0.07);
}

@keyframes orbit-spin {
  to {
    transform: rotate(360deg);
  }
}

.empty-kicker {
  margin: 0 0 10px;
  color: var(--color-primary);
  font-size: 10.5px;
  font-weight: 700;
  letter-spacing: 0.16em;
}

.empty-chat h2 {
  margin: 0 0 12px;
  color: var(--color-ink);
  font-size: clamp(26px, 3.2vw, 38px);
  font-weight: 700;
  line-height: 1.2;
  letter-spacing: -0.035em;
}

.empty-lead {
  max-width: 510px;
  margin: 0 auto 28px;
  color: var(--color-muted);
  font-size: 13.5px;
  line-height: 1.8;
}

.prompt-list {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 11px;
  width: 100%;
  text-align: left;
}

.prompt-card {
  display: flex;
  align-items: center;
  gap: 11px;
  min-height: 58px;
  padding: 12px 14px;
  border: 1px solid #e0e8f8;
  border-radius: 14px;
  background: rgba(255, 255, 255, 0.82);
  color: var(--color-text);
  font-size: 12.5px;
  line-height: 1.55;
  text-align: left;
  box-shadow: 0 2px 6px rgba(20, 33, 61, 0.03);
  transition:
    transform 0.18s ease,
    border-color 0.18s ease,
    box-shadow 0.18s ease;
}

.prompt-card:hover:not(:disabled) {
  border-color: #bfd0ff;
  box-shadow: 0 8px 20px rgba(47, 91, 234, 0.1);
  transform: translateY(-2px);
}

.prompt-card:disabled {
  cursor: not-allowed;
  opacity: 0.55;
}

.prompt-number {
  flex: none;
  color: var(--color-primary);
  font-size: 10.5px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  letter-spacing: 0.06em;
}

.prompt-card svg {
  flex: none;
  width: 15px;
  height: 15px;
  margin-left: auto;
  color: var(--color-primary);
  opacity: 0.55;
}

.composer-area {
  flex: none;
  padding: 13px clamp(18px, 4vw, 44px) 17px;
  border-top: 1px solid rgba(228, 233, 245, 0.75);
  background: #fff;
}

.composer-area--archived {
  background: #f8faff;
}

.archived-notice {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  max-width: 900px;
  margin: 0 auto;
  padding: 12px 14px 12px 16px;
  border: 1px solid #dbe4f5;
  border-radius: 16px;
  background: #fff;
  box-shadow: 0 6px 20px rgba(20, 33, 61, 0.05);
}

.archived-notice-copy {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}

.archived-notice-copy strong {
  color: #263553;
  font-size: 13px;
  font-weight: 700;
}

.archived-notice-copy span {
  color: #71809b;
  font-size: 11.5px;
  line-height: 1.5;
}

.archived-restore-button {
  flex: none;
  padding: 9px 16px;
  border: none;
  border-radius: 10px;
  background: #3d63f1;
  color: #fff;
  font-size: 12px;
  font-weight: 600;
  box-shadow: 0 4px 12px rgba(61, 99, 241, 0.2);
  transition:
    background-color 0.18s ease,
    opacity 0.18s ease;
}

.archived-restore-button:hover:not(:disabled) {
  background: #3154d8;
}

.archived-restore-button:disabled {
  cursor: not-allowed;
  opacity: 0.6;
}

.composer {
  max-width: 900px;
  margin: 0 auto;
  padding: 9px 11px 8px;
  border: 1px solid #dfe7f6;
  border-radius: 18px;
  background: #fff;
  box-shadow: 0 8px 28px rgba(20, 33, 61, 0.06);
  transition:
    border-color 0.18s ease,
    box-shadow 0.18s ease;
}

.composer:focus-within {
  border-color: #b8c9ff;
  box-shadow: 0 10px 32px rgba(47, 91, 234, 0.1);
}

.composer-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 5px;
  padding: 0 2px;
}

.agent-toggle {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  color: #6d7d9e;
  font-size: 11px;
  line-height: 1.4;
  cursor: pointer;
  user-select: none;
}

.agent-toggle.is-disabled {
  cursor: not-allowed;
  opacity: 0.6;
}

.agent-toggle-input {
  position: absolute;
  width: 1px;
  height: 1px;
  opacity: 0;
  pointer-events: none;
}

.agent-toggle-track {
  position: relative;
  display: inline-block;
  width: 30px;
  height: 17px;
  border-radius: 999px;
  background: #dbe3f4;
  transition: background-color 0.18s ease;
}

.agent-toggle-thumb {
  position: absolute;
  top: 2px;
  left: 2px;
  width: 13px;
  height: 13px;
  border-radius: 50%;
  background: #fff;
  box-shadow: 0 1px 3px rgba(20, 33, 61, 0.2);
  transition: transform 0.18s ease;
}

.agent-toggle.is-on .agent-toggle-track {
  background: #4569ee;
}

.agent-toggle.is-on .agent-toggle-thumb {
  transform: translateX(13px);
}

.agent-toggle-copy {
  color: #465978;
  font-weight: 600;
}

.agent-toggle small {
  color: #9aa7be;
  font-size: 10px;
}

.stop-hint {
  margin-left: auto;
  color: #9a6a1f;
  font-size: 10.5px;
}

.composer-input-row {
  display: flex;
  align-items: flex-end;
  gap: 8px;
}

.composer-input-row textarea {
  flex: 1;
  min-height: 42px;
  max-height: 180px;
  padding: 9px 4px;
  border: none;
  outline: none;
  background: transparent;
  color: var(--color-ink);
  font-family: inherit;
  font-size: 13.5px;
  line-height: 1.65;
  resize: none;
}

.composer-input-row textarea::placeholder {
  color: #a4afc2;
}

.composer-input-row textarea:disabled {
  cursor: not-allowed;
  opacity: 0.62;
}

.send-button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: none;
  gap: 6px;
  width: 40px;
  height: 40px;
  padding: 0;
  border: none;
  border-radius: 12px;
  background: linear-gradient(135deg, #6e8fff, #355cf0);
  color: #fff;
  font-size: 12px;
  font-weight: 600;
  box-shadow: 0 4px 12px rgba(47, 91, 234, 0.24);
  transition:
    transform 0.18s ease,
    opacity 0.18s ease,
    box-shadow 0.18s ease;
}

.send-button:hover:not(:disabled) {
  box-shadow: 0 6px 15px rgba(47, 91, 234, 0.3);
  transform: translateY(-1px);
}

.send-button:disabled {
  cursor: not-allowed;
  opacity: 0.42;
  box-shadow: none;
}

.send-button svg {
  width: 17px;
  height: 17px;
}

.send-button--stop {
  width: auto;
  padding: 0 14px;
  border: 1px solid #ffdada;
  background: #fff2f2;
  color: #b53f3f;
  box-shadow: none;
}

.send-button--stop:hover:not(:disabled) {
  background: #ffe9e9;
  box-shadow: none;
}

.composer-foot {
  display: flex;
  justify-content: space-between;
  gap: 10px;
  padding: 5px 4px 0;
  color: #a0abc0;
  font-size: 10.5px;
  line-height: 1.5;
}

.banner-error {
  max-width: 900px;
  margin: 10px auto 0;
  padding: 10px 13px;
  border: 1px solid #ffdada;
  border-radius: 12px;
  background: #fff3f3;
  color: #a63636;
  font-size: 12px;
  line-height: 1.65;
}

.archive-overlay {
  position: fixed;
  inset: 0;
  z-index: 100;
  display: grid;
  place-items: center;
  padding: 24px;
  background: rgba(16, 26, 48, 0.42);
  backdrop-filter: blur(3px);
}

.archive-dialog {
  width: min(100%, 380px);
  padding: 22px 22px 18px;
  border: 1px solid rgba(255, 255, 255, 0.8);
  border-radius: 18px;
  background: #fff;
  box-shadow: 0 20px 55px rgba(16, 26, 48, 0.24);
}

.archive-dialog h2 {
  margin: 0 0 8px;
  color: #1e2b45;
  font-size: 16px;
  font-weight: 700;
}

.archive-dialog p {
  margin: 0;
  color: #5d6a82;
  font-size: 13px;
  line-height: 1.7;
  word-break: break-word;
}

.archive-dialog-actions {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  margin-top: 18px;
}

.archive-dialog-button {
  padding: 8px 16px;
  border: 1px solid transparent;
  border-radius: 10px;
  font-size: 13px;
  font-weight: 600;
  transition:
    background-color 0.18s ease,
    border-color 0.18s ease,
    opacity 0.18s ease;
}

.archive-dialog-button:disabled {
  cursor: not-allowed;
  opacity: 0.6;
}

.archive-dialog-cancel {
  border-color: #dce3f0;
  background: #fff;
  color: #43516b;
}

.archive-dialog-cancel:hover:not(:disabled) {
  background: #f4f7fc;
}

.archive-dialog-confirm {
  background: #c84b4b;
  color: #fff;
}

.archive-dialog-confirm:hover:not(:disabled) {
  background: #b33d3d;
}

@media (max-width: 1100px) and (min-width: 861px) {
  .chat-layout {
    grid-template-columns: 252px minmax(0, 1fr);
  }

  .sidebar {
    padding: 16px 11px 12px;
  }

  .brand-lockup span:not(.brand-mark) {
    font-size: 10px;
  }
}

@media (max-width: 860px) {
  .chat-shell {
    padding: 0;
    background: #fff;
  }

  .chat-layout {
    grid-template-columns: 1fr;
    max-width: none;
    overflow: visible;
    border: none;
    border-radius: 0;
    box-shadow: none;
  }

  .sidebar {
    position: fixed;
    top: 0;
    bottom: 0;
    left: 0;
    z-index: 30;
    width: min(84vw, 320px);
    border-radius: 0 22px 22px 0;
    box-shadow: var(--shadow-lg);
    transform: translateX(-105%);
    transition: transform 0.24s ease;
  }

  .chat-layout.sidebar-open .sidebar {
    transform: translateX(0);
  }

  .sidebar-scrim {
    display: block;
  }

  .chat-main {
    border-radius: 0;
  }

  .menu-button {
    display: inline-grid;
  }

  .chat-header {
    padding: 14px 15px;
  }

  .conversation-heading h1 {
    max-width: 45vw;
  }

  .conversation-heading p {
    max-width: 50vw;
  }

  .message-scroller {
    padding: 20px 15px 22px;
  }

  .message-list {
    gap: 21px;
  }

  .empty-chat {
    padding-top: 34px;
  }

  .prompt-list {
    grid-template-columns: 1fr;
  }

  .composer-area {
    padding: 11px 13px calc(12px + env(safe-area-inset-bottom));
  }

  .composer {
    border-radius: 16px;
  }
}

@media (max-width: 640px) {
  .header-actions {
    gap: 7px;
  }

  .status-pill {
    padding: 5px 8px;
    font-size: 10px;
  }

  .new-session-button--light {
    width: 38px;
    min-height: 38px;
    padding: 0;
    border-radius: 12px;
  }

  .new-session-button--light span {
    display: none;
  }

  .conversation-heading h1 {
    max-width: 40vw;
    font-size: 14.5px;
  }

  .conversation-heading p {
    max-width: 45vw;
  }

  .composer-foot span:first-child {
    display: none;
  }

  .composer-foot {
    justify-content: flex-end;
  }
}

@media (max-width: 420px) {
  .conversation-heading p {
    display: none;
  }

  .conversation-heading h1 {
    max-width: 47vw;
  }

  .status-pill {
    display: none;
  }

  .chat-header {
    gap: 8px;
  }
}

@media (prefers-reduced-motion: reduce) {
  .sidebar {
    transition: none;
  }

  .empty-orbit::before,
  .status-dot {
    animation: none;
  }

  .send-button,
  .new-session-button,
  .prompt-card {
    transition: none;
  }
}
</style>
