<template>
  <div class="workflows-shell">
    <div class="workflows-layout">
      <aside class="workflows-sidebar">
        <router-link class="brand" :to="{ name: 'chat' }">
          <span class="brand-mark">A</span>
          <span class="brand-copy">
            <strong>Agent Studio</strong>
            <small>商业资讯 · 客户服务</small>
          </span>
        </router-link>

        <nav class="side-nav" aria-label="主导航">
          <router-link class="side-link" :to="{ name: 'chat' }">
            <span class="side-dot" aria-hidden="true"></span>
            对话工作台
          </router-link>
          <router-link class="side-link" :to="{ name: 'subscriptions' }">
            <span class="side-dot" aria-hidden="true"></span>
            订阅推送
          </router-link>
          <router-link class="side-link" :to="{ name: 'account' }">
            <span class="side-dot" aria-hidden="true"></span>
            账户与额度
          </router-link>
          <router-link v-if="isAdmin" class="side-link" :to="{ name: 'skills' }">
            <span class="side-dot" aria-hidden="true"></span>
            Skill 管理
          </router-link>
          <span class="side-link is-active" aria-current="page">
            <span class="side-dot" aria-hidden="true"></span>
            工作流管理
          </span>
        </nav>

        <div class="side-note">
          <p class="side-note-title">工作流编排</p>
          <p>停用后普通用户无法调用该工作流；切换当前版本只影响之后的新执行，历史运行记录保留。</p>
        </div>

        <div class="side-footer">
          <div class="side-user">
            <span class="avatar">{{ userInitial }}</span>
            <span class="user-copy">
              <strong>{{ displayName }}</strong>
              <small>{{ roleName }}</small>
            </span>
          </div>
          <button type="button" class="logout-button" @click="handleLogout">退出登录</button>
        </div>
      </aside>

      <main class="workflows-content">
        <header class="page-head">
          <div>
            <p class="eyebrow">WORKFLOW ORCHESTRATION</p>
            <h1>工作流管理</h1>
            <p class="page-sub">查看工作流定义、版本与全局执行记录，控制启停和当前生效版本。</p>
          </div>
          <button type="button" class="ghost-button" :disabled="loading || !isAdmin" @click="refreshAll">
            {{ loading ? '刷新中…' : '刷新' }}
          </button>
        </header>

        <div v-if="errorMessage" class="alert-banner" role="alert">
          <span>{{ errorMessage }}</span>
          <button type="button" class="notice-close" aria-label="关闭错误" @click="errorMessage = ''">×</button>
        </div>
        <div v-if="notice" class="notice-banner" role="status">{{ notice }}</div>

        <section v-if="!isAdmin" class="panel empty-panel">
          <h2>仅管理员可管理工作流</h2>
          <p>当前账号没有管理员权限。你可以返回对话工作台继续使用已授权的能力。</p>
          <router-link class="primary-link" :to="{ name: 'chat' }">返回对话工作台</router-link>
        </section>

        <template v-else>
          <div v-if="loading && !workflows.length" class="panel panel-state">正在读取工作流数据…</div>

          <section v-else-if="!workflows.length" class="panel empty-panel">
            <h2>暂无已注册工作流</h2>
            <p>启动时自动注册 definitions 目录中的工作流 JSON，或通过管理员接口注册新版本。</p>
          </section>

          <template v-else>
            <div class="stats-row" aria-label="工作流概览">
              <div class="stat-card">
                <span>工作流总数</span>
                <strong>{{ workflows.length }}</strong>
              </div>
              <div class="stat-card">
                <span>已启用</span>
                <strong>{{ enabledCount }}</strong>
              </div>
              <div class="stat-card">
                <span>累计执行</span>
                <strong>{{ totalRunCount }}</strong>
              </div>
            </div>

            <section class="panel" aria-label="工作流列表">
              <div class="panel-head">
                <div>
                  <h2>工作流定义</h2>
                  <p>包含已启用与已停用工作流；点击“查看”加载节点、版本历史和执行记录。</p>
                </div>
                <span class="count-pill">{{ workflows.length }} 个</span>
              </div>
              <div class="table-wrap">
                <table class="data-table">
                  <thead>
                    <tr>
                      <th>工作流</th>
                      <th>当前版本</th>
                      <th>节点 / 版本</th>
                      <th>累计执行</th>
                      <th>最近执行</th>
                      <th>状态</th>
                      <th>操作</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr
                      v-for="item in workflows"
                      :key="item.workflow_id"
                      :class="{ 'is-selected': item.workflow_id === selectedId }"
                    >
                      <td>
                        <strong>{{ item.name || item.workflow_id }}</strong>
                        <small class="sub-line">{{ item.workflow_id }}</small>
                      </td>
                      <td>{{ item.current_version }}</td>
                      <td>{{ item.node_count }} 个节点 / {{ item.version_count }} 个版本</td>
                      <td>{{ item.run_count }} 次</td>
                      <td>
                        <template v-if="item.last_run">
                          <span class="run-badge" :class="runStatusClass(item.last_run.status)">
                            {{ runStatusLabel(item.last_run.status) }}
                          </span>
                          <small class="sub-line">
                            {{ item.last_run.username || `用户 #${item.last_run.user_id}` }} · {{ formatTime(item.last_run.started_at) }}
                          </small>
                        </template>
                        <span v-else class="muted">暂无执行</span>
                      </td>
                      <td>
                        <span class="status-badge" :class="item.enabled ? 'is-enabled' : 'is-disabled'">
                          {{ item.enabled ? '已启用' : '已停用' }}
                        </span>
                      </td>
                      <td class="action-cell">
                        <button
                          type="button"
                          class="link-button"
                          @click="selectWorkflow(item)"
                        >
                          {{ item.workflow_id === selectedId && detail ? '当前查看' : '查看' }}
                        </button>
                        <button
                          type="button"
                          class="link-button"
                          :class="{ danger: item.enabled }"
                          :disabled="busyId === item.workflow_id"
                          @click="toggleWorkflowEnabled(item)"
                        >
                          {{ item.enabled ? '停用' : '启用' }}
                        </button>
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </section>

            <div v-if="detailLoading && !detail" class="panel panel-state">正在读取工作流详情…</div>

            <template v-else-if="detail">
              <section class="panel" aria-label="工作流详情">
                <div class="panel-head detail-head">
                  <div>
                    <h2>{{ detail.name || detail.workflow_id }}</h2>
                    <p>{{ detail.description || '暂无描述' }}</p>
                  </div>
                  <div class="detail-actions">
                    <span class="status-badge" :class="detail.enabled ? 'is-enabled' : 'is-disabled'">
                      {{ detail.enabled ? '已启用' : '已停用' }}
                    </span>
                    <button
                      type="button"
                      class="primary-button"
                      :class="{ 'is-danger': detail.enabled }"
                      :disabled="busyId === detail.workflow_id"
                      @click="toggleWorkflowEnabled(detail)"
                    >
                      {{ busyId === detail.workflow_id ? '处理中…' : detail.enabled ? '停用工作流' : '启用工作流' }}
                    </button>
                  </div>
                </div>
                <dl class="meta-grid">
                  <div>
                    <dt>WORKFLOW ID</dt>
                    <dd><code>{{ detail.workflow_id }}</code></dd>
                  </div>
                  <div>
                    <dt>当前版本</dt>
                    <dd>{{ detail.current_version }}</dd>
                  </div>
                  <div>
                    <dt>节点数</dt>
                    <dd>{{ detail.node_count }}</dd>
                  </div>
                  <div>
                    <dt>版本数</dt>
                    <dd>{{ detail.version_count }}</dd>
                  </div>
                  <div>
                    <dt>累计执行</dt>
                    <dd>{{ detail.run_count }} 次</dd>
                  </div>
                  <div>
                    <dt>更新时间</dt>
                    <dd>{{ formatTime(detail.updated_at) }}</dd>
                  </div>
                </dl>
                <p v-if="detail.definition?.persist_conversation !== undefined" class="hint-line">
                  是否持久化会话：{{ detail.definition.persist_conversation ? '是' : '否' }}
                </p>
              </section>

              <section class="panel" aria-label="节点编排">
                <div class="panel-head">
                  <div>
                    <h2>节点编排</h2>
                    <p>当前版本 {{ detail.current_version }} 的节点顺序、流转关系与关键配置。</p>
                  </div>
                  <span class="count-pill">{{ detail.nodes.length }} 个节点</span>
                </div>
                <div class="table-wrap">
                  <table class="data-table">
                    <thead>
                      <tr>
                        <th>节点 ID</th>
                        <th>类型</th>
                        <th>流转</th>
                        <th>关键配置</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr v-for="node in detail.nodes" :key="node.id">
                        <td><code>{{ node.id }}</code></td>
                        <td>{{ nodeTypeLabel(node.type) }}</td>
                        <td>{{ nodeFlow(node) }}</td>
                        <td>{{ nodeConfig(node) }}</td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </section>

              <section class="panel" aria-label="版本历史">
                <div class="panel-head">
                  <div>
                    <h2>版本历史</h2>
                    <p>切换当前版本用于回滚；同一版本定义始终保持不可变，历史运行记录不受影响。</p>
                  </div>
                  <span class="count-pill">{{ detail.versions.length }} 个版本</span>
                </div>
                <div class="table-wrap">
                  <table class="data-table">
                    <thead>
                      <tr>
                        <th>版本</th>
                        <th>名称</th>
                        <th>节点数</th>
                        <th>状态</th>
                        <th>创建时间</th>
                        <th>操作</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr v-for="version in detail.versions" :key="version.version">
                        <td>
                          <strong>{{ version.version }}</strong>
                          <small v-if="version.current" class="sub-line">当前生效版本</small>
                        </td>
                        <td>{{ version.name || '—' }}</td>
                        <td>{{ version.node_count }}</td>
                        <td>
                          <span class="status-badge" :class="versionStatusClass(version.status)">
                            {{ versionStatusLabel(version.status) }}
                          </span>
                        </td>
                        <td>{{ formatTime(version.created_at) }}</td>
                        <td class="action-cell">
                          <button
                            v-if="!version.current"
                            type="button"
                            class="link-button"
                            :disabled="busyVersion === version.version || busyId === detail.workflow_id"
                            @click="activateVersion(version.version)"
                          >
                            {{ busyVersion === version.version ? '切换中…' : '设为当前版本' }}
                          </button>
                          <span v-else class="muted">使用中</span>
                        </td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </section>

              <section class="panel" aria-label="工作流执行记录">
                <div class="panel-head">
                  <div>
                    <h2>执行记录</h2>
                    <p>全局查看所有用户对工作流「{{ detail.workflow_id }}」的执行结果与节点状态。</p>
                  </div>
                  <div class="runs-toolbar">
                    <label class="filter-label">
                      状态
                      <select v-model="runStatus" @change="applyRunFilter">
                        <option value="">全部</option>
                        <option value="SUCCEEDED">成功</option>
                        <option value="FAILED">失败</option>
                        <option value="RUNNING">运行中</option>
                        <option value="WAITING_HUMAN">等待人工</option>
                      </select>
                    </label>
                    <span class="count-pill">共 {{ runsTotal }} 条</span>
                  </div>
                </div>

                <div v-if="runsLoading" class="panel-state">正在读取执行记录…</div>
                <div v-else-if="!runs.length" class="panel-state">暂无符合条件的执行记录。</div>
                <div v-else class="table-wrap">
                  <table class="data-table">
                    <thead>
                      <tr>
                        <th>运行 ID</th>
                        <th>状态</th>
                        <th>用户</th>
                        <th>版本</th>
                        <th>耗时</th>
                        <th>开始时间</th>
                        <th>结果摘要</th>
                        <th>操作</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr v-for="run in runs" :key="run.run_id">
                        <td>#{{ run.run_id }}</td>
                        <td>
                          <span class="run-badge" :class="runStatusClass(run.status)">
                            {{ runStatusLabel(run.status) }}
                          </span>
                        </td>
                        <td>
                          {{ run.username || `用户 #${run.user_id}` }}
                          <small class="sub-line">ID {{ run.user_id }}</small>
                        </td>
                        <td>{{ run.workflow_version }}</td>
                        <td>{{ formatDuration(run.duration_ms) }}</td>
                        <td>{{ formatTime(run.started_at) }}</td>
                        <td class="preview-cell">{{ runSummary(run) }}</td>
                        <td class="action-cell">
                          <button type="button" class="link-button" @click="openRunModal(run)">查看详情</button>
                        </td>
                      </tr>
                    </tbody>
                  </table>
                </div>

                <div v-if="runsTotal > runPageSize" class="pagination">
                  <button
                    type="button"
                    class="ghost-button"
                    :disabled="runsLoading || runOffset === 0"
                    @click="changeRunPage(-1)"
                  >
                    上一页
                  </button>
                  <span class="muted">
                    第 {{ runOffset + 1 }}–{{ Math.min(runOffset + runPageSize, runsTotal) }} 条 / 共 {{ runsTotal }} 条
                  </span>
                  <button
                    type="button"
                    class="ghost-button"
                    :disabled="runsLoading || runOffset + runPageSize >= runsTotal"
                    @click="changeRunPage(1)"
                  >
                    下一页
                  </button>
                </div>
              </section>
            </template>
          </template>
        </template>
      </main>
    </div>

    <div v-if="runModalOpen" class="modal-backdrop" @click.self="closeRunModal">
      <div class="run-modal" role="dialog" aria-modal="true" aria-label="执行记录详情">
        <header class="modal-head">
          <div>
            <h2>执行记录 #{{ selectedRun?.run_id || '—' }}</h2>
            <p class="page-sub">完整节点输出与状态快照。</p>
          </div>
          <button type="button" class="notice-close" aria-label="关闭详情" @click="closeRunModal">×</button>
        </header>
        <div v-if="runDetailLoading" class="panel-state">正在读取执行详情…</div>
        <div v-else-if="!selectedRun" class="panel-state">暂无执行详情。</div>
        <div v-else class="modal-body">
          <dl class="meta-grid">
            <div>
              <dt>状态</dt>
              <dd>
                <span class="run-badge" :class="runStatusClass(selectedRun.status)">
                  {{ runStatusLabel(selectedRun.status) }}
                </span>
              </dd>
            </div>
            <div>
              <dt>工作流版本</dt>
              <dd>{{ selectedRun.workflow_version }}</dd>
            </div>
            <div>
              <dt>用户 ID</dt>
              <dd>{{ selectedRun.user_id }}</dd>
            </div>
            <div>
              <dt>会话 ID</dt>
              <dd>{{ selectedRun.conversation_id ?? '—' }}</dd>
            </div>
            <div>
              <dt>开始时间</dt>
              <dd>{{ formatTime(selectedRun.started_at) }}</dd>
            </div>
            <div>
              <dt>结束时间</dt>
              <dd>{{ formatTime(selectedRun.finished_at) }}</dd>
            </div>
            <div>
              <dt>Trace ID</dt>
              <dd><code>{{ selectedRun.trace_id || '—' }}</code></dd>
            </div>
          </dl>
          <div v-if="selectedRun.state?.answer" class="modal-block">
            <h3>最终回答</h3>
            <div class="answer-box">{{ selectedRun.state.answer }}</div>
          </div>
          <div v-if="selectedRun.state?.error" class="modal-block">
            <h3>错误信息</h3>
            <div class="modal-error">{{ selectedRun.state.error }}</div>
          </div>
          <details class="state-details" open>
            <summary>完整状态与节点输出</summary>
            <pre class="json-block">{{ prettyRunState }}</pre>
          </details>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { workflowsApi } from '../api/workflows'
import { auth, logoutUser } from '../stores/auth'

const router = useRouter()
const isAdmin = computed(() => auth.user?.role === 'ADMIN')
const displayName = computed(() => auth.user?.username || '未登录用户')
const roleName = computed(() => (isAdmin.value ? '管理员' : '普通用户'))
const userInitial = computed(() => (displayName.value || 'U').slice(0, 1).toUpperCase())

const runPageSize = 10
const workflows = ref([])
const selectedId = ref('')
const detail = ref(null)
const runs = ref([])
const runsTotal = ref(0)
const runOffset = ref(0)
const runStatus = ref('')
const loading = ref(false)
const detailLoading = ref(false)
const runsLoading = ref(false)
const busyId = ref('')
const busyVersion = ref('')
const errorMessage = ref('')
const notice = ref('')
const runModalOpen = ref(false)
const runDetailLoading = ref(false)
const selectedRun = ref(null)

const enabledCount = computed(() => workflows.value.filter((item) => item.enabled).length)
const totalRunCount = computed(() =>
  workflows.value.reduce((sum, item) => sum + Number(item.run_count || 0), 0),
)
const prettyRunState = computed(() =>
  selectedRun.value ? JSON.stringify(selectedRun.value.state || {}, null, 2) : '',
)

function isAuthError(error) {
  return error?.status === 401
}

function handleAuthError(error) {
  if (!isAuthError(error)) return false
  logoutUser()
  router.replace({ name: 'login' })
  return true
}

function formatTime(value) {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleString('zh-CN', { hour12: false })
}

function formatDuration(ms) {
  if (ms === null || ms === undefined) return '—'
  if (ms < 1000) return `${ms} ms`
  return `${(ms / 1000).toFixed(2)} s`
}

function runStatusLabel(status) {
  return (
    {
      SUCCEEDED: '成功',
      FAILED: '失败',
      RUNNING: '运行中',
      WAITING_HUMAN: '等待人工',
    }[status] || status || '—'
  )
}

function runStatusClass(status) {
  return (
    {
      SUCCEEDED: 'is-success',
      FAILED: 'is-failed',
      RUNNING: 'is-running',
      WAITING_HUMAN: 'is-waiting',
    }[status] || ''
  )
}

function versionStatusLabel(status) {
  return (
    {
      ACTIVE: '当前生效',
      DEPRECATED: '历史版本',
      DISABLED: '已停用',
    }[status] || status || '—'
  )
}

function versionStatusClass(status) {
  return (
    {
      ACTIVE: 'is-enabled',
      DISABLED: 'is-disabled',
      DEPRECATED: 'is-deprecated',
    }[status] || ''
  )
}

function nodeTypeLabel(type) {
  return (
    {
      start: '开始',
      memory: '读取记忆',
      skill: 'Skill 调用',
      condition: '条件分支',
      llm: '模型回答',
      human: '人工确认',
      end: '结束',
    }[type] || type
  )
}

function truncate(value, max = 42) {
  const text = String(value ?? '')
  return text.length > max ? `${text.slice(0, max)}…` : text
}

function nodeFlow(node) {
  if (node.on_true || node.on_false) {
    return `true → ${node.on_true || '—'} · false → ${node.on_false || '—'}`
  }
  if (node.next) return `→ ${node.next}`
  return '结束'
}

function nodeConfig(node) {
  if (node.type === 'skill') return node.skill_id || '—'
  if (node.type === 'llm') return `${node.prompt_id || '—'} ← ${node.input_from || '—'}`
  if (node.type === 'condition') {
    const value =
      node.value === undefined || node.value === null ? '' : ` ${JSON.stringify(node.value)}`
    return `${node.field || '—'} ${node.operator || 'exists'}${value}`
  }
  if (node.type === 'memory') return `最近 ${node.max_messages} 条消息`
  if (node.type === 'human') return '等待人工确认'
  if (node.type === 'end') return node.answer ? `固定回答：${truncate(node.answer, 28)}` : '返回上游结果'
  return '—'
}

function runSummary(run) {
  if (run.error) return `错误：${run.error}`
  if (run.answer_preview) return run.answer_preview
  return '—'
}

async function loadList() {
  const data = await workflowsApi.adminList()
  workflows.value = data?.items || []
  if (!workflows.value.length) {
    selectedId.value = ''
    detail.value = null
    runs.value = []
    runsTotal.value = 0
    return
  }
  const exists = workflows.value.some((item) => item.workflow_id === selectedId.value)
  if (!exists) {
    selectedId.value = workflows.value[0].workflow_id
    detail.value = null
    runs.value = []
    runsTotal.value = 0
    runOffset.value = 0
    runStatus.value = ''
  }
}

async function loadDetail(id) {
  if (!id) return
  detailLoading.value = true
  try {
    const data = await workflowsApi.adminDetail(id)
    if (selectedId.value === id) detail.value = data
  } finally {
    if (selectedId.value === id) detailLoading.value = false
  }
}

async function loadRuns(id) {
  if (!id) return
  runsLoading.value = true
  try {
    const data = await workflowsApi.adminRuns(id, {
      limit: runPageSize,
      offset: runOffset.value,
      status: runStatus.value,
    })
    if (selectedId.value === id) {
      runs.value = data?.items || []
      runsTotal.value = data?.total || 0
    }
  } finally {
    if (selectedId.value === id) runsLoading.value = false
  }
}

async function refreshAll() {
  if (!isAdmin.value) return
  loading.value = true
  errorMessage.value = ''
  try {
    await loadList()
    if (selectedId.value) {
      detailLoading.value = true
      runsLoading.value = true
      await Promise.all([loadDetail(selectedId.value), loadRuns(selectedId.value)])
    }
  } catch (error) {
    if (handleAuthError(error)) return
    errorMessage.value = error?.message || '加载工作流管理数据失败。'
  } finally {
    loading.value = false
  }
}

async function selectWorkflow(item) {
  if (!item || (item.workflow_id === selectedId.value && detail.value)) return
  selectedId.value = item.workflow_id
  detail.value = null
  runs.value = []
  runsTotal.value = 0
  runOffset.value = 0
  runStatus.value = ''
  errorMessage.value = ''
  notice.value = ''
  detailLoading.value = true
  runsLoading.value = true
  try {
    await Promise.all([
      loadDetail(item.workflow_id),
      loadRuns(item.workflow_id),
    ])
  } catch (error) {
    if (handleAuthError(error)) return
    errorMessage.value = error?.message || '加载工作流详情失败。'
  }
}

async function toggleWorkflowEnabled(item) {
  if (!item?.workflow_id) return
  const action = item.enabled ? '停用' : '启用'
  if (item.enabled) {
    const confirmed = window.confirm(
      `确认停用工作流「${item.name || item.workflow_id}」？停用后普通用户将无法调用它，历史执行记录会保留。`,
    )
    if (!confirmed) return
  }
  busyId.value = item.workflow_id
  errorMessage.value = ''
  notice.value = ''
  try {
    const data = item.enabled
      ? await workflowsApi.adminDisable(item.workflow_id)
      : await workflowsApi.adminEnable(item.workflow_id)
    notice.value = `已${action}工作流：${data.name || data.workflow_id}（${data.workflow_id}）`
    await refreshAll()
  } catch (error) {
    if (handleAuthError(error)) return
    errorMessage.value = error?.message || `${action}工作流失败。`
  } finally {
    busyId.value = ''
  }
}

async function activateVersion(version) {
  if (!detail.value) return
  const workflowName = detail.value.name || detail.value.workflow_id
  const confirmed = window.confirm(
    `确认将工作流「${workflowName}」切换到版本 ${version}？之后的新执行将使用该版本定义。`,
  )
  if (!confirmed) return
  busyVersion.value = version
  busyId.value = detail.value.workflow_id
  errorMessage.value = ''
  notice.value = ''
  try {
    const data = await workflowsApi.adminActivateVersion(detail.value.workflow_id, version)
    notice.value = `已将工作流 ${data.workflow_id} 的当前版本切换为 ${data.current_version}。`
    await refreshAll()
  } catch (error) {
    if (handleAuthError(error)) return
    errorMessage.value = error?.message || '切换工作流版本失败。'
  } finally {
    busyVersion.value = ''
    busyId.value = ''
  }
}

async function applyRunFilter() {
  if (!selectedId.value) return
  runOffset.value = 0
  errorMessage.value = ''
  try {
    await loadRuns(selectedId.value)
  } catch (error) {
    if (handleAuthError(error)) return
    errorMessage.value = error?.message || '过滤执行记录失败。'
  }
}

async function changeRunPage(direction) {
  if (!selectedId.value) return
  const nextOffset = runOffset.value + direction * runPageSize
  if (nextOffset < 0) return
  runOffset.value = nextOffset
  errorMessage.value = ''
  try {
    await loadRuns(selectedId.value)
  } catch (error) {
    if (handleAuthError(error)) return
    errorMessage.value = error?.message || '加载执行记录失败。'
  }
}

async function openRunModal(run) {
  if (!run?.run_id) return
  runModalOpen.value = true
  selectedRun.value = null
  runDetailLoading.value = true
  errorMessage.value = ''
  try {
    selectedRun.value = await workflowsApi.adminRunDetail(run.run_id)
  } catch (error) {
    if (handleAuthError(error)) return
    errorMessage.value = error?.message || '加载执行记录详情失败。'
    runModalOpen.value = false
  } finally {
    runDetailLoading.value = false
  }
}

function closeRunModal() {
  runModalOpen.value = false
  selectedRun.value = null
  runDetailLoading.value = false
}

function handleLogout() {
  logoutUser()
  router.replace({ name: 'login' })
}

onMounted(async () => {
  if (isAdmin.value) await refreshAll()
})
</script>

<style scoped>
.workflows-shell {
  min-height: 100vh;
  background:
    radial-gradient(1100px 520px at 8% -10%, rgba(47, 91, 234, 0.12), transparent 60%),
    var(--color-bg);
}
.workflows-layout {
  display: grid;
  grid-template-columns: 264px minmax(0, 1fr);
  min-height: 100vh;
}
.workflows-sidebar {
  display: flex;
  flex-direction: column;
  gap: 26px;
  padding: 26px 20px;
  background: rgba(255, 255, 255, 0.92);
  border-right: 1px solid var(--color-border);
  backdrop-filter: blur(12px);
}
.brand {
  display: flex;
  align-items: center;
  gap: 12px;
  text-decoration: none;
}
.brand-mark {
  display: grid;
  place-items: center;
  width: 40px;
  height: 40px;
  border-radius: 13px;
  color: #fff;
  font-weight: 800;
  background: linear-gradient(135deg, #3d6df2, #2448cb);
  box-shadow: 0 10px 22px rgba(47, 91, 234, 0.28);
}
.brand-copy {
  display: flex;
  flex-direction: column;
  line-height: 1.25;
}
.brand-copy strong {
  color: var(--color-ink);
  font-size: 15px;
}
.brand-copy small {
  color: var(--color-muted);
  font-size: 11px;
}
.side-nav {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.side-link {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 11px 12px;
  border-radius: 12px;
  color: var(--color-text);
  font-size: 14px;
  text-decoration: none;
}
.side-link:hover {
  background: #f4f7ff;
}
.side-link.is-active {
  background: var(--color-primary-soft);
  color: var(--color-primary-dark);
  font-weight: 700;
}
.side-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: currentColor;
  opacity: 0.65;
}
.side-note {
  padding: 14px;
  border: 1px solid var(--color-border);
  border-radius: 14px;
  background: #f8faff;
  color: var(--color-muted);
  font-size: 12px;
  line-height: 1.65;
}
.side-note p {
  margin: 0;
}
.side-note-title {
  margin-bottom: 6px !important;
  color: var(--color-ink);
  font-weight: 700;
}
.side-footer {
  margin-top: auto;
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.side-user {
  display: flex;
  align-items: center;
  gap: 10px;
}
.avatar {
  display: grid;
  place-items: center;
  width: 34px;
  height: 34px;
  border-radius: 50%;
  background: #e8eeff;
  color: var(--color-primary-dark);
  font-weight: 700;
  font-size: 13px;
}
.user-copy {
  display: flex;
  flex-direction: column;
  min-width: 0;
}
.user-copy strong {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--color-ink);
  font-size: 13px;
}
.user-copy small {
  color: var(--color-muted);
  font-size: 11px;
}
.logout-button,
.ghost-button {
  padding: 8px 14px;
  border: 1px solid var(--color-border);
  border-radius: 10px;
  background: #fff;
  color: var(--color-text);
  font-size: 12px;
}
.logout-button:hover,
.ghost-button:hover:not(:disabled) {
  border-color: #c8d3f2;
  background: #f7f9ff;
}
.ghost-button:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}
.workflows-content {
  width: min(1240px, 100%);
  margin: 0 auto;
  padding: 34px 30px 56px;
}
.page-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 18px;
  margin-bottom: 22px;
}
.eyebrow {
  margin: 0 0 6px;
  color: var(--color-primary);
  font-size: 11px;
  font-weight: 800;
  letter-spacing: 0.12em;
}
.page-head h1 {
  margin: 0;
  color: var(--color-ink);
  font-size: 28px;
  letter-spacing: -0.02em;
}
.page-sub {
  margin: 8px 0 0;
  color: var(--color-muted);
  font-size: 13px;
}
.alert-banner,
.notice-banner {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  margin-bottom: 16px;
  padding: 11px 14px;
  border-radius: 12px;
  font-size: 13px;
}
.alert-banner {
  border: 1px solid #f3c6c6;
  background: #fff5f5;
  color: #9e2f2f;
}
.notice-banner {
  border: 1px solid #b9e2cf;
  background: #f1fbf6;
  color: #1d6b49;
}
.notice-close {
  border: 0;
  background: transparent;
  color: inherit;
  font-size: 22px;
  line-height: 1;
  cursor: pointer;
}
.panel {
  margin-bottom: 20px;
  padding: 20px 22px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-md);
  background: #fff;
  box-shadow: 0 8px 24px rgba(20, 33, 61, 0.04);
}
.empty-panel {
  text-align: center;
  color: var(--color-muted);
}
.empty-panel h2 {
  margin: 0 0 8px;
  color: var(--color-ink);
}
.primary-link {
  display: inline-block;
  margin-top: 8px;
  color: var(--color-primary-dark);
  font-weight: 700;
}
.panel-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 14px;
  margin-bottom: 14px;
}
.panel-head h2,
.panel-head h3 {
  margin: 0;
  color: var(--color-ink);
  font-size: 17px;
}
.panel-head p {
  margin: 5px 0 0;
  color: var(--color-muted);
  font-size: 12px;
  line-height: 1.65;
}
.count-pill {
  padding: 5px 10px;
  border-radius: 999px;
  background: var(--color-primary-soft);
  color: var(--color-primary-dark);
  font-size: 11px;
  font-weight: 700;
  white-space: nowrap;
}
.panel-state {
  padding: 28px 12px;
  color: var(--color-muted);
  font-size: 13px;
  text-align: center;
}
.stats-row {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 14px;
  margin-bottom: 20px;
}
.stat-card {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 16px 18px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-md);
  background: linear-gradient(145deg, #ffffff, #f7f9ff);
  box-shadow: 0 8px 24px rgba(20, 33, 61, 0.04);
}
.stat-card span {
  color: var(--color-muted);
  font-size: 12px;
}
.stat-card strong {
  color: var(--color-ink);
  font-size: 24px;
  line-height: 1.1;
}
.table-wrap {
  overflow-x: auto;
}
.data-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
}
.data-table th,
.data-table td {
  padding: 11px 10px;
  border-bottom: 1px solid #eef1f7;
  text-align: left;
  vertical-align: top;
}
.data-table th {
  color: var(--color-muted);
  font-size: 11px;
  font-weight: 700;
  white-space: nowrap;
}
.data-table tr.is-selected td {
  background: #f5f8ff;
}
.sub-line {
  display: block;
  margin-top: 3px;
  color: var(--color-muted);
  font-size: 11px;
}
.status-badge,
.run-badge {
  display: inline-block;
  padding: 3px 8px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 700;
  white-space: nowrap;
}
.status-badge.is-enabled,
.run-badge.is-success {
  background: #e9f8ef;
  color: #1a7448;
}
.status-badge.is-disabled,
.run-badge.is-failed {
  background: #fdeeee;
  color: #a13a3a;
}
.status-badge.is-deprecated {
  background: #fff4e2;
  color: #9a6214;
}
.run-badge.is-running {
  background: #e8f2ff;
  color: #2456c4;
}
.run-badge.is-waiting {
  background: #f1ecff;
  color: #6136b8;
}
.muted {
  color: var(--color-muted);
  font-size: 12px;
}
.action-cell {
  white-space: nowrap;
}
.link-button {
  padding: 0;
  margin-right: 10px;
  border: 0;
  background: transparent;
  color: var(--color-primary-dark);
  font-size: 12px;
  font-weight: 700;
  cursor: pointer;
}
.link-button.danger {
  color: #b33b3b;
}
.link-button:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}
code {
  padding: 2px 5px;
  border-radius: 5px;
  background: #f1f4fa;
  color: var(--color-ink);
  font-size: 11px;
}
.detail-head {
  align-items: center;
}
.detail-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-shrink: 0;
}
.primary-button {
  padding: 9px 14px;
  border: 0;
  border-radius: 10px;
  background: linear-gradient(135deg, #3d6df2, #2448cb);
  color: #fff;
  font-size: 12px;
  font-weight: 700;
  cursor: pointer;
}
.primary-button.is-danger {
  background: linear-gradient(135deg, #d45a5a, #b33b3b);
}
.primary-button:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}
.meta-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px 18px;
  margin: 0;
}
.meta-grid > div {
  padding: 10px 12px;
  border: 1px solid #eef1f7;
  border-radius: 10px;
  background: #fafbff;
}
.meta-grid dt {
  margin-bottom: 4px;
  color: var(--color-muted);
  font-size: 11px;
  font-weight: 700;
}
.meta-grid dd {
  margin: 0;
  color: var(--color-ink);
  font-size: 13px;
  font-weight: 600;
  word-break: break-word;
}
.hint-line {
  margin: 12px 0 0;
  color: var(--color-muted);
  font-size: 12px;
}
.runs-toolbar {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-shrink: 0;
}
.filter-label {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: var(--color-muted);
  font-size: 12px;
}
.filter-label select {
  padding: 6px 8px;
  border: 1px solid var(--color-border);
  border-radius: 8px;
  background: #fff;
  color: var(--color-text);
  font-size: 12px;
}
.preview-cell {
  max-width: 260px;
  color: var(--color-text);
  font-size: 12px;
  line-height: 1.55;
  word-break: break-word;
}
.pagination {
  display: flex;
  justify-content: center;
  align-items: center;
  gap: 14px;
  margin-top: 14px;
}
.modal-backdrop {
  position: fixed;
  inset: 0;
  z-index: 40;
  display: grid;
  place-items: center;
  padding: 24px;
  background: rgba(17, 27, 48, 0.42);
  backdrop-filter: blur(3px);
}
.run-modal {
  display: flex;
  flex-direction: column;
  width: min(820px, 100%);
  max-height: 86vh;
  overflow: hidden;
  border: 1px solid var(--color-border);
  border-radius: 18px;
  background: #fff;
  box-shadow: 0 24px 60px rgba(17, 27, 48, 0.24);
}
.modal-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
  padding: 18px 22px 12px;
  border-bottom: 1px solid #eef1f7;
}
.modal-head h2 {
  margin: 0;
  color: var(--color-ink);
  font-size: 18px;
}
.modal-body {
  overflow-y: auto;
  padding: 18px 22px 22px;
}
.modal-block {
  margin-top: 16px;
}
.modal-block h3 {
  margin: 0 0 8px;
  color: var(--color-ink);
  font-size: 14px;
}
.answer-box,
.modal-error {
  padding: 12px 14px;
  border-radius: 12px;
  font-size: 13px;
  line-height: 1.7;
  white-space: pre-wrap;
  word-break: break-word;
}
.answer-box {
  border: 1px solid #dce5fb;
  background: #f7f9ff;
  color: var(--color-text);
}
.modal-error {
  border: 1px solid #f3c6c6;
  background: #fff5f5;
  color: #9e2f2f;
}
.state-details {
  margin-top: 16px;
}
.state-details summary {
  color: var(--color-primary-dark);
  font-size: 12px;
  font-weight: 700;
  cursor: pointer;
}
.json-block {
  max-height: 320px;
  margin: 10px 0 0;
  overflow: auto;
  padding: 12px;
  border-radius: 10px;
  background: #101827;
  color: #dbe6ff;
  font-size: 11px;
  line-height: 1.6;
  white-space: pre;
}
@media (max-width: 960px) {
  .workflows-layout {
    grid-template-columns: 1fr;
  }
  .workflows-sidebar {
    border-right: 0;
    border-bottom: 1px solid var(--color-border);
  }
  .stats-row,
  .meta-grid {
    grid-template-columns: 1fr;
  }
  .panel-head {
    flex-wrap: wrap;
  }
}
</style>