<template>
  <article class="citation-card">
    <div class="citation-head">
      <span class="citation-index">[{{ citation.index ?? '?' }}]</span>
      <h4>{{ citation.title || '未命名资料' }}</h4>
    </div>
    <div v-if="citation.source || citation.publish_time" class="citation-meta">
      <span v-if="citation.source">{{ citation.source }}</span>
      <span v-if="citation.publish_time" :title="citation.publish_time">
        {{ formatDate(citation.publish_time) }}
      </span>
    </div>
    <a
      v-if="safeLink"
      class="citation-link"
      :href="safeLink"
      target="_blank"
      rel="noopener noreferrer"
    >
      查看原文 <span aria-hidden="true">↗</span>
    </a>
    <p v-else class="citation-note">暂无原文链接</p>
  </article>
</template>

<script setup>
import { computed } from 'vue'
import { formatDate } from '../utils/format'

const props = defineProps({
  citation: {
    type: Object,
    required: true,
  },
})

const safeLink = computed(() => {
  const url = props.citation?.source_url
  return typeof url === 'string' && /^https?:\/\//i.test(url) ? url : ''
})
</script>

<style scoped>
.citation-card {
  min-width: 0;
  padding: 11px 12px 12px;
  border: 1px solid #e1e8f6;
  border-radius: 12px;
  background: #f8faff;
  transition:
    border-color 0.2s ease,
    box-shadow 0.2s ease;
}

.citation-card:hover {
  border-color: #bfd0ff;
  box-shadow: 0 4px 14px rgba(47, 91, 234, 0.08);
}

.citation-head {
  display: flex;
  align-items: baseline;
  gap: 7px;
}

.citation-index {
  flex: none;
  color: var(--color-primary);
  font-size: 11px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
}

.citation-head h4 {
  min-width: 0;
  margin: 0;
  color: #2c3f63;
  font-size: 12.5px;
  font-weight: 600;
  line-height: 1.55;
  overflow-wrap: anywhere;
}

.citation-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 9px;
  margin-top: 6px;
  color: var(--color-muted);
  font-size: 11px;
  line-height: 1.5;
}

.citation-meta span:first-child {
  color: #6c7e9e;
}

.citation-link {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  margin-top: 9px;
  color: var(--color-primary);
  font-size: 11.5px;
  font-weight: 600;
  text-decoration: none;
}

.citation-link:hover {
  text-decoration: underline;
  text-underline-offset: 3px;
}

.citation-note {
  margin: 8px 0 0;
  color: #99a5ba;
  font-size: 10.5px;
}
</style>
