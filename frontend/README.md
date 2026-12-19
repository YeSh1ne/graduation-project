# 前端（Vue 3 + Vite）

已经实现最小可用的登录/注册、聊天页面和订阅推送管理页：注册、登录、会话列表、新建会话、流式回答、引用卡片、场景选择、停止生成，以及订阅创建/编辑/启停、立即执行、运行/投递记录和失败重投。管理后台、额度/账本、工作流可视化等页面留到后续阶段。

## 启动

先在项目根目录启动后端（默认 `http://127.0.0.1:8000`），再打开一个终端：

```powershell
cd frontend
npm install
npm run dev
```

浏览器打开 `http://127.0.0.1:5173/`。需要 Node.js ≥ 22.12（当前开发环境为 22.18）。

演示账号是 `demo / demo-password`。首次登录时前端会自动调用注册接口，再登录；也可以直接在页面上注册新账号。账号和会话保存在本机 SQLite 开发数据库中。

## 订阅推送页

登录后点击左侧“订阅推送”，或直接访问 `http://127.0.0.1:5173/subscriptions`：

- 订阅卡片展示名称、主题、推送频率、下次运行、飞书目标掩码和上次成功时间；
- “新建订阅”/“编辑”弹窗填写名称、查询词、固定间隔或 Cron、时区、Webhook（及可选签名密钥）和启用开关；
- “立即执行”会真实调用后端并尝试飞书推送，执行前二次确认；只有发现新增内容才生成并发送摘要；
- 右侧“运行记录/投递记录”查看状态、错误、已生成摘要和失败投递；失败可单独重试，不会重新搜索或生成；
- 停用只保留历史并停止后续自动执行，页面不提供删除；
- Webhook 创建后只显示掩码，编辑时留空保持原加密配置；前端不保存明文。

## 开发与构建

```powershell
npm run dev      # 开发服务器，默认 5173
npm run build    # 生成 dist/
npm run preview  # 预览构建结果，默认 4173
```

前端通过 Vite 代理把 `/api` 转发到后端，默认目标为 `http://127.0.0.1:8000`。如需调整，复制 `.env.example` 为 `.env.local` 后设置：

```dotenv
VITE_BACKEND_TARGET=http://127.0.0.1:8000
VITE_API_BASE=/api/v1
```

生产部署时如果前端和后端不同源，需要配置 `VITE_API_BASE`，并在后端 `CORS_ORIGINS` 中放行前端域名。

## 目录说明

```text
frontend/
  src/
    api/
      client.js       REST 请求封装与统一错误
      auth.js         注册/登录/当前用户
      sessions.js     会话与消息接口
      subscriptions.js 订阅、运行与投递接口
      chat.js         SSE 聊天接口
      sse.js          SSE 解析（支持多行 data 与 CRLF）
      storage.js      localStorage 中的 JWT 与用户信息
    components/
      ChatMessage.vue 消息气泡、usage、错误与引用列表
      CitationCard.vue 引用卡片
    router/
      index.js        登录守卫与路由
    stores/
      auth.js         登录态（reactive + localStorage）
    utils/
      format.js       时间、Token、场景格式化
    views/
      LoginView.vue   登录/注册
      ChatView.vue    会话侧栏与流式聊天
      SubscriptionsView.vue 订阅管理与运行/投递记录
  vite.config.js     /api 代理
  .env.example
```

## 接口对接

- 后端接口前缀为 `/api/v1`，登录后由 `Authorization: Bearer <token>` 携带 JWT；
- 登录后 token 保存在 `localStorage`，遇到 401 会清除登录态并回到登录页；
- 对话接口为 `POST /api/v1/chat/stream`，用 `fetch` 读取 SSE，按 `event`（`start`、`citation`、`token`、`usage`、`done`、`error`）更新界面；
- 回答正文使用 `markdown-it` 渲染，关闭原始 HTML（`html: false`），并对外部链接加 `noopener noreferrer`；
- 发送消息期间禁用输入、切换会话和重复提交；停止按钮通过 `AbortController` 中断请求；
- 引用卡片展示序号、标题、来源、发布时间和外链（仅 http/https）。

## 当前边界

- 历史消息一次加载最新 100 条，暂未实现分页按钮；
- 场景只在创建新会话时选择，历史会话后续发送沿用会话的 scene；
- 没有额度显示、管理后台、工作流选择和 MCP 工具调用可视化；
- 订阅页的真实飞书投递、15 秒调度和重启恢复需要后端完成在线验收；本页只提供操作入口和离线/虚拟 Webhook 冒烟验证。
