<template>
  <div class="account-shell">
    <div class="account-layout">
      <aside class="account-sidebar">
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
          <span class="side-link is-active" aria-current="page">
            <span class="side-dot" aria-hidden="true"></span>
            账户与额度
          </span>
          <router-link v-if="isAdmin" class="side-link" :to="{ name: 'skills' }">
            <span class="side-dot" aria-hidden="true"></span>
            Skill 管理
          </router-link>
          <router-link v-if="isAdmin" class="side-link" :to="{ name: 'workflows' }">
            <span class="side-dot" aria-hidden="true"></span>
            工作流管理
          </router-link>
        </nav>

        <div class="side-note">
          <p class="side-note-title">额度规则</p>
          <p>每次模型调用前按当前模型倍率预扣，结束后按真实输入/输出 Token 倍率结算；未配置的模型按 1:1 计费，失败会整笔退回预扣。</p>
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

      <main class="account-content">
        <header class="page-head">
          <div>
            <p class="eyebrow">TOKEN ACCOUNT</p>
            <h1>账户与额度</h1>
            <p class="page-sub">查看可用 Token、冻结额度与每一笔变动流水。</p>
          </div>
          <button type="button" class="ghost-button" :disabled="loading" @click="loadAll">
            {{ loading ? '刷新中…' : '刷新' }}
          </button>
        </header>

        <div v-if="errorMessage" class="alert-banner" role="alert">
          <span>{{ errorMessage }}</span>
          <button type="button" class="notice-close" aria-label="关闭错误" @click="errorMessage = ''">×</button>
        </div>
        <div v-if="notice" class="notice-banner" role="status">{{ notice }}</div>

        <section class="summary-grid" aria-label="额度概览">
          <article class="summary-card summary-card--primary">
            <span class="summary-label">可用余额</span>
            <strong class="summary-value">{{ formatNumber(balance.balance) }}</strong>
            <span class="summary-hint">Token</span>
          </article>
          <article class="summary-card">
            <span class="summary-label">冻结中</span>
            <strong class="summary-value">{{ formatNumber(balance.frozen) }}</strong>
            <span class="summary-hint">预扣尚未结算</span>
          </article>
          <article class="summary-card">
            <span class="summary-label">总额度</span>
            <strong class="summary-value">{{ formatNumber(balance.total) }}</strong>
            <span class="summary-hint">可用 + 冻结</span>
          </article>
        </section>

        <section class="panel" aria-label="Token 流水">
          <div class="panel-head">
            <div>
              <h2>Token 流水</h2>
              <p>预扣、结算退回、充值都会在这里留下记录。</p>
            </div>
            <span class="count-pill">{{ ledger.total }} 条记录</span>
          </div>

          <div v-if="ledgerLoading" class="panel-state">正在读取流水…</div>
          <div v-else-if="!ledger.items.length" class="panel-state">暂无流水记录。</div>
          <div v-else class="table-wrap">
            <table class="data-table">
              <thead>
                <tr>
                  <th>时间</th>
                  <th>类型</th>
                  <th>变动</th>
                  <th>变动后余额</th>
                  <th>说明</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="item in ledger.items" :key="item.id">
                  <td class="nowrap">{{ formatTime(item.created_at) }}</td>
                  <td><span class="type-badge" :class="typeClass(item.biz_type)">{{ typeLabel(item.biz_type) }}</span></td>
                  <td :class="item.delta >= 0 ? 'delta-plus' : 'delta-minus'">
                    {{ item.delta >= 0 ? '+' : '' }}{{ formatNumber(item.delta) }}
                  </td>
                  <td>{{ formatNumber(item.balance_after) }}</td>
                  <td class="remark-cell">{{ item.remark || item.biz_id || '—' }}</td>
                </tr>
              </tbody>
            </table>
          </div>

          <div v-if="ledger.total > ledger.page_size" class="pager">
            <button type="button" class="ghost-button" :disabled="ledgerPage <= 1 || ledgerLoading" @click="changeLedgerPage(ledgerPage - 1)">
              上一页
            </button>
            <span>第 {{ ledgerPage }} / {{ totalLedgerPages }} 页</span>
            <button type="button" class="ghost-button" :disabled="ledgerPage >= totalLedgerPages || ledgerLoading" @click="changeLedgerPage(ledgerPage + 1)">
              下一页
            </button>
          </div>
        </section>

        <section v-if="isAdmin" class="admin-wrap" aria-label="管理员操作">
          <div class="section-title">
            <div>
              <p class="eyebrow">ADMIN ONLY</p>
              <h2>管理员模拟充值</h2>
            </div>
            <p class="section-sub">当前登录账号为管理员，可为任意用户增加 Token 并查看账本；同一幂等键重复提交不会重复入账。</p>
          </div>

          <div class="admin-grid">
            <form class="panel recharge-form" @submit.prevent="submitRecharge">
              <h3>充值入账</h3>
              <label>
                <span>用户 ID</span>
                <input v-model.number="rechargeForm.user_id" type="number" min="1" required placeholder="例如 2" />
              </label>
              <label>
                <span>充值额度（Token）</span>
                <input v-model.number="rechargeForm.amount" type="number" min="1" step="1" required placeholder="例如 10000" />
              </label>
              <label>
                <span>幂等键</span>
                <input v-model.trim="rechargeForm.idempotency_key" type="text" maxlength="100" required />
              </label>
              <label>
                <span>备注</span>
                <input v-model.trim="rechargeForm.remark" type="text" maxlength="200" placeholder="管理员模拟充值" />
              </label>
              <button type="submit" class="primary-button" :disabled="recharging">
                {{ recharging ? '入账中…' : '确认充值' }}
              </button>
            </form>

            <div class="panel">
              <div class="panel-head panel-head--compact">
                <h3>账户列表</h3>
                <span class="count-pill">{{ accounts.total }} 个账户</span>
              </div>
              <div v-if="!accounts.items.length" class="panel-state">暂无账户。</div>
              <div v-else class="table-wrap table-wrap--short">
                <table class="data-table">
                  <thead>
                    <tr>
                      <th>用户</th>
                      <th>角色</th>
                      <th>可用</th>
                      <th>冻结</th>
                      <th>操作</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="item in accounts.items" :key="item.user_id">
                      <td>
                        <strong>{{ item.username || '未命名' }}</strong>
                        <small class="sub-line">ID {{ item.user_id }}</small>
                      </td>
                      <td>{{ item.role }}</td>
                      <td>{{ formatNumber(item.balance) }}</td>
                      <td>{{ formatNumber(item.frozen) }}</td>
                      <td class="action-cell">
                        <button type="button" class="link-button" @click="pickUser(item.user_id)">充值</button>
                        <button type="button" class="link-button" @click="inspectUser(item.user_id)">流水</button>
                        <button type="button" class="link-button" @click="reconcile(item.user_id)">对账</button>
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
          </div>

          <div class="panel model-panel" aria-label="模型计费配置">
            <div class="panel-head">
              <div>
                <h3>模型计费配置</h3>
                <p>按提供方 + 模型名配置输入/输出 Token 倍率；未配置或已停用的模型按默认 1:1 扣额度。API Key 仍由后端环境变量管理，不会在此保存或回显。</p>
              </div>
              <span class="count-pill">{{ models.total }} 条配置</span>
            </div>

            <div v-if="models.active" class="active-model-bar">
              <span class="active-model-label">当前生效模型</span>
              <strong>{{ models.active.provider }} / {{ models.active.model }}</strong>
              <span>输入 ×{{ formatMultiplier(models.active.input_multiplier) }} · 输出 ×{{ formatMultiplier(models.active.output_multiplier) }}</span>
              <span class="type-badge" :class="models.active.pricing_source === 'config' ? 'type-settle' : 'type-refund'">
                {{ models.active.pricing_source === 'config' ? '专属配置生效' : '默认 1:1' }}
              </span>
            </div>

            <form class="model-form" @submit.prevent="submitModel">
              <label>
                <span>提供方</span>
                <select v-model="modelForm.provider">
                  <option value="ollama">ollama（本地）</option>
                  <option value="external">external（OpenAI 兼容）</option>
                </select>
              </label>
              <label>
                <span>模型名</span>
                <input v-model.trim="modelForm.model_name" type="text" maxlength="128" required placeholder="例如 qwen3.5:9b" />
              </label>
              <label>
                <span>显示名（可选）</span>
                <input v-model.trim="modelForm.display_name" type="text" maxlength="128" placeholder="例如 本地 Qwen" />
              </label>
              <label>
                <span>输入倍率</span>
                <input v-model.number="modelForm.input_multiplier" type="number" min="0" max="1000" step="0.0001" required />
              </label>
              <label>
                <span>输出倍率</span>
                <input v-model.number="modelForm.output_multiplier" type="number" min="0" max="1000" step="0.0001" required />
              </label>
              <label>
                <span>备注（可选）</span>
                <input v-model.trim="modelForm.remark" type="text" maxlength="255" placeholder="例如 外部旗舰模型" />
              </label>
              <label class="model-check">
                <input v-model="modelForm.enabled" type="checkbox" />
                <span>启用该计价配置</span>
              </label>
              <div class="model-form-actions">
                <button type="submit" class="primary-button" :disabled="savingModel">
                  {{ savingModel ? '保存中…' : editingModelId ? '保存修改' : '新增配置' }}
                </button>
                <button v-if="editingModelId" type="button" class="ghost-button" :disabled="savingModel" @click="resetModelForm">取消编辑</button>
              </div>
            </form>

            <div v-if="modelsLoading" class="panel-state">正在读取模型配置…</div>
            <div v-else-if="!models.items.length" class="panel-state">尚未配置模型倍率，当前全部按 1:1 计费。</div>
            <div v-else class="table-wrap">
              <table class="data-table">
                <thead>
                  <tr>
                    <th>提供方</th>
                    <th>模型</th>
                    <th>输入倍率</th>
                    <th>输出倍率</th>
                    <th>状态</th>
                    <th>备注</th>
                    <th>操作</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="item in models.items" :key="item.id">
                    <td>{{ item.provider }}</td>
                    <td>
                      <strong>{{ item.model_name }}</strong>
                      <small class="sub-line">{{ item.display_name || '未填写显示名' }}</small>
                    </td>
                    <td>×{{ formatMultiplier(item.input_multiplier) }}</td>
                    <td>×{{ formatMultiplier(item.output_multiplier) }}</td>
                    <td>
                      <span class="type-badge" :class="item.enabled ? 'type-grant' : 'type-refund'">{{ item.enabled ? '启用' : '停用' }}</span>
                      <span v-if="item.is_active" class="type-badge type-settle active-tag">当前模型</span>
                    </td>
                    <td class="remark-cell">{{ item.remark || '—' }}</td>
                    <td class="action-cell">
                      <button type="button" class="link-button" @click="startEditModel(item)">编辑</button>
                      <button type="button" class="link-button" @click="deleteModel(item)">删除</button>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>

          <div v-if="adminLedgerUser" class="panel admin-ledger-panel">
            <div class="panel-head panel-head--compact">
              <div>
                <h3>用户 #{{ adminLedgerUser }} 的流水</h3>
                <p>管理员视角，按最新记录倒序。</p>
              </div>
              <button type="button" class="link-button" @click="closeAdminLedger">收起</button>
            </div>
            <div v-if="adminLedgerLoading" class="panel-state">正在读取…</div>
            <div v-else-if="!adminLedger.items.length" class="panel-state">该用户暂无流水。</div>
            <div v-else class="table-wrap">
              <table class="data-table">
                <thead>
                  <tr>
                    <th>时间</th>
                    <th>类型</th>
                    <th>变动</th>
                    <th>变动后余额</th>
                    <th>说明</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="item in adminLedger.items" :key="item.id">
                    <td class="nowrap">{{ formatTime(item.created_at) }}</td>
                    <td><span class="type-badge" :class="typeClass(item.biz_type)">{{ typeLabel(item.biz_type) }}</span></td>
                    <td :class="item.delta >= 0 ? 'delta-plus' : 'delta-minus'">
                      {{ item.delta >= 0 ? '+' : '' }}{{ formatNumber(item.delta) }}
                    </td>
                    <td>{{ formatNumber(item.balance_after) }}</td>
                    <td class="remark-cell">{{ item.remark || item.biz_id || '—' }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </section>
      </main>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { accountApi } from '../api/account'
import { auth, logoutUser } from '../stores/auth'

const router = useRouter()
const loading = ref(false)
const ledgerLoading = ref(false)
const adminLedgerLoading = ref(false)
const recharging = ref(false)
const errorMessage = ref('')
const notice = ref('')

const balance = reactive({ balance: 0, frozen: 0, total: 0 })
const ledger = reactive({ items: [], total: 0, page: 1, page_size: 20 })
const ledgerPage = ref(1)

const accounts = reactive({ items: [], total: 0 })
const adminLedger = reactive({ items: [], total: 0, page: 1, page_size: 20 })
const adminLedgerUser = ref(null)

const modelsLoading = ref(false)
const savingModel = ref(false)
const editingModelId = ref(null)
const models = reactive({ items: [], total: 0, active: null })
const modelForm = reactive({
  provider: 'ollama',
  model_name: '',
  display_name: '',
  input_multiplier: 1,
  output_multiplier: 1,
  enabled: true,
  remark: '',
})

const rechargeForm = reactive({
  user_id: null,
  amount: 10000,
  idempotency_key: newKey(),
  remark: '管理员模拟充值',
})

const isAdmin = computed(() => auth.user?.role === 'ADMIN')
const displayName = computed(() => auth.user?.username || '未登录用户')
const roleName = computed(() => (isAdmin.value ? '管理员' : '普通用户'))
const userInitial = computed(() => (displayName.value || 'U').slice(0, 1).toUpperCase())
const totalLedgerPages = computed(() => Math.max(1, Math.ceil(ledger.total / ledger.page_size)))

function newKey() {
  const stamp = new Date().toISOString().replace(/[-:.TZ]/g, '').slice(0, 14)
  return `recharge-${stamp}-${Math.random().toString(36).slice(2, 6)}`
}

const TYPE_LABELS = {
  GRANT: '初始额度',
  RECHARGE: '充值',
  HOLD: '预扣',
  SETTLE: '结算',
  REFUND: '回滚',
}

function typeLabel(type) {
  return TYPE_LABELS[type] || type
}

function typeClass(type) {
  return `type-${String(type || '').toLowerCase()}`
}

function formatNumber(value) {
  return Number(value || 0).toLocaleString('zh-CN')
}

function formatMultiplier(value) {
  const number = Number(value)
  if (!Number.isFinite(number)) return '1'
  return number.toLocaleString('zh-CN', { maximumFractionDigits: 4 })
}

function formatTime(value) {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleString('zh-CN', { hour12: false })
}

function isAuthError(error) {
  return error?.status === 401
}

function handleAuthError(error) {
  if (!isAuthError(error)) return false
  logoutUser()
  router.replace({ name: 'login' })
  return true
}

async function loadBalance() {
  const data = await accountApi.getBalance()
  balance.balance = data?.balance ?? 0
  balance.frozen = data?.frozen ?? 0
  balance.total = data?.total ?? balance.balance + balance.frozen
}

async function loadLedger(page = ledgerPage.value) {
  ledgerLoading.value = true
  try {
    const data = await accountApi.getLedger({ page, page_size: 20 })
    ledger.items = data?.items || []
    ledger.total = data?.total ?? 0
    ledger.page = data?.page ?? page
    ledger.page_size = data?.page_size ?? 20
    ledgerPage.value = ledger.page
  } finally {
    ledgerLoading.value = false
  }
}

async function loadAccounts() {
  if (!isAdmin.value) return
  const data = await accountApi.adminAccounts({ page: 1, page_size: 50 })
  accounts.items = data?.items || []
  accounts.total = data?.total ?? 0
}

async function loadModels() {
  if (!isAdmin.value) return
  modelsLoading.value = true
  try {
    const data = await accountApi.adminModels()
    models.items = data?.items || []
    models.total = data?.total ?? 0
    models.active = data?.active || null
  } finally {
    modelsLoading.value = false
  }
}

async function loadAll() {
  loading.value = true
  errorMessage.value = ''
  try {
    await loadBalance()
    await loadLedger(ledgerPage.value)
    await loadAccounts()
    await loadModels()
  } catch (error) {
    if (handleAuthError(error)) return
    errorMessage.value = error?.message || '加载账户信息失败，请稍后重试。'
  } finally {
    loading.value = false
  }
}

async function changeLedgerPage(page) {
  if (page < 1 || page > totalLedgerPages.value) return
  errorMessage.value = ''
  try {
    await loadLedger(page)
  } catch (error) {
    if (handleAuthError(error)) return
    errorMessage.value = error?.message || '加载流水失败。'
  }
}

function pickUser(userId) {
  rechargeForm.user_id = userId
  notice.value = `已选择用户 #${userId}，填写额度后即可充值。`
}

async function inspectUser(userId) {
  adminLedgerUser.value = userId
  adminLedgerLoading.value = true
  errorMessage.value = ''
  try {
    const data = await accountApi.adminLedger({ user_id: userId, page: 1, page_size: 20 })
    adminLedger.items = data?.items || []
    adminLedger.total = data?.total ?? 0
  } catch (error) {
    if (handleAuthError(error)) return
    errorMessage.value = error?.message || '加载用户流水失败。'
  } finally {
    adminLedgerLoading.value = false
  }
}

function closeAdminLedger() {
  adminLedgerUser.value = null
  adminLedger.items = []
}

async function reconcile(userId) {
  errorMessage.value = ''
  try {
    const data = await accountApi.adminReconcile(userId)
    notice.value = data.ok
      ? `用户 #${userId} 对账通过：可用 ${formatNumber(data.balance)}，冻结 ${formatNumber(data.frozen)}，流水累计一致。`
      : `用户 #${userId} 对账异常：${(data.issues || []).join('；')}`
  } catch (error) {
    if (handleAuthError(error)) return
    errorMessage.value = error?.message || '对账失败。'
  }
}

async function submitRecharge() {
  errorMessage.value = ''
  notice.value = ''
  if (!rechargeForm.user_id || !rechargeForm.amount || rechargeForm.amount <= 0) {
    errorMessage.value = '请填写有效的用户 ID 和充值额度。'
    return
  }
  recharging.value = true
  try {
    const data = await accountApi.adminRecharge({
      user_id: rechargeForm.user_id,
      amount: rechargeForm.amount,
      idempotency_key: rechargeForm.idempotency_key,
      remark: rechargeForm.remark || '管理员模拟充值',
    })
    notice.value = data?.idempotent
      ? `幂等命中：用户 #${rechargeForm.user_id} 此前已按该幂等键入账，本次未重复增加余额。`
      : `充值成功：用户 #${rechargeForm.user_id} 当前可用 ${formatNumber(data?.account?.balance)} Token。`
    rechargeForm.idempotency_key = newKey()
    await Promise.all([loadBalance(), loadLedger(1), loadAccounts()])
    if (adminLedgerUser.value) await inspectUser(adminLedgerUser.value)
  } catch (error) {
    if (handleAuthError(error)) return
    errorMessage.value = error?.message || '充值失败，请稍后重试。'
  } finally {
    recharging.value = false
  }
}

function resetModelForm() {
  editingModelId.value = null
  modelForm.provider = 'ollama'
  modelForm.model_name = ''
  modelForm.display_name = ''
  modelForm.input_multiplier = 1
  modelForm.output_multiplier = 1
  modelForm.enabled = true
  modelForm.remark = ''
}

function startEditModel(item) {
  editingModelId.value = item.id
  modelForm.provider = item.provider
  modelForm.model_name = item.model_name
  modelForm.display_name = item.display_name || ''
  modelForm.input_multiplier = Number(item.input_multiplier)
  modelForm.output_multiplier = Number(item.output_multiplier)
  modelForm.enabled = Boolean(item.enabled)
  modelForm.remark = item.remark || ''
  notice.value = `正在编辑模型配置：${item.provider} / ${item.model_name}`
}

async function submitModel() {
  errorMessage.value = ''
  notice.value = ''
  const input = Number(modelForm.input_multiplier)
  const output = Number(modelForm.output_multiplier)
  if (!modelForm.model_name) {
    errorMessage.value = '请填写模型名。'
    return
  }
  if (!Number.isFinite(input) || !Number.isFinite(output) || input < 0 || output < 0 || input > 1000 || output > 1000) {
    errorMessage.value = '输入/输出倍率必须在 0 到 1000 之间。'
    return
  }
  const payload = {
    provider: modelForm.provider,
    model_name: modelForm.model_name,
    display_name: modelForm.display_name,
    input_multiplier: input,
    output_multiplier: output,
    enabled: modelForm.enabled,
    remark: modelForm.remark,
  }
  savingModel.value = true
  try {
    if (editingModelId.value) {
      await accountApi.adminUpdateModel(editingModelId.value, payload)
      notice.value = `已更新模型配置：${payload.provider} / ${payload.model_name}。`
    } else {
      await accountApi.adminCreateModel(payload)
      notice.value = `已新增模型配置：${payload.provider} / ${payload.model_name}。`
    }
    resetModelForm()
    await loadModels()
  } catch (error) {
    if (handleAuthError(error)) return
    errorMessage.value = error?.message || '保存模型配置失败，请稍后重试。'
  } finally {
    savingModel.value = false
  }
}

async function deleteModel(item) {
  if (!window.confirm(`确认删除模型配置「${item.provider} / ${item.model_name}」？删除后将回退默认 1:1 倍率，历史流水保留。`)) return
  errorMessage.value = ''
  notice.value = ''
  try {
    await accountApi.adminDeleteModel(item.id)
    if (editingModelId.value === item.id) resetModelForm()
    notice.value = `已删除模型配置：${item.provider} / ${item.model_name}。`
    await loadModels()
  } catch (error) {
    if (handleAuthError(error)) return
    errorMessage.value = error?.message || '删除模型配置失败，请稍后重试。'
  }
}

function handleLogout() {
  logoutUser()
  router.replace({ name: 'login' })
}

onMounted(loadAll)
</script>

<style scoped>
.account-shell {
  min-height: 100vh;
  background:
    radial-gradient(1100px 520px at 8% -10%, rgba(47, 91, 234, 0.12), transparent 60%),
    var(--color-bg);
}
.account-layout {
  display: grid;
  grid-template-columns: 264px minmax(0, 1fr);
  min-height: 100vh;
}
.account-sidebar {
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
}
.account-content {
  width: min(1120px, 100%);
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
  font-size: 18px;
  line-height: 1;
}
.summary-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 14px;
  margin-bottom: 20px;
}
.summary-card {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 18px 20px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-md);
  background: #fff;
  box-shadow: 0 8px 24px rgba(20, 33, 61, 0.04);
}
.summary-card--primary {
  border-color: transparent;
  color: #fff;
  background: linear-gradient(135deg, #315be7, #2444b8);
  box-shadow: 0 18px 36px rgba(47, 91, 234, 0.24);
}
.summary-label {
  font-size: 12px;
  opacity: 0.78;
}
.summary-value {
  font-size: 28px;
  font-variant-numeric: tabular-nums;
  letter-spacing: -0.02em;
}
.summary-hint {
  font-size: 11px;
  opacity: 0.65;
}
.panel {
  margin-bottom: 20px;
  padding: 20px 22px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-md);
  background: #fff;
  box-shadow: 0 8px 24px rgba(20, 33, 61, 0.04);
}
.panel-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 14px;
  margin-bottom: 14px;
}
.panel-head--compact {
  align-items: center;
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
.table-wrap {
  overflow-x: auto;
}
.table-wrap--short {
  max-height: 350px;
  overflow-y: auto;
}
.data-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
}
.data-table th {
  padding: 9px 10px;
  border-bottom: 1px solid var(--color-border);
  color: var(--color-muted);
  font-size: 11px;
  font-weight: 700;
  text-align: left;
  white-space: nowrap;
}
.data-table td {
  padding: 11px 10px;
  border-bottom: 1px solid #f0f3fa;
  vertical-align: top;
}
.data-table tbody tr:last-child td {
  border-bottom: 0;
}
.nowrap {
  white-space: nowrap;
  color: var(--color-muted);
  font-size: 12px;
}
.remark-cell {
  max-width: 320px;
  color: var(--color-muted);
  line-height: 1.5;
}
.type-badge {
  display: inline-block;
  padding: 3px 8px;
  border-radius: 999px;
  background: #eef2f9;
  color: #52607a;
  font-size: 11px;
  font-weight: 700;
  white-space: nowrap;
}
.type-grant,
.type-recharge {
  background: #eaf7f1;
  color: #1d6b49;
}
.type-hold {
  background: #fff5e6;
  color: #9a5b00;
}
.type-settle {
  background: #eef2ff;
  color: #2c4db5;
}
.type-refund {
  background: #f1f5f9;
  color: #53627a;
}
.delta-plus {
  color: #1d6b49;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}
.delta-minus {
  color: #b03a3a;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}
.pager {
  display: flex;
  justify-content: center;
  align-items: center;
  gap: 14px;
  margin-top: 14px;
  color: var(--color-muted);
  font-size: 12px;
}
.admin-wrap {
  margin-top: 28px;
}
.section-title {
  margin-bottom: 12px;
}
.section-title h2 {
  margin: 0;
  color: var(--color-ink);
  font-size: 20px;
}
.section-sub {
  margin: 6px 0 0;
  color: var(--color-muted);
  font-size: 12px;
}
.admin-grid {
  display: grid;
  grid-template-columns: minmax(280px, 360px) minmax(0, 1fr);
  gap: 16px;
  align-items: start;
}
.recharge-form {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin-bottom: 0;
}
.recharge-form h3 {
  margin: 0 0 2px;
  color: var(--color-ink);
  font-size: 16px;
}
.recharge-form label {
  display: flex;
  flex-direction: column;
  gap: 5px;
  color: var(--color-muted);
  font-size: 12px;
}
.recharge-form input {
  width: 100%;
  padding: 9px 11px;
  border: 1px solid var(--color-border);
  border-radius: 10px;
  background: #fbfcff;
  color: var(--color-ink);
  font-size: 13px;
}
.recharge-form input:focus {
  outline: 2px solid #b9c9ff;
  border-color: #8fa8f8;
}
.primary-button {
  padding: 10px 14px;
  border: 0;
  border-radius: 10px;
  background: var(--color-primary);
  color: #fff;
  font-size: 13px;
  font-weight: 700;
}
.primary-button:hover:not(:disabled) {
  background: var(--color-primary-dark);
}
.primary-button:disabled {
  opacity: 0.6;
}
.sub-line {
  display: block;
  margin-top: 2px;
  color: var(--color-muted);
  font-size: 11px;
}
.action-cell {
  white-space: nowrap;
}
.link-button {
  padding: 0;
  margin-right: 8px;
  border: 0;
  background: transparent;
  color: var(--color-primary);
  font-size: 12px;
}
.link-button:hover {
  text-decoration: underline;
}
.admin-ledger-panel {
  margin-top: 16px;
}
.model-panel {
  margin-top: 16px;
}
.active-model-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px 14px;
  margin-bottom: 14px;
  padding: 11px 14px;
  border: 1px solid #dbe4ff;
  border-radius: 12px;
  background: #f5f8ff;
  color: var(--color-text);
  font-size: 13px;
}
.active-model-label {
  color: var(--color-muted);
  font-size: 12px;
}
.model-form {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
  align-items: end;
  margin-bottom: 16px;
  padding: 14px;
  border: 1px solid var(--color-border);
  border-radius: 12px;
  background: #fbfcff;
}
.model-form label {
  display: flex;
  flex-direction: column;
  gap: 5px;
  color: var(--color-muted);
  font-size: 12px;
}
.model-form input[type='text'],
.model-form input[type='number'],
.model-form select {
  width: 100%;
  padding: 9px 11px;
  border: 1px solid var(--color-border);
  border-radius: 10px;
  background: #fff;
  color: var(--color-ink);
  font-size: 13px;
}
.model-form input:focus,
.model-form select:focus {
  outline: 2px solid #b9c9ff;
  border-color: #8fa8f8;
}
.model-check {
  flex-direction: row !important;
  align-items: center;
  align-self: center;
  gap: 8px !important;
  color: var(--color-text) !important;
}
.model-check input {
  width: 16px;
  height: 16px;
}
.model-form-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  grid-column: span 2;
}
.active-tag {
  margin-left: 6px;
}
@media (max-width: 900px) {
  .account-layout {
    grid-template-columns: 1fr;
  }
  .account-sidebar {
    display: none;
  }
  .account-content {
    padding: 24px 16px 40px;
  }
  .summary-grid {
    grid-template-columns: 1fr;
  }
  .admin-grid {
    grid-template-columns: 1fr;
  }
  .model-form {
    grid-template-columns: 1fr 1fr;
  }
  .model-form-actions {
    grid-column: span 2;
  }
}
</style>