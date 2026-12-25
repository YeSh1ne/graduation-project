<template>
  <div class="skills-shell">
    <div class="skills-layout">
      <aside class="skills-sidebar">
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
          <span class="side-link is-active" aria-current="page">
            <span class="side-dot" aria-hidden="true"></span>
            Skill 管理
          </span>
          <router-link v-if="isAdmin" class="side-link" :to="{ name: 'workflows' }">
            <span class="side-dot" aria-hidden="true"></span>
            工作流管理
          </router-link>
        </nav>

        <div class="side-note">
          <p class="side-note-title">动态 Skill</p>
          <p>上传符合包规范的 ZIP 后无需重启即可注册并调用；新权限可在下方授予 USER 或 SERVICE 角色。</p>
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

      <main class="skills-content">
        <header class="page-head">
          <div>
            <p class="eyebrow">SKILL REGISTRY</p>
            <h1>Skill 管理</h1>
            <p class="page-sub">在线安装、升级、启停、卸载 Skill 包，并配置角色权限。</p>
          </div>
          <button type="button" class="ghost-button" :disabled="loading || !isAdmin" @click="loadAll">
            {{ loading ? '刷新中…' : '刷新' }}
          </button>
        </header>

        <div v-if="errorMessage" class="alert-banner" role="alert">
          <span>{{ errorMessage }}</span>
          <button type="button" class="notice-close" aria-label="关闭错误" @click="errorMessage = ''">×</button>
        </div>
        <div v-if="notice" class="notice-banner" role="status">{{ notice }}</div>

        <section v-if="!isAdmin" class="panel empty-panel">
          <h2>仅管理员可管理 Skill</h2>
          <p>当前账号没有管理员权限。你可以返回对话工作台继续使用已授权的能力。</p>
          <router-link class="primary-link" :to="{ name: 'chat' }">返回对话工作台</router-link>
        </section>

        <template v-else>
          <section class="panel install-panel" aria-label="安装 Skill">
            <div class="panel-head">
              <div>
                <h2>上传 Skill 包</h2>
                <p>ZIP 内需包含 <code>SKILL.md</code>、<code>manifest.json</code> 与 <code>scripts/adapter.py</code>；升级请递增版本号。</p>
              </div>
              <span class="count-pill">仅管理员</span>
            </div>
            <form class="install-form" @submit.prevent="submitInstall">
              <label class="file-picker">
                <span>{{ selectedFile ? selectedFile.name : '选择 .zip 文件' }}</span>
                <input ref="fileInput" type="file" accept=".zip,application/zip" @change="pickFile" />
              </label>
              <button type="submit" class="primary-button" :disabled="installing || !selectedFile">
                {{ installing ? '校验并安装中…' : '上传并在线安装' }}
              </button>
            </form>
            <p class="hint-line">
              安装会执行包内 Python 适配器，请只上传可信代码。入口需为
              <code>app.skills.packages.&lt;skill_id&gt;.scripts.adapter:run</code>，且 SKILL.md 的 name、manifest 的 skill_id 与包名一致。
            </p>
          </section>

          <section class="panel" aria-label="Skill 包列表">
            <div class="panel-head">
              <div>
                <h2>已安装 Skill</h2>
                <p>包含内置包与动态上传包；上传包可卸载，内置包受保护。</p>
              </div>
              <span class="count-pill">{{ packages.length }} 个包</span>
            </div>
            <div v-if="packagesLoading" class="panel-state">正在读取 Skill 包…</div>
            <div v-else-if="!packages.length" class="panel-state">暂无 Skill 包。</div>
            <div v-else class="table-wrap">
              <table class="data-table">
                <thead>
                  <tr>
                    <th>Skill</th>
                    <th>版本</th>
                    <th>来源</th>
                    <th>权限</th>
                    <th>作用域</th>
                    <th>状态</th>
                    <th>操作</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="item in packages" :key="item.skill_id">
                    <td>
                      <strong>{{ item.name || item.skill_id }}</strong>
                      <small class="sub-line">{{ item.skill_id }}</small>
                    </td>
                    <td>{{ item.version || item.disk_version || '—' }}</td>
                    <td>
                      <span class="source-badge" :class="item.source === 'builtin' ? 'is-builtin' : 'is-uploaded'">
                        {{ item.source === 'builtin' ? '内置' : '上传' }}
                      </span>
                    </td>
                    <td>
                      <span v-for="permission in item.permissions" :key="permission" class="perm-chip">{{ permission }}</span>
                      <span v-if="!item.permissions?.length" class="muted">无</span>
                    </td>
                    <td>{{ item.data_scope }}</td>
                    <td>
                      <span class="status-badge" :class="item.enabled ? 'is-enabled' : 'is-disabled'">
                        {{ item.enabled ? '已启用' : '已停用' }}
                      </span>
                    </td>
                    <td class="action-cell">
                      <button type="button" class="link-button" :disabled="busySkillId === item.skill_id" @click="toggleEnabled(item)">
                        {{ item.enabled ? '停用' : '启用' }}
                      </button>
                      <button
                        v-if="item.source === 'uploaded'"
                        type="button"
                        class="link-button danger"
                        :disabled="busySkillId === item.skill_id"
                        @click="removePackage(item)"
                      >
                        卸载
                      </button>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </section>

          <section class="panel" aria-label="角色权限">
            <div class="panel-head">
              <div>
                <h2>角色权限</h2>
                <p>ADMIN 拥有全部权限无需配置；USER 与 SERVICE 可通过以下策略动态授予新 Skill 的权限。</p>
              </div>
              <button type="button" class="primary-button" :disabled="savingPermissions" @click="savePermissions">
                {{ savingPermissions ? '保存中…' : '保存角色权限' }}
              </button>
            </div>
            <div v-if="permissionsLoading" class="panel-state">正在读取权限策略…</div>
            <div v-else class="role-grid">
              <div v-for="role in mutableRoles" :key="role" class="role-card">
                <div class="role-card-head">
                  <h3>{{ role === 'USER' ? '普通用户 USER' : '服务身份 SERVICE（MCP）' }}</h3>
                  <span class="count-pill">{{ selectedPermissions[role].length }} 项</span>
                </div>
                <label v-for="permission in availablePermissions" :key="`${role}-${permission}`" class="perm-option">
                  <input v-model="selectedPermissions[role]" type="checkbox" :value="permission" />
                  <span>{{ permission }}</span>
                </label>
                <p v-if="!availablePermissions.length" class="muted">暂无权限项。</p>
              </div>
            </div>
          </section>
        </template>
      </main>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { skillsApi } from '../api/skills'
import { auth, logoutUser } from '../stores/auth'

const router = useRouter()
const isAdmin = computed(() => auth.user?.role === 'ADMIN')
const displayName = computed(() => auth.user?.username || '未登录用户')
const roleName = computed(() => (isAdmin.value ? '管理员' : '普通用户'))
const userInitial = computed(() => (displayName.value || 'U').slice(0, 1).toUpperCase())

const loading = ref(false)
const packagesLoading = ref(false)
const permissionsLoading = ref(false)
const installing = ref(false)
const savingPermissions = ref(false)
const busySkillId = ref('')
const errorMessage = ref('')
const notice = ref('')
const packages = ref([])
const selectedFile = ref(null)
const fileInput = ref(null)

const mutableRoles = ['USER', 'SERVICE']
const selectedPermissions = reactive({ USER: [], SERVICE: [] })
const permissionMeta = reactive({ available: [], defaults: {} })

const availablePermissions = computed(() => {
  const merged = new Set([
    ...permissionMeta.available,
    ...selectedPermissions.USER,
    ...selectedPermissions.SERVICE,
  ])
  return Array.from(merged).sort()
})

function isAuthError(error) {
  return error?.status === 401
}

function handleAuthError(error) {
  if (!isAuthError(error)) return false
  logoutUser()
  router.replace({ name: 'login' })
  return true
}

function pickFile(event) {
  selectedFile.value = event.target.files?.[0] || null
}

async function loadPackages() {
  packagesLoading.value = true
  try {
    const data = await skillsApi.packages()
    packages.value = data?.items || []
  } finally {
    packagesLoading.value = false
  }
}

async function loadPermissions() {
  permissionsLoading.value = true
  try {
    const data = await skillsApi.permissions()
    permissionMeta.available = data?.available || []
    permissionMeta.defaults = data?.defaults || {}
    selectedPermissions.USER = [...(data?.roles?.USER || [])]
    selectedPermissions.SERVICE = [...(data?.roles?.SERVICE || [])]
  } finally {
    permissionsLoading.value = false
  }
}

async function loadAll() {
  if (!isAdmin.value) return
  loading.value = true
  errorMessage.value = ''
  try {
    await Promise.all([loadPackages(), loadPermissions()])
  } catch (error) {
    if (handleAuthError(error)) return
    errorMessage.value = error?.message || '加载 Skill 管理数据失败。'
  } finally {
    loading.value = false
  }
}

async function submitInstall() {
  errorMessage.value = ''
  notice.value = ''
  if (!selectedFile.value) {
    errorMessage.value = '请先选择 Skill 压缩包（.zip）。'
    return
  }
  if (!selectedFile.value.name.toLowerCase().endsWith('.zip')) {
    errorMessage.value = '仅支持 .zip 格式的 Skill 包。'
    return
  }
  installing.value = true
  try {
    const data = await skillsApi.install(selectedFile.value)
    notice.value = `安装成功：${data.name || data.skill_id}（${data.current_version || data.version}），已热加载并注册。`
    selectedFile.value = null
    if (fileInput.value) fileInput.value.value = ''
    await loadAll()
  } catch (error) {
    if (handleAuthError(error)) return
    errorMessage.value = error?.message || 'Skill 安装失败，请检查包结构后重试。'
  } finally {
    installing.value = false
  }
}

async function toggleEnabled(item) {
  errorMessage.value = ''
  notice.value = ''
  busySkillId.value = item.skill_id
  try {
    if (item.enabled) await skillsApi.disable(item.skill_id)
    else await skillsApi.enable(item.skill_id)
    notice.value = `已${item.enabled ? '停用' : '启用'} Skill：${item.skill_id}`
    await loadAll()
  } catch (error) {
    if (handleAuthError(error)) return
    errorMessage.value = error?.message || '切换 Skill 状态失败。'
  } finally {
    busySkillId.value = ''
  }
}

async function removePackage(item) {
  if (!window.confirm(`确认卸载 Skill「${item.name || item.skill_id}」？将删除其包目录与注册记录，历史调用审计保留。`)) return
  errorMessage.value = ''
  notice.value = ''
  busySkillId.value = item.skill_id
  try {
    await skillsApi.removePackage(item.skill_id)
    notice.value = `已卸载 Skill：${item.skill_id}`
    await loadAll()
  } catch (error) {
    if (handleAuthError(error)) return
    errorMessage.value = error?.message || '卸载 Skill 失败。'
  } finally {
    busySkillId.value = ''
  }
}

async function savePermissions() {
  errorMessage.value = ''
  notice.value = ''
  savingPermissions.value = true
  try {
    for (const role of mutableRoles) {
      const data = await skillsApi.updateRolePermissions(role, selectedPermissions[role])
      permissionMeta.available = data?.available || permissionMeta.available
      selectedPermissions[role] = [...(data?.roles?.[role] || [])]
    }
    notice.value = '角色权限已保存，下一步调用立即按新权限生效。'
  } catch (error) {
    if (handleAuthError(error)) return
    errorMessage.value = error?.message || '保存角色权限失败。'
  } finally {
    savingPermissions.value = false
  }
}

function handleLogout() {
  logoutUser()
  router.replace({ name: 'login' })
}

onMounted(async () => {
  if (isAdmin.value) await loadAll()
})
</script>

<style scoped>
.skills-shell {
  min-height: 100vh;
  background:
    radial-gradient(1100px 520px at 8% -10%, rgba(47, 91, 234, 0.12), transparent 60%),
    var(--color-bg);
}
.skills-layout {
  display: grid;
  grid-template-columns: 264px minmax(0, 1fr);
  min-height: 100vh;
}
.skills-sidebar {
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
.skills-content {
  width: min(1180px, 100%);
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
.install-form {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
}
.file-picker {
  position: relative;
  display: inline-flex;
  align-items: center;
  min-width: 260px;
  max-width: 100%;
  padding: 10px 14px;
  border: 1px dashed #c8d3f2;
  border-radius: 10px;
  background: #f8faff;
  color: var(--color-text);
  font-size: 13px;
  cursor: pointer;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.file-picker input {
  position: absolute;
  inset: 0;
  opacity: 0;
  cursor: pointer;
}
.primary-button {
  padding: 10px 16px;
  border: 0;
  border-radius: 10px;
  background: linear-gradient(135deg, #3d6df2, #2448cb);
  color: #fff;
  font-size: 13px;
  font-weight: 700;
  cursor: pointer;
}
.primary-button:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}
.hint-line {
  margin: 12px 0 0;
  color: var(--color-muted);
  font-size: 12px;
  line-height: 1.7;
}
code {
  padding: 2px 5px;
  border-radius: 5px;
  background: #f1f4fa;
  color: var(--color-ink);
  font-size: 11px;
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
.sub-line {
  display: block;
  margin-top: 3px;
  color: var(--color-muted);
  font-size: 11px;
}
.source-badge,
.status-badge {
  display: inline-block;
  padding: 3px 8px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 700;
  white-space: nowrap;
}
.source-badge.is-builtin {
  background: #eef1f7;
  color: #56617a;
}
.source-badge.is-uploaded {
  background: #e8f2ff;
  color: #2456c4;
}
.status-badge.is-enabled {
  background: #e9f8ef;
  color: #1a7448;
}
.status-badge.is-disabled {
  background: #fdeeee;
  color: #a13a3a;
}
.perm-chip {
  display: inline-block;
  margin: 0 4px 4px 0;
  padding: 2px 7px;
  border-radius: 6px;
  background: #f1f4fa;
  color: #45506b;
  font-size: 11px;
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
.role-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
}
.role-card {
  padding: 16px;
  border: 1px solid var(--color-border);
  border-radius: 12px;
  background: #fafbff;
}
.role-card-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
  margin-bottom: 10px;
}
.role-card-head h3 {
  margin: 0;
  color: var(--color-ink);
  font-size: 14px;
}
.perm-option {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 7px 8px;
  border-radius: 8px;
  color: var(--color-text);
  font-size: 12px;
  cursor: pointer;
}
.perm-option:hover {
  background: #eef3ff;
}
@media (max-width: 960px) {
  .skills-layout {
    grid-template-columns: 1fr;
  }
  .skills-sidebar {
    border-right: 0;
    border-bottom: 1px solid var(--color-border);
  }
  .role-grid {
    grid-template-columns: 1fr;
  }
}
</style>