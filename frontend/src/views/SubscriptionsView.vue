<template>
  <div class="subs-shell">
    <div class="subs-frame">
      <aside class="subs-sidebar">
        <router-link class="sidebar-brand" :to="{ name: 'chat' }">
          <span class="brand-mark">A</span>
          <span class="brand-copy">
            <strong>Agent Studio</strong>
            <small>商业资讯 · 客户服务</small>
          </span>
        </router-link>

        <nav class="side-nav" aria-label="主导航">
          <router-link class="side-link" :to="{ name: 'chat' }">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"
              stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <path d="M21 15a4 4 0 0 1-4 4H8l-5 3V7a4 4 0 0 1 4-4h10a4 4 0 0 1 4 4z" />
            </svg>
            对话工作台
          </router-link>
          <router-link class="side-link" :to="{ name: 'account' }">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"
              stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <rect x="2.5" y="5.5" width="19" height="13" rx="3" />
              <path d="M2.5 10h19" />
              <path d="M16 15h2" />
            </svg>
            账户与额度
          </router-link>
          <span class="side-link is-active" aria-current="page">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"
              stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9" />
              <path d="M10 21h4" />
            </svg>
            订阅推送
          </span>
          <router-link v-if="isAdmin" class="side-link" :to="{ name: 'skills' }">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"
              stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <path d="M12 3 3 8l9 5 9-5-9-5Z" />
              <path d="m3 13 9 5 9-5" />
              <path d="m3 18 9 5 9-5" />
            </svg>
            Skill 管理
          </router-link>
          <router-link v-if="isAdmin" class="side-link" :to="{ name: 'workflows' }">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"
              stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <rect x="3" y="4" width="6" height="5" rx="1" />
              <rect x="15" y="4" width="6" height="5" rx="1" />
              <rect x="9" y="15" width="6" height="5" rx="1" />
              <path d="M6 9v3h12V9M12 12v3" />
            </svg>
            工作流管理
          </router-link>
        </nav>

        <div class="side-note">
          <p class="side-note-title">推送规则</p>
          <p>调度器每 15 秒检查到期任务。没有新内容时只记录，不推送；投递失败可以单独重试。</p>
        </div>

        <div class="side-footer">
          <div class="side-user">
            <span class="user-avatar">{{ userInitial }}</span>
            <span class="side-user-copy">
              <strong>{{ displayName }}</strong>
              <small>{{ roleName }}</small>
            </span>
          </div>
          <button type="button" class="logout-button" @click="handleLogout">退出登录</button>
        </div>
      </aside>

      <div class="subs-content">
        <header class="mobile-topbar">
          <router-link class="mobile-brand" :to="{ name: 'chat' }">
            <span class="brand-mark">A</span>
            <strong>Agent Studio</strong>
          </router-link>
          <router-link class="mobile-back" :to="{ name: 'chat' }">返回聊天</router-link>
        </header>

        <main class="subs-main">
          <header class="page-head">
            <div>
              <p class="eyebrow">SCHEDULED DIGESTS</p>
              <h1>订阅推送</h1>
              <p class="page-sub">
                选择主题和频率，系统会定时检索新增资料、生成摘要，并通过飞书群机器人推送。
              </p>
            </div>
            <button type="button" class="primary-button" @click="openCreate">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"
                stroke-linecap="round" aria-hidden="true">
                <path d="M12 5v14M5 12h14" />
              </svg>
              新建订阅
            </button>
          </header>

          <div v-if="notice.text" class="notice" :class="`notice--${notice.tone}`" role="status">
            <span>{{ notice.text }}</span>
            <button type="button" class="notice-close" aria-label="关闭提示" @click="clearNotice">×</button>
          </div>
          <div v-if="errorMessage" class="alert-banner" role="alert">
            <span>{{ errorMessage }}</span>
            <button type="button" class="notice-close" aria-label="关闭错误" @click="errorMessage = ''">×</button>
          </div>

          <section class="summary-row" aria-label="订阅概览">
            <div class="summary-card">
              <span class="summary-value">{{ subscriptions.length }}</span>
              <span class="summary-label">全部订阅</span>
            </div>
            <div class="summary-card">
              <span class="summary-value">{{ enabledCount }}</span>
              <span class="summary-label">已启用</span>
            </div>
            <div class="summary-card summary-card--note">
              <span class="summary-label">自动执行</span>
              <p>固定间隔或 Cron 定时；到期由后端调度器检查，不需要一直打开聊天页。</p>
            </div>
          </section>

          <div class="content-grid">
            <section class="list-panel" aria-label="订阅列表">
              <div class="section-heading">
                <h2>我的订阅</h2>
                <span class="section-count">{{ subscriptions.length }} 条</span>
              </div>

              <div v-if="loading" class="panel-state">正在读取订阅…</div>
              <div v-else-if="!subscriptions.length" class="empty-state">
                <span class="empty-illustration" aria-hidden="true">
                  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6"
                    stroke-linecap="round" stroke-linejoin="round">
                    <path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9" />
                    <path d="M10 21h4" />
                  </svg>
                </span>
                <h3>还没有订阅</h3>
                <p>创建第一个订阅：填写主题、频率和飞书 Webhook，到时间系统会自动推送摘要。</p>
                <button type="button" class="primary-button" @click="openCreate">创建第一个订阅</button>
              </div>

              <div v-else class="subscription-list">
                <article
                  v-for="item in subscriptions"
                  :key="item.subscription_id"
                  class="subscription-card"
                  :class="{
                    'is-selected': item.subscription_id === selectedId,
                    'is-paused': !item.enabled,
                  }"
                >
                  <header class="card-head">
                    <div class="card-title-wrap">
                      <div class="card-title-row">
                        <h3>{{ item.name }}</h3>
                        <span class="badge" :class="item.enabled ? 'badge--success' : 'badge--neutral'">
                          {{ item.enabled ? '启用中' : '已停用' }}
                        </span>
                      </div>
                      <p class="card-query" :title="item.query">{{ item.query }}</p>
                    </div>
                  </header>

                  <dl class="fact-grid">
                    <div>
                      <dt>推送频率</dt>
                      <dd :title="item.schedule_expr">{{ scheduleLabel(item) }}</dd>
                    </div>
                    <div>
                      <dt>下次运行</dt>
                      <dd>{{ nextRunLabel(item) }}</dd>
                    </div>
                    <div>
                      <dt>资料时效</dt>
                      <dd>最近 {{ item.lookback_days || 7 }} 天</dd>
                    </div>
                    <div>
                      <dt>飞书目标</dt>
                      <dd :title="item.delivery_target">{{ item.delivery_target || '未配置' }}</dd>
                    </div>
                    <div>
                      <dt>上次推送成功</dt>
                      <dd>{{ item.last_success_at ? formatDateTime(item.last_success_at) : '还没有' }}</dd>
                    </div>
                  </dl>

                  <footer class="card-actions">
                    <button
                      type="button"
                      class="card-primary"
                      :disabled="Boolean(runningId) || isItemBusy(item)"
                      @click="runNow(item)"
                    >
                      <span v-if="runningId === item.subscription_id" class="spinner" aria-hidden="true"></span>
                      {{ runningId === item.subscription_id ? '正在执行…' : '立即执行' }}
                    </button>
                    <button
                      type="button"
                      class="card-button"
                      :disabled="isItemBusy(item)"
                      @click="openEdit(item)"
                    >
                      编辑
                    </button>
                    <button
                      type="button"
                      class="card-button"
                      :disabled="isItemBusy(item)"
                      @click="selectSubscription(item.subscription_id)"
                    >
                      {{ item.subscription_id === selectedId ? '刷新记录' : '查看记录' }}
                    </button>
                    <button
                      type="button"
                      class="card-button"
                      :disabled="isItemBusy(item)"
                      @click="toggleEnabled(item)"
                    >
                      {{ item.enabled ? '停用' : '启用' }}
                    </button>
                    <button
                      type="button"
                      class="card-button card-danger"
                      :disabled="isItemBusy(item)"
                      @click="deleteSubscription(item)"
                    >
                      {{ deletingId === item.subscription_id ? '删除中…' : '删除' }}
                    </button>
                  </footer>
                </article>
              </div>
            </section>

            <section class="records-panel" aria-label="运行与投递记录">
              <div class="section-heading">
                <div>
                  <h2>运行与投递</h2>
                  <p v-if="selected" class="section-sub">{{ selected.name }}</p>
                  <p v-else class="section-sub">选择左侧的一条订阅</p>
                </div>
                <button
                  type="button"
                  class="refresh-button"
                  title="刷新记录"
                  aria-label="刷新记录"
                  :disabled="!selected || recordsLoading"
                  @click="loadRecords(selectedId)"
                >
                  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"
                    stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                    <path d="M20 11a8 8 0 1 0-2.3 6.1" />
                    <path d="M20 4v7h-7" />
                  </svg>
                </button>
              </div>

              <div v-if="!selected" class="panel-state">
                创建订阅后，这里会显示每次运行和飞书投递的结果。
              </div>

              <template v-else>
                <div class="records-tabs" role="tablist" aria-label="记录类型">
                  <button
                    type="button"
                    role="tab"
                    class="records-tab"
                    :class="{ 'is-active': activeTab === 'runs' }"
                    :aria-selected="activeTab === 'runs'"
                    @click="activeTab = 'runs'"
                  >
                    运行记录 <span>{{ runs.length }}</span>
                  </button>
                  <button
                    type="button"
                    role="tab"
                    class="records-tab"
                    :class="{ 'is-active': activeTab === 'deliveries' }"
                    :aria-selected="activeTab === 'deliveries'"
                    @click="activeTab = 'deliveries'"
                  >
                    投递记录 <span>{{ deliveries.length }}</span>
                  </button>
                </div>

                <div v-if="recordsLoading" class="panel-state">正在读取记录…</div>

                <template v-else>
                  <div v-if="activeTab === 'runs'">
                    <p v-if="!runs.length" class="empty-inline">
                      还没有运行记录。点击订阅上的“立即执行”，可以立刻做一次摘要并尝试推送。
                    </p>
                    <article
                      v-for="run in runs"
                      :key="run.subscription_run_id"
                      class="record-card"
                    >
                      <header class="record-head">
                        <span class="badge" :class="`badge--${runTone(run.status)}`">
                          {{ runStatusLabel(run.status) }}
                        </span>
                        <span class="record-meta">
                          #{{ run.subscription_run_id }} · {{ triggerLabel(run.trigger_type) }}
                        </span>
                      </header>
                      <p class="record-time">
                        计划：{{ run.scheduled_at ? formatDateTime(run.scheduled_at) : '—' }} ·
                        结束：{{ run.finished_at ? formatDateTime(run.finished_at) : '—' }}
                      </p>
                      <p v-if="run.error" class="record-error">{{ run.error }}</p>
                      <p v-if="runDiagnosticText(run)" class="record-time">{{ runDiagnosticText(run) }}</p>
                      <div v-if="run.delivery" class="delivery-line">
                        <span class="badge" :class="`badge--${deliveryTone(run.delivery.status)}`">
                          {{ deliveryStatusLabel(run.delivery.status) }}
                        </span>
                        <span>飞书 · 第 {{ run.delivery.attempt_count }} 次尝试</span>
                      </div>
                      <details v-if="run.report" class="report-details">
                        <summary>查看已生成摘要</summary>
                        <pre>{{ run.report }}</pre>
                      </details>
                      <button
                        v-if="run.delivery && run.delivery.status === 'FAILED'"
                        type="button"
                        class="card-button retry-button"
                        :disabled="Boolean(retryingId)"
                        @click="retryDelivery(run.delivery)"
                      >
                        <span v-if="retryingId === run.delivery.delivery_id" class="spinner" aria-hidden="true"></span>
                        重试投递
                      </button>
                    </article>
                  </div>

                  <div v-else>
                    <p v-if="!deliveries.length" class="empty-inline">
                      还没有投递记录。只有发现新增内容和生成摘要后才会出现投递。
                    </p>
                    <article
                      v-for="delivery in deliveries"
                      :key="delivery.delivery_id"
                      class="record-card"
                    >
                      <header class="record-head">
                        <span class="badge" :class="`badge--${deliveryTone(delivery.status)}`">
                          {{ deliveryStatusLabel(delivery.status) }}
                        </span>
                        <span class="record-meta">
                          投递 #{{ delivery.delivery_id }} · 运行 #{{ delivery.subscription_run_id }}
                        </span>
                      </header>
                      <p class="record-time">
                        创建：{{ formatDateTime(delivery.created_at) }} ·
                        送达：{{ delivery.delivered_at ? formatDateTime(delivery.delivered_at) : '—' }}
                      </p>
                      <p class="record-kv"><span>目标</span>{{ delivery.target_masked }}</p>
                      <p class="record-kv"><span>尝试</span>{{ delivery.attempt_count }} 次</p>
                      <p v-if="delivery.response_summary" class="record-kv">
                        <span>结果</span>{{ delivery.response_summary }}
                      </p>
                      <button
                        v-if="delivery.status === 'FAILED'"
                        type="button"
                        class="card-button retry-button"
                        :disabled="Boolean(retryingId)"
                        @click="retryDelivery(delivery)"
                      >
                        <span v-if="retryingId === delivery.delivery_id" class="spinner" aria-hidden="true"></span>
                        重试投递
                      </button>
                    </article>
                  </div>
                </template>
              </template>
            </section>
          </div>
        </main>
      </div>
    </div>

    <Teleport to="body">
      <div v-if="formOpen" class="modal-backdrop" @click.self="closeForm" @keydown.esc="closeForm">
        <section
          ref="modalRef"
          class="form-modal"
          role="dialog"
          aria-modal="true"
          aria-labelledby="subs-form-title"
          tabindex="-1"
        >
          <header class="modal-head">
            <div>
              <p class="eyebrow">{{ formMode === 'create' ? 'NEW SUBSCRIPTION' : 'EDIT SUBSCRIPTION' }}</p>
              <h2 id="subs-form-title">{{ formMode === 'create' ? '新建订阅' : '编辑订阅' }}</h2>
            </div>
            <button type="button" class="modal-close" aria-label="关闭" @click="closeForm">×</button>
          </header>

          <form class="subs-form" @submit.prevent="submitForm">
            <div v-if="formMode === 'create'" class="form-tip-row">
              <span>第一次用？可以先用示例填好主题和频率，再粘贴你的飞书 Webhook。</span>
              <button type="button" class="text-button" @click="fillSuggested">填入示例</button>
            </div>

            <label class="field">
              <span>订阅名称</span>
              <input
                v-model.trim="form.name"
                type="text"
                maxlength="128"
                placeholder="例如：AI 商业资讯日报"
                autocomplete="off"
              />
            </label>

            <label class="field">
              <span>订阅主题 / 查询词</span>
              <textarea
                v-model.trim="form.query"
                rows="2"
                maxlength="500"
                placeholder="例如：人工智能 行业 融资 新闻"
              ></textarea>
              <small>系统按这句话检索新增资料，生成带来源的摘要。</small>
            </label>

            <label class="field">
              <span>资料时效</span>
              <div class="lookback-input">
                <input
                  v-model.number="form.lookbackDays"
                  type="number"
                  min="1"
                  max="365"
                  step="1"
                  aria-label="资料时效天数"
                />
                <span>天内发布的资料</span>
              </div>
              <small>只纳入最近 N 天内发布的资料；发布日期无法确认的搜索结果不会进入日报。默认 7 天。</small>
            </label>

            <div class="field">
              <span>推送频率</span>
              <div class="segmented" role="group" aria-label="调度类型">
                <button
                  type="button"
                  class="segmented-button"
                  :class="{ 'is-active': form.scheduleType === 'interval' }"
                  @click="form.scheduleType = 'interval'"
                >
                  固定间隔
                </button>
                <button
                  type="button"
                  class="segmented-button"
                  :class="{ 'is-active': form.scheduleType === 'cron' }"
                  @click="form.scheduleType = 'cron'"
                >
                  Cron 定时
                </button>
              </div>
            </div>

            <div v-if="form.scheduleType === 'interval'" class="field">
              <div class="inline-fields">
                <input
                  v-model.number="form.intervalValue"
                  type="number"
                  min="1"
                  step="1"
                  aria-label="间隔数值"
                />
                <select v-model="form.intervalUnit" aria-label="间隔单位">
                  <option value="s">秒</option>
                  <option value="m">分钟</option>
                  <option value="h">小时</option>
                  <option value="d">天</option>
                </select>
              </div>
              <div class="preset-row">
                <button type="button" class="preset-chip" @click="setIntervalPreset(1, 'h')">每 1 小时</button>
                <button type="button" class="preset-chip" @click="setIntervalPreset(6, 'h')">每 6 小时</button>
                <button type="button" class="preset-chip" @click="setIntervalPreset(1, 'd')">每天</button>
              </div>
              <small>间隔需要在 60 秒到 31 天之间。</small>
            </div>

            <div v-else class="field">
              <input
                v-model.trim="form.cronExpr"
                type="text"
                placeholder="0 9 * * *"
                autocomplete="off"
                spellcheck="false"
              />
              <div class="preset-row">
                <button type="button" class="preset-chip" @click="form.cronExpr = '0 9 * * *'">
                  每天 09:00
                </button>
                <button type="button" class="preset-chip" @click="form.cronExpr = '0 18 * * *'">
                  每天 18:00
                </button>
                <button type="button" class="preset-chip" @click="form.cronExpr = '0 9 * * 0'">
                  每周一 09:00
                </button>
              </div>
              <small>
                Cron 五个字段依次表示分、时、日、月、周（0=周一，6=周日），例如 <code>0 9 * * *</code> 是每天 09:00。
              </small>
            </div>

            <label class="field">
              <span>时区</span>
              <input
                v-model.trim="form.timezone"
                type="text"
                list="subs-timezones"
                placeholder="Asia/Shanghai"
                autocomplete="off"
              />
              <datalist id="subs-timezones">
                <option value="Asia/Shanghai"></option>
                <option value="Asia/Hong_Kong"></option>
                <option value="Asia/Tokyo"></option>
                <option value="Asia/Singapore"></option>
                <option value="UTC"></option>
                <option value="Europe/London"></option>
                <option value="America/New_York"></option>
                <option value="America/Los_Angeles"></option>
              </datalist>
            </label>

            <div class="field">
              <label for="subs-webhook">飞书机器人 Webhook{{ formMode === 'edit' ? '（可选）' : '' }}</label>
              <div class="input-with-button">
                <input
                  id="subs-webhook"
                  v-model.trim="form.webhook"
                  :type="showWebhook ? 'text' : 'password'"
                  autocomplete="off"
                  spellcheck="false"
                  :placeholder="
                    formMode === 'edit'
                      ? '留空表示保持原 Webhook 不变'
                      : '粘贴飞书机器人的 Webhook 地址'
                  "
                />
                <button
                  type="button"
                  class="input-toggle"
                  :aria-label="showWebhook ? '隐藏 Webhook' : '显示 Webhook'"
                  @click="showWebhook = !showWebhook"
                >
                  {{ showWebhook ? '隐藏' : '显示' }}
                </button>
              </div>
              <small v-if="formMode === 'edit' && editingTarget">
                当前：{{ editingTarget }}。留空保持原配置；粘贴新地址会替换。
              </small>
              <small v-else>
                在飞书群添加“自定义机器人”后复制 Webhook；保存后只展示掩码，不会回显完整地址。
              </small>
            </div>

            <div class="field">
              <label for="subs-secret">飞书签名密钥（可选）</label>
              <div class="input-with-button">
                <input
                  id="subs-secret"
                  v-model.trim="form.secret"
                  :type="showSecret ? 'text' : 'password'"
                  autocomplete="off"
                  :placeholder="
                    formMode === 'edit' ? '留空保持原签名密钥' : '机器人启用签名校验时填写'
                  "
                />
                <button
                  type="button"
                  class="input-toggle"
                  :aria-label="showSecret ? '隐藏签名密钥' : '显示签名密钥'"
                  @click="showSecret = !showSecret"
                >
                  {{ showSecret ? '隐藏' : '显示' }}
                </button>
              </div>
            </div>

            <label class="checkbox-field">
              <input v-model="form.enabled" type="checkbox" />
              <span>保存后启用，调度器会按频率自动执行</span>
            </label>

            <p v-if="formError" class="form-error" role="alert">{{ formError }}</p>

            <footer class="modal-actions">
              <button type="button" class="card-button" :disabled="saving" @click="closeForm">
                取消
              </button>
              <button type="submit" class="primary-button" :disabled="saving">
                <span v-if="saving" class="spinner" aria-hidden="true"></span>
                {{ saving ? '保存中…' : formMode === 'create' ? '创建订阅' : '保存修改' }}
              </button>
            </footer>
          </form>
        </section>
      </div>
    </Teleport>
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { subscriptionsApi } from '../api/subscriptions'
import { auth, logoutUser } from '../stores/auth'
import { formatDateTime } from '../utils/format'

const router = useRouter()

const subscriptions = ref([])
const loading = ref(false)
const errorMessage = ref('')
const selectedId = ref(null)
const runs = ref([])
const deliveries = ref([])
const recordsLoading = ref(false)
const activeTab = ref('runs')

const runningId = ref(null)
const togglingId = ref(null)
const deletingId = ref(null)
const retryingId = ref(null)

const notice = reactive({ tone: '', text: '' })
let noticeTimer = null

const formOpen = ref(false)
const formMode = ref('create')
const editingId = ref(null)
const editingTarget = ref('')
const saving = ref(false)
const formError = ref('')
const modalRef = ref(null)
const showWebhook = ref(false)
const showSecret = ref(false)

const form = reactive({
  name: '',
  query: '',
  scheduleType: 'interval',
  intervalValue: 1,
  intervalUnit: 'd',
  lookbackDays: 7,
  cronExpr: '0 9 * * *',
  timezone: 'Asia/Shanghai',
  webhook: '',
  secret: '',
  enabled: true,
})

const selected = computed(
  () =>
    subscriptions.value.find((item) => item.subscription_id === selectedId.value) || null,
)
const enabledCount = computed(() => subscriptions.value.filter((item) => item.enabled).length)
const displayName = computed(() => auth.user?.username || 'demo')
const isAdmin = computed(() => auth.user?.role === 'ADMIN')
const userInitial = computed(() => displayName.value.slice(0, 1).toUpperCase())
const roleName = computed(() => {
  const role = String(auth.user?.role || '').toLowerCase()
  return role === 'admin' ? '管理员' : '普通用户'
})

function showNotice(text, tone = 'success') {
  notice.text = text
  notice.tone = tone
  if (noticeTimer) clearTimeout(noticeTimer)
  noticeTimer = setTimeout(() => {
    notice.text = ''
  }, 8000)
}

function clearNotice() {
  if (noticeTimer) clearTimeout(noticeTimer)
  notice.text = ''
}

function handleAuthError(error) {
  if (error?.status !== 401) return false
  clearNotice()
  logoutUser()
  router.replace({ name: 'login', query: { expired: '1' } })
  return true
}

function handleLogout() {
  clearNotice()
  logoutUser()
  router.replace({ name: 'login' })
}

async function loadRecords(subscriptionId = selectedId.value) {
  if (!subscriptionId) {
    runs.value = []
    deliveries.value = []
    return
  }
  recordsLoading.value = true
  try {
    const [runPage, deliveryPage] = await Promise.all([
      subscriptionsApi.runs(subscriptionId, 20),
      subscriptionsApi.deliveries(subscriptionId, 20),
    ])
    if (selectedId.value !== subscriptionId) return
    runs.value = Array.isArray(runPage?.items) ? runPage.items : []
    deliveries.value = Array.isArray(deliveryPage?.items) ? deliveryPage.items : []
  } catch (error) {
    if (!handleAuthError(error)) {
      errorMessage.value = error?.message || '读取运行记录失败，请稍后重试。'
    }
  } finally {
    if (selectedId.value === subscriptionId) recordsLoading.value = false
  }
}

async function loadSubscriptions(preferredId = null) {
  loading.value = true
  errorMessage.value = ''
  try {
    const data = await subscriptionsApi.list()
    const items = Array.isArray(data?.items) ? data.items : []
    subscriptions.value = items

    const wanted = preferredId ?? selectedId.value
    const nextId =
      wanted && items.some((item) => item.subscription_id === wanted)
        ? wanted
        : items[0]?.subscription_id ?? null

    if (nextId !== selectedId.value) {
      selectedId.value = nextId
      activeTab.value = 'runs'
      runs.value = []
      deliveries.value = []
    }

    if (nextId) {
      await loadRecords(nextId)
    } else {
      recordsLoading.value = false
      runs.value = []
      deliveries.value = []
    }
  } catch (error) {
    if (!handleAuthError(error)) {
      errorMessage.value = error?.message || '读取订阅失败，请稍后重试。'
    }
  } finally {
    loading.value = false
  }
}

async function selectSubscription(id) {
  if (selectedId.value === id) {
    await loadRecords(id)
    return
  }
  selectedId.value = id
  activeTab.value = 'runs'
  runs.value = []
  deliveries.value = []
  await loadRecords(id)
}

function isItemBusy(id) {
  return runningId.value === id || togglingId.value === id || deletingId.value === id
}

function parseInterval(expr) {
  const match = /^(\d+)([smhd]?)$/.exec(String(expr || '').trim())
  if (!match) return null
  const unit = match[2] || 's'
  return { value: Number(match[1]), unit }
}

function intervalLabel(expr) {
  const parsed = parseInterval(expr)
  if (!parsed) return `间隔 ${expr}`
  const unitNames = { s: '秒', m: '分钟', h: '小时', d: '天' }
  return `每 ${parsed.value} ${unitNames[parsed.unit] || '秒'}`
}

function cronLabel(expr) {
  const parts = String(expr || '').trim().split(/\s+/)
  if (parts.length !== 5) return `Cron ${expr}`
  const [minute, hour, day, month, weekday] = parts
  if (/^\d+$/.test(minute) && /^\d+$/.test(hour) && day === '*' && month === '*') {
    const time = `${hour.padStart(2, '0')}:${minute.padStart(2, '0')}`
    if (weekday === '*') return `每天 ${time}`
    if (/^[0-6]$/.test(weekday)) {
      const names = ['一', '二', '三', '四', '五', '六', '日']
      return `每周${names[Number(weekday)]} ${time}`
    }
  }
  return `Cron ${expr}`
}

function scheduleLabel(item) {
  return item.schedule_type === 'interval'
    ? intervalLabel(item.schedule_expr)
    : cronLabel(item.schedule_expr)
}

function nextRunLabel(item) {
  if (!item.enabled) return '未启用'
  return item.next_run_at ? formatDateTime(item.next_run_at) : '待计算'
}

const runStatusMap = {
  RUNNING: '执行中',
  SUCCEEDED: '已推送',
  NO_CHANGE: '无新内容',
  DELIVERY_FAILED: '推送失败',
  FAILED: '执行失败',
}

const deliveryStatusMap = {
  PENDING: '待投递',
  SENDING: '投递中',
  SUCCEEDED: '已送达',
  FAILED: '投递失败',
}

const triggerMap = {
  MANUAL: '手动执行',
  SCHEDULED: '定时触发',
}

function runStatusLabel(status) {
  return runStatusMap[status] || status || '未知'
}

function deliveryStatusLabel(status) {
  return deliveryStatusMap[status] || status || '未知'
}

function triggerLabel(trigger) {
  return triggerMap[trigger] || trigger || '未知'
}

function runDiagnosticText(run) {
  const d = run?.diagnostics
  if (!d || typeof d !== 'object') return ''
  const parts = []
  if (Number.isFinite(d.candidate_documents)) parts.push(`候选 ${d.candidate_documents} 篇`)
  if (d.excluded_documents) parts.push(`已推送排除 ${d.excluded_documents} 篇`)
  if (d.stale_documents) parts.push(`超时效 ${d.stale_documents} 篇`)
  if (d.unknown_time_documents) parts.push(`时间未知 ${d.unknown_time_documents} 篇`)
  if (d.irrelevant_documents) parts.push(`不相关 ${d.irrelevant_documents} 篇`)
  if (Number.isFinite(d.selected_documents)) parts.push(`入选 ${d.selected_documents} 篇`)
  if (d.fixed_site_fallback) parts.push('已尝试固定站点兜底')
  if (d.reason === 'NO_SUBSTANTIVE_DIGEST') parts.push('摘要缺少可引用实质新增，未推送')
  return parts.length ? `检索诊断：${parts.join('，')}` : ''
}

function runTone(status) {
  if (status === 'SUCCEEDED') return 'success'
  if (status === 'NO_CHANGE') return 'neutral'
  if (status === 'RUNNING') return 'running'
  if (status === 'DELIVERY_FAILED' || status === 'FAILED') return 'danger'
  return 'neutral'
}

function deliveryTone(status) {
  if (status === 'SUCCEEDED') return 'success'
  if (status === 'FAILED') return 'danger'
  if (status === 'SENDING') return 'running'
  return 'warning'
}

function showRunNotice(result) {
  if (result?.status === 'SUCCEEDED') {
    showNotice('摘要已生成并推送到飞书。', 'success')
  } else if (result?.status === 'NO_CHANGE') {
    showNotice('这次没有发现新增资料，没有发送推送。', 'info')
  } else if (result?.status === 'DELIVERY_FAILED') {
    showNotice('摘要已生成，但飞书投递失败；可在记录里点击“重试投递”。', 'warning')
  } else {
    showNotice('本次执行失败，请查看运行记录中的错误信息。', 'danger')
  }
}

async function runNow(item) {
  if (runningId.value) return
  const confirmed = window.confirm(
    `立即执行“${item.name}”并尝试推送到飞书？\n\n只有发现新内容时才会生成摘要并发送，本操作会真实调用飞书 Webhook。`,
  )
  if (!confirmed) return

  clearNotice()
  errorMessage.value = ''
  runningId.value = item.subscription_id
  try {
    const result = await subscriptionsApi.run(item.subscription_id)
    showRunNotice(result)
    await loadSubscriptions(item.subscription_id)
  } catch (error) {
    if (!handleAuthError(error)) {
      showNotice(error?.message || '执行失败，请查看运行记录后重试。', 'danger')
      await loadSubscriptions(item.subscription_id)
    }
  } finally {
    runningId.value = null
  }
}

async function toggleEnabled(item) {
  if (togglingId.value) return
  const enabling = !item.enabled
  if (
    !enabling &&
    !window.confirm(`停用“${item.name}”？停用后不会自动执行，历史记录会保留。`)
  ) {
    return
  }

  togglingId.value = item.subscription_id
  try {
    if (enabling) {
      await subscriptionsApi.update(item.subscription_id, { enabled: true })
      showNotice('订阅已启用，调度器会在到期时自动执行。', 'success')
    } else {
      await subscriptionsApi.disable(item.subscription_id)
      showNotice('订阅已停用，可随时重新启用。', 'info')
    }
    await loadSubscriptions(item.subscription_id)
  } catch (error) {
    if (!handleAuthError(error)) {
      errorMessage.value = error?.message || '操作失败，请稍后重试。'
    }
  } finally {
    togglingId.value = null
  }
}

async function deleteSubscription(item) {
  if (deletingId.value) return
  const confirmed = window.confirm(
    `彻底删除订阅“${item.name}”？\n\n该订阅的全部运行记录和投递记录也会一起删除，且不可恢复。\n如果只想暂停，请改用“停用”。`,
  )
  if (!confirmed) return

  clearNotice()
  errorMessage.value = ''
  deletingId.value = item.subscription_id
  try {
    await subscriptionsApi.remove(item.subscription_id)
    showNotice(`订阅“${item.name}”已删除。`, 'info')
    if (selectedId.value === item.subscription_id) selectedId.value = null
    await loadSubscriptions()
  } catch (error) {
    if (!handleAuthError(error)) {
      errorMessage.value = error?.message || '删除订阅失败，请稍后重试。'
    }
  } finally {
    deletingId.value = null
  }
}

async function retryDelivery(delivery) {
  if (retryingId.value) return
  retryingId.value = delivery.delivery_id
  try {
    const result = await subscriptionsApi.retryDelivery(delivery.delivery_id)
    showRunNotice(result)
    await loadSubscriptions(selectedId.value)
  } catch (error) {
    if (!handleAuthError(error)) {
      errorMessage.value = error?.message || '重试投递失败，请稍后再试。'
    }
  } finally {
    retryingId.value = null
  }
}

function resetForm() {
  Object.assign(form, {
    name: '',
    query: '',
    scheduleType: 'interval',
    intervalValue: 1,
    intervalUnit: 'd',
    lookbackDays: 7,
    cronExpr: '0 9 * * *',
    timezone: 'Asia/Shanghai',
    webhook: '',
    secret: '',
    enabled: true,
  })
  formError.value = ''
  showWebhook.value = false
  showSecret.value = false
  editingId.value = null
  editingTarget.value = ''
}

function openCreate() {
  clearNotice()
  resetForm()
  formMode.value = 'create'
  formOpen.value = true
  nextTick(() => modalRef.value?.focus())
}

function openEdit(item) {
  clearNotice()
  resetForm()
  formMode.value = 'edit'
  editingId.value = item.subscription_id
  editingTarget.value = item.delivery_target || ''
  form.name = item.name || ''
  form.query = item.query || ''
  form.timezone = item.timezone || 'Asia/Shanghai'
  form.enabled = Boolean(item.enabled)
  form.lookbackDays = Number(item.lookback_days) || 7
  if (item.schedule_type === 'cron') {
    form.scheduleType = 'cron'
    form.cronExpr = item.schedule_expr || '0 9 * * *'
  } else {
    form.scheduleType = 'interval'
    const interval = parseInterval(item.schedule_expr)
    if (interval) {
      form.intervalValue = interval.value
      form.intervalUnit = interval.unit
    }
  }
  formOpen.value = true
  nextTick(() => modalRef.value?.focus())
}

function closeForm() {
  if (saving.value) return
  formOpen.value = false
  formError.value = ''
}

function fillSuggested() {
  form.name = 'AI 商业资讯日报'
  form.query = '人工智能 行业 融资 新闻'
  form.scheduleType = 'interval'
  form.intervalValue = 1
  form.intervalUnit = 'd'
  form.lookbackDays = 7
  form.timezone = 'Asia/Shanghai'
  form.enabled = true
}

function setIntervalPreset(value, unit) {
  form.scheduleType = 'interval'
  form.intervalValue = value
  form.intervalUnit = unit
}

function buildPayload() {
  const name = form.name.trim()
  if (!name) throw new Error('请先填写订阅名称。')
  const query = form.query.replace(/\s+/g, ' ').trim()
  if (query.length < 2) throw new Error('请填写至少两个字的订阅主题。')
  const lookbackDays = Number(form.lookbackDays)
  if (!Number.isInteger(lookbackDays) || lookbackDays < 1 || lookbackDays > 365) {
    throw new Error('资料时效需要填写 1 到 365 天的整数。')
  }

  let scheduleExpr
  if (form.scheduleType === 'interval') {
    const value = Number(form.intervalValue)
    const factor = { s: 1, m: 60, h: 3600, d: 86400 }[form.intervalUnit]
    if (!Number.isInteger(value) || value < 1 || !factor) {
      throw new Error('固定间隔需要填写大于 0 的整数。')
    }
    const seconds = value * factor
    if (seconds < 60 || seconds > 31 * 86400) {
      throw new Error('固定间隔需要在 60 秒到 31 天之间。')
    }
    scheduleExpr = `${value}${form.intervalUnit}`
  } else {
    scheduleExpr = form.cronExpr.trim()
    if (scheduleExpr.split(/\s+/).length !== 5) {
      throw new Error('Cron 表达式需要 5 个字段（分 时 日 月 周）。')
    }
  }

  const timezone = form.timezone.trim() || 'Asia/Shanghai'
  try {
    new Intl.DateTimeFormat('zh-CN', { timeZone: timezone }).format()
  } catch {
    throw new Error(`无法识别时区“${timezone}”，请填写例如 Asia/Shanghai。`)
  }

  const payload = {
    name,
    query,
    schedule_type: form.scheduleType,
    schedule_expr: scheduleExpr,
    timezone,
    enabled: form.enabled,
    lookback_days: lookbackDays,
  }

  const webhook = form.webhook.trim()
  if (webhook) {
    if (webhook.length < 20 || !/^https?:\/\//i.test(webhook)) {
      throw new Error('Webhook 地址看起来不完整，请粘贴完整的飞书机器人地址。')
    }
    payload.delivery_channel = 'feishu'
    payload.delivery = { webhook, secret: form.secret.trim() }
  } else if (formMode.value === 'create') {
    throw new Error('首次创建订阅需要填写飞书机器人 Webhook。')
  }

  return payload
}

async function submitForm() {
  formError.value = ''
  let payload
  try {
    payload = buildPayload()
  } catch (error) {
    formError.value = error?.message || '请检查表单内容。'
    return
  }

  saving.value = true
  let savedId = editingId.value
  try {
    let result
    if (formMode.value === 'create') {
      result = await subscriptionsApi.create(payload)
      showNotice('订阅已创建。点击“立即执行”可以马上生成并推送一次。', 'success')
    } else {
      result = await subscriptionsApi.update(editingId.value, payload)
      showNotice('订阅已更新。', 'success')
    }
    savedId = result?.subscription_id || savedId
    formOpen.value = false
    resetForm()
    await loadSubscriptions(savedId)
  } catch (error) {
    if (!handleAuthError(error)) {
      formError.value = error?.message || '保存失败，请检查输入后重试。'
    }
  } finally {
    saving.value = false
  }
}

onMounted(() => {
  loadSubscriptions()
})

onBeforeUnmount(() => {
  if (noticeTimer) clearTimeout(noticeTimer)
})
</script>

<style scoped>
.subs-shell {
  height: 100vh;
  height: 100dvh;
  padding: 16px;
  background:
    radial-gradient(circle at 10% 0%, rgba(123, 156, 255, 0.22), transparent 30%),
    radial-gradient(circle at 92% 100%, rgba(123, 156, 255, 0.16), transparent 32%),
    #eef2fb;
}

.subs-frame {
  display: grid;
  grid-template-columns: 264px minmax(0, 1fr);
  height: 100%;
  max-width: 1520px;
  margin: 0 auto;
  overflow: hidden;
  border: 1px solid rgba(255, 255, 255, 0.72);
  border-radius: 24px;
  background: #fff;
  box-shadow: 0 24px 60px rgba(20, 33, 61, 0.13);
}

.subs-sidebar {
  display: flex;
  flex-direction: column;
  min-height: 0;
  padding: 20px 14px 14px;
  overflow-y: auto;
  color: #fff;
  background:
    radial-gradient(circle at 16% 0%, rgba(105, 138, 255, 0.34), transparent 38%),
    linear-gradient(180deg, #0e1937 0%, #101e46 58%, #0b1632 100%);
}

.sidebar-brand {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
  color: #fff;
  text-decoration: none;
}

.brand-mark {
  display: inline-grid;
  flex: none;
  width: 35px;
  height: 35px;
  place-items: center;
  border-radius: 11px;
  background: linear-gradient(135deg, #92acff, #3d63f1);
  color: #fff;
  font-size: 15px;
  font-weight: 700;
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.35);
}

.brand-copy {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}

.brand-copy strong {
  font-size: 14px;
  font-weight: 650;
  letter-spacing: 0.01em;
}

.brand-copy small {
  color: rgba(255, 255, 255, 0.55);
  font-size: 10px;
}

.side-nav {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-top: 28px;
}

.side-link {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 12px;
  border-radius: 11px;
  color: rgba(255, 255, 255, 0.68);
  font-size: 13px;
  font-weight: 500;
  text-decoration: none;
  transition:
    color 0.18s ease,
    background 0.18s ease;
}

.side-link svg {
  flex: none;
  width: 17px;
  height: 17px;
}

.side-link:hover {
  color: #fff;
  background: rgba(255, 255, 255, 0.07);
}

.side-link.is-active {
  color: #fff;
  background: rgba(115, 146, 255, 0.2);
  box-shadow: inset 0 0 0 1px rgba(154, 175, 255, 0.2);
}

.side-note {
  margin-top: 28px;
  padding: 14px;
  border: 1px solid rgba(255, 255, 255, 0.1);
  border-radius: 14px;
  background: rgba(255, 255, 255, 0.05);
}

.side-note-title {
  margin: 0 0 8px;
  color: #fff;
  font-size: 12px;
  font-weight: 600;
}

.side-note p:last-child {
  margin: 0;
  color: rgba(255, 255, 255, 0.54);
  font-size: 11px;
  line-height: 1.75;
}

.side-footer {
  margin-top: auto;
  padding-top: 20px;
}

.side-user {
  display: flex;
  align-items: center;
  gap: 10px;
  padding-top: 16px;
  border-top: 1px solid rgba(255, 255, 255, 0.1);
}

.user-avatar {
  display: inline-grid;
  flex: none;
  width: 32px;
  height: 32px;
  place-items: center;
  border-radius: 10px;
  background: rgba(115, 146, 255, 0.35);
  color: #fff;
  font-size: 12px;
  font-weight: 650;
}

.side-user-copy {
  display: flex;
  flex: 1;
  min-width: 0;
  flex-direction: column;
  gap: 2px;
}

.side-user-copy strong {
  overflow: hidden;
  color: #fff;
  font-size: 12px;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.side-user-copy small {
  color: rgba(255, 255, 255, 0.5);
  font-size: 10px;
}

.logout-button {
  width: 100%;
  margin-top: 12px;
  padding: 8px 10px;
  border: 1px solid rgba(255, 255, 255, 0.12);
  border-radius: 9px;
  background: transparent;
  color: rgba(255, 255, 255, 0.62);
  font-size: 11px;
}

.logout-button:hover {
  border-color: rgba(255, 255, 255, 0.26);
  color: #fff;
}

.subs-content {
  display: flex;
  min-width: 0;
  flex-direction: column;
  overflow: hidden;
}

.mobile-topbar {
  display: none;
}

.subs-main {
  flex: 1;
  min-height: 0;
  padding: 30px clamp(20px, 4vw, 44px) 40px;
  overflow-y: auto;
}

.page-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 20px;
  margin-bottom: 24px;
}

.eyebrow {
  margin: 0 0 8px;
  color: var(--color-primary);
  font-size: 10px;
  font-weight: 700;
  letter-spacing: 0.18em;
}

.page-head h1 {
  margin: 0;
  color: var(--color-ink);
  font-size: clamp(26px, 3vw, 34px);
  letter-spacing: -0.04em;
}

.page-sub {
  max-width: 620px;
  margin: 10px 0 0;
  color: var(--color-muted);
  font-size: 13px;
  line-height: 1.75;
}

.primary-button {
  display: inline-flex;
  flex: none;
  align-items: center;
  justify-content: center;
  gap: 7px;
  min-height: 42px;
  padding: 10px 16px;
  border: none;
  border-radius: 12px;
  background: linear-gradient(135deg, #4b73f5, #2f5bea);
  color: #fff;
  font-size: 13px;
  font-weight: 600;
  box-shadow: 0 8px 20px rgba(35, 68, 190, 0.25);
  transition:
    transform 0.18s ease,
    box-shadow 0.18s ease,
    opacity 0.18s ease;
}

.primary-button svg {
  width: 16px;
  height: 16px;
}

.primary-button:hover:not(:disabled) {
  transform: translateY(-1px);
  box-shadow: 0 10px 24px rgba(35, 68, 190, 0.32);
}

.primary-button:disabled {
  opacity: 0.55;
  box-shadow: none;
}

.notice,
.alert-banner {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 14px;
  margin-bottom: 18px;
  padding: 12px 14px;
  border: 1px solid transparent;
  border-radius: 12px;
  font-size: 12px;
  line-height: 1.65;
}

.notice--success {
  border-color: #cdebd9;
  background: #effaf3;
  color: #17613d;
}

.notice--info {
  border-color: #d8e2ff;
  background: #f2f5ff;
  color: #284ec0;
}

.notice--warning {
  border-color: #f3e0b8;
  background: #fff8eb;
  color: #8a5a10;
}

.notice--danger,
.alert-banner {
  border-color: #f0c7c7;
  background: #fff3f3;
  color: #a42a2a;
}

.notice-close {
  flex: none;
  width: 22px;
  height: 22px;
  padding: 0;
  border: none;
  border-radius: 50%;
  background: transparent;
  color: currentColor;
  font-size: 18px;
  line-height: 1;
  opacity: 0.65;
}

.notice-close:hover {
  opacity: 1;
}

.summary-row {
  display: grid;
  grid-template-columns: 140px 140px minmax(0, 1fr);
  gap: 12px;
  margin-bottom: 26px;
}

.summary-card {
  display: flex;
  min-height: 82px;
  flex-direction: column;
  justify-content: center;
  gap: 4px;
  padding: 14px 16px;
  border: 1px solid var(--color-border);
  border-radius: 14px;
  background: linear-gradient(180deg, #fff, #f9fbff);
}

.summary-value {
  color: var(--color-ink);
  font-size: 25px;
  font-weight: 700;
  letter-spacing: -0.04em;
  line-height: 1;
}

.summary-label {
  color: var(--color-muted);
  font-size: 11px;
}

.summary-card--note {
  justify-content: center;
  background: #f7f9ff;
}

.summary-card--note p {
  margin: 0;
  color: #62708d;
  font-size: 11px;
  line-height: 1.65;
}

.content-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.12fr) minmax(320px, 0.88fr);
  align-items: start;
  gap: 22px;
}

.list-panel,
.records-panel {
  min-width: 0;
}

.section-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  margin-bottom: 12px;
}

.section-heading h2 {
  margin: 0;
  color: var(--color-ink);
  font-size: 17px;
  letter-spacing: -0.02em;
}

.section-count {
  color: var(--color-muted);
  font-size: 11px;
}

.section-sub {
  margin: 4px 0 0;
  overflow: hidden;
  color: var(--color-muted);
  font-size: 11px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.subscription-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.subscription-card {
  padding: 16px;
  border: 1px solid var(--color-border);
  border-radius: 16px;
  background: #fff;
  box-shadow: 0 4px 18px rgba(25, 45, 90, 0.04);
  transition:
    border-color 0.18s ease,
    box-shadow 0.18s ease;
}

.subscription-card:hover {
  border-color: #cfdbfd;
  box-shadow: 0 8px 24px rgba(25, 45, 90, 0.08);
}

.subscription-card.is-selected {
  border-color: #7b9bff;
  box-shadow: 0 8px 24px rgba(47, 91, 234, 0.1);
}

.subscription-card.is-paused {
  background: #fcfdff;
}

.card-title-row {
  display: flex;
  align-items: center;
  gap: 9px;
  min-width: 0;
}

.card-title-row h3 {
  margin: 0;
  overflow: hidden;
  color: var(--color-ink);
  font-size: 16px;
  font-weight: 650;
  letter-spacing: -0.02em;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.card-query {
  display: -webkit-box;
  margin: 8px 0 0;
  overflow: hidden;
  color: var(--color-text);
  font-size: 12px;
  line-height: 1.65;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}

.badge {
  display: inline-flex;
  flex: none;
  align-items: center;
  gap: 5px;
  padding: 4px 8px;
  border-radius: 999px;
  font-size: 10px;
  font-weight: 600;
  white-space: nowrap;
}

.badge--success {
  background: #e8f7ef;
  color: #17613d;
}

.badge--neutral {
  background: #eef2f8;
  color: #64728c;
}

.badge--danger {
  background: #fdecec;
  color: #b12626;
}

.badge--warning {
  background: #fff5e5;
  color: #93620d;
}

.badge--running {
  background: #eef2ff;
  color: #2f5bea;
}

.fact-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px 18px;
  margin: 16px 0 0;
  padding-top: 14px;
  border-top: 1px solid #eef2f9;
}

.fact-grid div {
  min-width: 0;
}

.fact-grid dt {
  margin-bottom: 4px;
  color: #8b96ad;
  font-size: 10px;
}

.fact-grid dd {
  margin: 0;
  overflow: hidden;
  color: #35425f;
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.card-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 16px;
}

.card-primary,
.card-button,
.refresh-button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  min-height: 34px;
  padding: 7px 12px;
  border-radius: 9px;
  font-size: 12px;
  font-weight: 550;
  transition:
    opacity 0.18s ease,
    background 0.18s ease,
    border-color 0.18s ease;
}

.card-primary {
  border: none;
  background: var(--color-primary);
  color: #fff;
}

.card-primary:hover:not(:disabled) {
  background: var(--color-primary-dark);
}

.card-button {
  border: 1px solid var(--color-border);
  background: #fff;
  color: #43516d;
}

.card-button:hover:not(:disabled) {
  border-color: #c9d7fb;
  background: #f7f9ff;
}

.card-danger {
  border-color: #f0c7c7;
  color: #b12626;
}

.card-danger:hover:not(:disabled) {
  border-color: #e3a9a9;
  background: #fff3f3;
}

.card-button:disabled,
.card-primary:disabled {
  cursor: not-allowed;
  opacity: 0.5;
}

.refresh-button {
  flex: none;
  width: 34px;
  padding: 0;
  border: 1px solid var(--color-border);
  background: #fff;
  color: #66738d;
}

.refresh-button svg {
  width: 16px;
  height: 16px;
}

.refresh-button:hover:not(:disabled) {
  border-color: #c9d7fb;
  background: #f7f9ff;
}

.refresh-button:disabled {
  opacity: 0.45;
}

.panel-state {
  padding: 32px 16px;
  border: 1px dashed #dbe3f2;
  border-radius: 14px;
  color: var(--color-muted);
  font-size: 12px;
  line-height: 1.7;
  text-align: center;
}

.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 36px 24px;
  border: 1px dashed #dbe3f2;
  border-radius: 16px;
  background: #fcfdff;
  text-align: center;
}

.empty-illustration {
  display: grid;
  width: 54px;
  height: 54px;
  place-items: center;
  border-radius: 18px;
  background: var(--color-primary-soft);
  color: var(--color-primary);
}

.empty-illustration svg {
  width: 25px;
  height: 25px;
}

.empty-state h3 {
  margin: 16px 0 6px;
  color: var(--color-ink);
  font-size: 16px;
}

.empty-state p {
  max-width: 360px;
  margin: 0 0 16px;
  color: var(--color-muted);
  font-size: 12px;
  line-height: 1.7;
}

.records-panel {
  padding: 16px;
  border: 1px solid var(--color-border);
  border-radius: 18px;
  background: #fbfcff;
}

.records-tabs {
  display: flex;
  gap: 4px;
  margin-bottom: 14px;
  padding: 4px;
  border-radius: 11px;
  background: #eff3fb;
}

.records-tab {
  flex: 1;
  padding: 7px 8px;
  border: none;
  border-radius: 8px;
  background: transparent;
  color: #71809b;
  font-size: 11px;
  font-weight: 550;
}

.records-tab span {
  margin-left: 3px;
  opacity: 0.65;
}

.records-tab.is-active {
  background: #fff;
  color: var(--color-ink);
  box-shadow: 0 2px 8px rgba(25, 45, 90, 0.07);
}

.record-card {
  margin-bottom: 10px;
  padding: 13px;
  border: 1px solid #e7ecf7;
  border-radius: 12px;
  background: #fff;
}

.record-card:last-child {
  margin-bottom: 0;
}

.record-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.record-meta {
  color: #8b96ad;
  font-size: 10px;
  text-align: right;
}

.record-time {
  margin: 8px 0 0;
  color: #8b96ad;
  font-size: 10px;
  line-height: 1.55;
}

.record-error {
  margin: 7px 0 0;
  color: #b12626;
  font-size: 11px;
  line-height: 1.55;
  overflow-wrap: anywhere;
}

.delivery-line {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 8px;
  color: #64728c;
  font-size: 10px;
}

.record-kv {
  display: flex;
  gap: 6px;
  margin: 6px 0 0;
  color: #4e5d79;
  font-size: 10px;
  line-height: 1.55;
  overflow-wrap: anywhere;
}

.record-kv span {
  flex: none;
  color: #909bb0;
}

.report-details {
  margin-top: 8px;
  border-top: 1px solid #eff2f9;
  padding-top: 8px;
}

.report-details summary {
  color: var(--color-primary);
  font-size: 11px;
  cursor: pointer;
}

.report-details pre {
  max-height: 220px;
  margin: 8px 0 0;
  overflow: auto;
  padding: 10px;
  border-radius: 8px;
  background: #f6f8fe;
  color: #42506d;
  font-family: inherit;
  font-size: 10px;
  line-height: 1.7;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.retry-button {
  margin-top: 9px;
}

.empty-inline {
  margin: 0;
  padding: 22px 10px;
  color: var(--color-muted);
  font-size: 11px;
  line-height: 1.7;
  text-align: center;
}

.spinner {
  display: inline-block;
  width: 12px;
  height: 12px;
  border: 2px solid currentColor;
  border-right-color: transparent;
  border-radius: 50%;
  animation: spin 0.7s linear infinite;
}

@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}

.modal-backdrop {
  position: fixed;
  inset: 0;
  z-index: 100;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 20px;
  background: rgba(10, 20, 40, 0.55);
  backdrop-filter: blur(4px);
}

.form-modal {
  width: min(660px, 100%);
  max-height: min(90vh, 900px);
  padding: 26px;
  overflow-y: auto;
  border-radius: 22px;
  background: #fff;
  box-shadow: 0 30px 80px rgba(7, 18, 45, 0.3);
}

.modal-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
}

.modal-head h2 {
  margin: 0;
  color: var(--color-ink);
  font-size: 22px;
  letter-spacing: -0.03em;
}

.modal-close {
  flex: none;
  width: 30px;
  height: 30px;
  padding: 0;
  border: 1px solid var(--color-border);
  border-radius: 50%;
  background: #fff;
  color: #6d7b96;
  font-size: 19px;
  line-height: 1;
}

.subs-form {
  display: flex;
  flex-direction: column;
  gap: 14px;
  margin-top: 18px;
}

.form-tip-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 9px 11px;
  border-radius: 10px;
  background: #f5f8ff;
  color: #5a6b8a;
  font-size: 11px;
  line-height: 1.55;
}

.text-button {
  flex: none;
  padding: 0;
  border: none;
  background: transparent;
  color: var(--color-primary);
  font-size: 11px;
  font-weight: 600;
}

.text-button:hover {
  color: var(--color-primary-dark);
  text-decoration: underline;
}

.field {
  display: flex;
  flex-direction: column;
  gap: 6px;
  color: #43516d;
  font-size: 12px;
  font-weight: 550;
}

.field > span,
.field > label {
  font-weight: 550;
}

.field input,
.field textarea,
.field select {
  width: 100%;
  padding: 9px 11px;
  border: 1px solid #dce4f2;
  border-radius: 10px;
  outline: none;
  background: #fff;
  color: var(--color-text);
  font-weight: 400;
  transition:
    border-color 0.18s ease,
    box-shadow 0.18s ease;
}

.field textarea {
  min-height: 64px;
  resize: vertical;
}

.field input:focus,
.field textarea:focus,
.field select:focus {
  border-color: #8fa8ff;
  box-shadow: 0 0 0 3px rgba(47, 91, 234, 0.1);
}

.field small {
  color: var(--color-muted);
  font-size: 10px;
  font-weight: 400;
  line-height: 1.65;
}

.field code {
  padding: 1px 4px;
  border-radius: 4px;
  background: #f1f5fd;
  color: #4860a0;
  font-size: 10px;
}

.segmented {
  display: inline-flex;
  width: fit-content;
  gap: 4px;
  padding: 4px;
  border-radius: 10px;
  background: #eff3fb;
}

.segmented-button {
  padding: 7px 13px;
  border: none;
  border-radius: 7px;
  background: transparent;
  color: #71809b;
  font-size: 11px;
  font-weight: 550;
}

.segmented-button.is-active {
  background: #fff;
  color: var(--color-ink);
  box-shadow: 0 2px 8px rgba(25, 45, 90, 0.07);
}

.inline-fields {
  display: grid;
  grid-template-columns: minmax(0, 130px) minmax(0, 150px);
  gap: 8px;
}

.lookback-input {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--color-muted);
  font-weight: 400;
}

.lookback-input input {
  width: 110px;
}

.preset-row {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.preset-chip {
  padding: 5px 9px;
  border: 1px solid #dbe4f5;
  border-radius: 999px;
  background: #f9fbff;
  color: #5b6c8b;
  font-size: 10px;
  font-weight: 400;
}

.preset-chip:hover {
  border-color: #b8caf7;
  background: #f2f6ff;
  color: var(--color-primary-dark);
}

.input-with-button {
  display: flex;
  gap: 6px;
}

.input-with-button input {
  flex: 1;
  min-width: 0;
}

.input-toggle {
  flex: none;
  padding: 0 10px;
  border: 1px solid #dce4f2;
  border-radius: 10px;
  background: #fcfdff;
  color: #64728c;
  font-size: 11px;
  font-weight: 500;
}

.input-toggle:hover {
  border-color: #c6d5fb;
  background: #f5f8ff;
}

.checkbox-field {
  display: flex;
  align-items: center;
  gap: 8px;
  color: #43516d;
  font-size: 12px;
  font-weight: 400;
  cursor: pointer;
}

.checkbox-field input {
  width: 15px;
  height: 15px;
  accent-color: var(--color-primary);
}

.form-error {
  margin: 0;
  padding: 9px 11px;
  border-radius: 9px;
  background: #fff1f1;
  color: #a42a2a;
  font-size: 11px;
  line-height: 1.6;
}

.modal-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  padding-top: 4px;
}

.modal-actions .card-button,
.modal-actions .primary-button {
  min-height: 38px;
}

@media (max-width: 1220px) {
  .content-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .records-panel {
    min-height: 220px;
  }
}

@media (max-width: 980px) {
  .subs-shell {
    padding: 0;
  }

  .subs-frame {
    display: block;
    height: 100%;
    border: none;
    border-radius: 0;
    box-shadow: none;
  }

  .subs-sidebar {
    display: none;
  }

  .mobile-topbar {
    display: flex;
    flex: none;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding: 12px 16px;
    border-bottom: 1px solid var(--color-border);
    background: rgba(255, 255, 255, 0.92);
  }

  .mobile-brand {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    color: var(--color-ink);
    font-size: 13px;
    text-decoration: none;
  }

  .mobile-brand .brand-mark {
    width: 28px;
    height: 28px;
    border-radius: 9px;
    font-size: 12px;
  }

  .mobile-back {
    padding: 7px 10px;
    border: 1px solid var(--color-border);
    border-radius: 8px;
    color: #556582;
    font-size: 11px;
    text-decoration: none;
  }

  .subs-content {
    height: calc(100% - 53px);
  }

  .subs-main {
    padding: 22px 16px 30px;
  }

  .summary-row {
    grid-template-columns: 1fr 1fr;
  }

  .summary-card--note {
    grid-column: 1 / -1;
    min-height: 64px;
  }
}

@media (max-width: 640px) {
  .page-head {
    align-items: stretch;
    flex-direction: column;
    margin-bottom: 18px;
  }

  .page-head .primary-button {
    align-self: flex-start;
  }

  .fact-grid {
    grid-template-columns: 1fr;
    gap: 10px;
  }

  .record-head {
    align-items: flex-start;
    flex-direction: column;
    gap: 5px;
  }

  .record-meta {
    text-align: left;
  }

  .form-modal {
    max-height: calc(100vh - 24px);
    padding: 20px;
    border-radius: 18px;
  }

  .modal-backdrop {
    align-items: flex-end;
    padding: 8px;
  }

  .form-tip-row {
    align-items: flex-start;
    flex-direction: column;
    gap: 4px;
  }

  .inline-fields {
    grid-template-columns: minmax(0, 1fr) minmax(0, 1.2fr);
  }
}

@media (prefers-reduced-motion: reduce) {
  .spinner {
    animation-duration: 2s;
  }

  .primary-button,
  .subscription-card,
  .card-button,
  .card-primary {
    transition: none;
  }
}
</style>
