<template>
  <article class="message" :class="`message--${displayRole}`">
    <div class="message-avatar" aria-hidden="true">{{ displayRole === 'user' ? '你' : 'AI' }}</div>
    <div class="message-body">
      <header class="message-header">
        <span class="message-author">{{ displayRole === 'user' ? '你' : 'Agent' }}</span>
        <time v-if="message.created_at" class="message-time" :datetime="message.created_at">
          {{ formatDateTime(message.created_at) }}
        </time>
      </header>

      <template v-if="displayRole === 'user'">
        <div class="bubble bubble--user">{{ message.content }}</div>
      </template>

      <div v-else class="bubble bubble--assistant">
        <div v-if="message.content" class="message-text" v-html="renderedContent"></div>
        <div v-else-if="streaming && !message.error" class="message-pending" aria-live="polite">
          <span class="typing-dots" aria-hidden="true"><i></i><i></i><i></i></span>
          正在查阅资料并生成回答…
        </div>

        <div v-if="message.error" class="message-error" role="alert">
          <p>{{ message.error }}</p>
          <p v-if="message.error_code || message.trace_id" class="message-error-meta">
            <span v-if="message.error_code">错误码 {{ message.error_code }}</span>
            <span v-if="message.trace_id">trace {{ message.trace_id }}</span>
          </p>
        </div>

        <div v-if="citations.length" class="citations">
          <p class="citations-title">参考资料</p>
          <div class="citations-grid">
            <CitationCard
              v-for="citation in citations"
              :key="`${citation.index}-${citation.chunk_id ?? citation.document_id ?? 'ref'}`"
              :citation="citation"
            />
          </div>
        </div>

        <footer v-if="hasUsage" class="message-footer">
          <span>用量</span>
          <span v-if="hasPromptTokens">输入 {{ formatTokenCount(message.prompt_tokens) }}</span>
          <span v-if="hasCompletionTokens">输出 {{ formatTokenCount(message.completion_tokens) }}</span>
          <span v-if="finishLabel">{{ finishLabel }}</span>
          <span v-if="message.trace_id" class="trace">trace {{ message.trace_id }}</span>
        </footer>
      </div>
    </div>
  </article>
</template>

<script setup>
import { computed } from 'vue'
import MarkdownIt from 'markdown-it'
import CitationCard from './CitationCard.vue'
import { formatDateTime, formatTokenCount } from '../utils/format'

const markdown = new MarkdownIt({
  html: false,
  linkify: true,
  breaks: true,
})

const defaultLinkOpen =
  markdown.renderer.rules.link_open ||
  ((tokens, idx, options, env, self) => self.renderToken(tokens, idx, options))

markdown.renderer.rules.link_open = (tokens, idx, options, env, self) => {
  const token = tokens[idx]
  const href = token.attrGet('href') || ''
  if (/^https?:\/\//i.test(href)) {
    token.attrSet('target', '_blank')
    token.attrSet('rel', 'noopener noreferrer')
  }
  return defaultLinkOpen(tokens, idx, options, env, self)
}

const props = defineProps({
  message: {
    type: Object,
    required: true,
  },
  streaming: {
    type: Boolean,
    default: false,
  },
})

const displayRole = computed(() => (props.message.role === 'user' ? 'user' : 'assistant'))

const renderedContent = computed(() => markdown.render(props.message.content || ''))

const citations = computed(() =>
  Array.isArray(props.message.citations) ? props.message.citations : [],
)

const hasPromptTokens = computed(
  () => props.message.prompt_tokens !== null && props.message.prompt_tokens !== undefined,
)

const hasCompletionTokens = computed(
  () =>
    props.message.completion_tokens !== null && props.message.completion_tokens !== undefined,
)

const hasUsage = computed(
  () =>
    hasPromptTokens.value ||
    hasCompletionTokens.value ||
    Boolean(props.message.finish_reason) ||
    Boolean(props.message.trace_id),
)

const finishLabel = computed(() => {
  const reason = props.message.finish_reason
  if (reason === 'stop') return '已完成'
  if (reason === 'cancel') return '已停止'
  return reason || ''
})
</script>

<style scoped>
.message {
  display: grid;
  grid-template-columns: 34px minmax(0, 1fr);
  gap: 12px;
  align-items: start;
}

.message--user {
  grid-template-columns: minmax(0, 1fr) 34px;
}

.message--user .message-avatar {
  order: 2;
  border: 1px solid #dfe7f6;
  background: #edf2fc;
  color: #566985;
}

.message--user .message-body {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
}

.message-avatar {
  display: grid;
  place-items: center;
  width: 34px;
  height: 34px;
  border-radius: 12px;
  background: linear-gradient(135deg, #7c9bff, #3e66f2);
  color: #fff;
  font-size: 11.5px;
  font-weight: 700;
  letter-spacing: -0.02em;
  box-shadow: 0 4px 12px rgba(47, 91, 234, 0.2);
}

.message-body {
  min-width: 0;
  width: 100%;
}

.message-header {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 6px;
  color: var(--color-muted);
  font-size: 11.5px;
  line-height: 1.4;
}

.message--user .message-header {
  justify-content: flex-end;
}

.message-author {
  color: #516389;
  font-weight: 600;
}

.message-time {
  font-variant-numeric: tabular-nums;
}

.bubble {
  max-width: 100%;
  font-size: 14px;
  line-height: 1.75;
  overflow-wrap: anywhere;
}

.bubble--user {
  max-width: min(680px, 90%);
  padding: 11px 15px;
  border-radius: 18px 6px 18px 18px;
  background: linear-gradient(135deg, #4569ee, #2f5bea);
  color: #fff;
  white-space: pre-wrap;
  box-shadow: 0 6px 16px rgba(47, 91, 234, 0.17);
}

.bubble--assistant {
  max-width: min(780px, 100%);
  padding: 13px 15px 12px;
  border: 1px solid #e7edfa;
  border-radius: 6px 18px 18px 18px;
  background: #fff;
  box-shadow: 0 3px 12px rgba(20, 33, 61, 0.04);
}

.message-text {
  color: var(--color-text);
  font-size: 14px;
  line-height: 1.75;
  overflow-wrap: anywhere;
}

.message-text :deep(p) {
  margin: 0 0 10px;
}

.message-text :deep(p:last-child) {
  margin-bottom: 0;
}

.message-text :deep(strong) {
  color: #172647;
  font-weight: 700;
}

.message-text :deep(ul),
.message-text :deep(ol) {
  margin: 8px 0 10px;
  padding-left: 1.35em;
}

.message-text :deep(li) {
  margin: 4px 0;
}

.message-text :deep(li > p) {
  margin: 0;
}

.message-text :deep(a) {
  color: #3d63e8;
  text-decoration: underline;
  text-underline-offset: 2px;
}

.message-text :deep(code) {
  padding: 2px 5px;
  border-radius: 5px;
  background: #eef2fa;
  color: #33445f;
  font-family: Consolas, 'Cascadia Mono', monospace;
  font-size: 0.92em;
}

.message-text :deep(pre) {
  margin: 10px 0;
  padding: 12px 14px;
  overflow-x: auto;
  border-radius: 10px;
  background: #0f1c3a;
  color: #e6edff;
}

.message-text :deep(pre code) {
  padding: 0;
  background: transparent;
  color: inherit;
}

.message-text :deep(blockquote) {
  margin: 10px 0;
  padding: 4px 12px;
  border-left: 3px solid #dbe5fb;
  color: #5e6e87;
}

.message-pending {
  display: flex;
  align-items: center;
  gap: 9px;
  padding: 2px 0;
  color: var(--color-muted);
  font-size: 13px;
}

.typing-dots {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  height: 8px;
}

.typing-dots i {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: #93a5cb;
  animation: typing 1.2s infinite ease-in-out;
}

.typing-dots i:nth-child(2) {
  animation-delay: 0.14s;
}

.typing-dots i:nth-child(3) {
  animation-delay: 0.28s;
}

@keyframes typing {
  0%,
  60%,
  100% {
    opacity: 0.42;
    transform: translateY(0);
  }
  30% {
    opacity: 1;
    transform: translateY(-4px);
  }
}

.message-error {
  margin-top: 10px;
  padding: 10px 12px;
  border: 1px solid #ffdada;
  border-radius: 12px;
  background: #fff4f4;
  color: #a53a3a;
  font-size: 12.5px;
  line-height: 1.65;
}

.message-error p {
  margin: 0;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.message-error .message-error-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 3px 10px;
  margin-top: 5px;
  color: #b76767;
  font-size: 10.5px;
}

.citations {
  margin-top: 13px;
  padding-top: 12px;
  border-top: 1px dashed #e1e8f7;
}

.citations-title {
  margin: 0 0 8px;
  color: #8a97b0;
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.06em;
}

.citations-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(215px, 1fr));
  gap: 9px;
}

.message-footer {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 10px;
  margin-top: 12px;
  color: #8d99b1;
  font-size: 10.5px;
  line-height: 1.6;
}

.message-footer > span:first-child {
  color: #6d7d9e;
  font-weight: 600;
}

.message-footer .trace {
  min-width: 0;
  margin-left: auto;
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
  font-size: 10px;
  opacity: 0.8;
  overflow-wrap: anywhere;
}

@media (max-width: 640px) {
  .message {
    grid-template-columns: 28px minmax(0, 1fr);
    gap: 8px;
  }

  .message--user {
    grid-template-columns: minmax(0, 1fr) 28px;
  }

  .message-avatar {
    width: 28px;
    height: 28px;
    border-radius: 10px;
    font-size: 10px;
  }

  .bubble--user {
    max-width: 94%;
  }

  .bubble--assistant {
    padding: 12px 12px 11px;
  }

  .citations-grid {
    grid-template-columns: 1fr;
  }

  .message-footer .trace {
    width: 100%;
    margin-left: 0;
  }
}

@media (prefers-reduced-motion: reduce) {
  .typing-dots i {
    animation: none;
  }
}
</style>
