<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import CaseDetailCard from './CaseDetailCard.vue'
import {
  caseDraftKey,
  splitAssistantCaseContent,
  type InterfaceCaseDraft,
} from '../utils/parseCaseJson'
import { applyVisibleCaseCount } from '../utils/revealCaseCards'

const props = defineProps<{
  content: string
  savedCaseKeys?: string[]
  /** 正在保存的用例键（method|url|title），仅对应按钮显示 loading */
  savingCaseKey?: string | null
  streaming?: boolean
  enriching?: boolean
  /** 用例生成/探针阶段文案 */
  statusLabel?: string
}>()

const emit = defineEmits<{
  save: [draft: InterfaceCaseDraft]
}>()

const parsed = computed(() => splitAssistantCaseContent(props.content))
const hasCases = computed(() => parsed.value.cases.length > 0)

const visibleCount = ref(0)
watch(
  () => parsed.value.cases.length,
  (n, prev) => {
    applyVisibleCaseCount(visibleCount, n, prev, Boolean(props.streaming || props.enriching))
  },
  { immediate: true },
)

const visibleCases = computed(() => parsed.value.cases.slice(0, visibleCount.value))

const savedSet = computed(() => new Set(props.savedCaseKeys || []))

const isSaved = (c: InterfaceCaseDraft) => savedSet.value.has(caseDraftKey(c))
</script>

<template>
  <div class="assistant-case-content">
    <p v-if="statusLabel && (!hasCases || enriching)" class="assistant-case-content__phase">
      <span class="assistant-case-content__phase-text">{{ statusLabel }}</span>
      <span class="thinking-dots" aria-hidden="true"><span /><span /><span /></span>
    </p>
    <p v-else-if="parsed.intro" class="assistant-case-content__intro">
      {{ parsed.intro }}
    </p>
    <CaseDetailCard
      v-for="(c, i) in visibleCases"
      :key="`${c.method}|${c.url}|${c.title}|${i}`"
      :case-item="c"
      :index="i"
      :total="parsed.cases.length"
      :saved="isSaved(c)"
      :saving="!!savingCaseKey && savingCaseKey === caseDraftKey(c)"
      :draft="streaming || enriching"
      @save="emit('save', c)"
    />
  </div>
</template>

<style scoped>
/* 宽度由用例卡片决定；说明用 width:0 + min-width:100% 跟随卡片宽度换行 */
.assistant-case-content {
  display: inline-flex;
  flex-direction: column;
  align-items: flex-start;
  max-width: 100%;
  min-width: 0;
  box-sizing: border-box;
}
.assistant-case-content__phase {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 0 0 12px;
  font-size: inherit;
  line-height: 1.65;
  color: var(--text-thinking, var(--text-primary));
}
.assistant-case-content__phase-text {
  font-weight: 500;
}
.thinking-dots {
  display: inline-flex;
  gap: 4px;
  align-items: center;
}
.thinking-dots span {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--surface-thinking-dot, currentColor);
  animation: thinking-bounce 1.1s ease-in-out infinite;
}
.thinking-dots span:nth-child(2) {
  animation-delay: 0.15s;
}
.thinking-dots span:nth-child(3) {
  animation-delay: 0.3s;
}
@keyframes thinking-bounce {
  50% {
    opacity: 0.35;
    transform: translateY(2px);
  }
}
.assistant-case-content__intro {
  margin: 0 0 12px;
  box-sizing: border-box;
  font-size: inherit;
  line-height: 1.65;
  color: var(--text-primary);
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  word-break: break-word;
  max-width: 100%;
}
/* 有用例卡片时，说明文字宽度跟随卡片 */
.assistant-case-content:has(.case-detail-card) .assistant-case-content__intro {
  width: 0;
  min-width: 100%;
}
</style>
