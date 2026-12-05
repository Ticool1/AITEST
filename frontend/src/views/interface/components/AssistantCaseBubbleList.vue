<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { InterfaceMessage } from '../types'
import CaseDetailCard from './CaseDetailCard.vue'
import {
  caseDraftKey,
  findCaseRowForDraft,
  isCaseDraftSyncedWithRow,
  splitAssistantCaseContent,
  type InterfaceCaseDraft,
} from '../utils/parseCaseJson'
import type { InterfaceTestCaseRow } from '../types'
import { buildCaseIntroDisplay } from '../utils/caseIntroDisplay'
import { applyVisibleCaseCount } from '../utils/revealCaseCards'

const props = defineProps<{
  message: InterfaceMessage
  savedCaseKeys?: string[]
  savingCaseKey?: string | null
  activeEditCaseId?: number | null
  caseKeyToId?: Record<string, number>
  caseIdToRow?: Record<number, InterfaceTestCaseRow>
  allCasesById?: Record<number, InterfaceTestCaseRow>
  conversationId?: number | null
}>()

const emit = defineEmits<{
  save: [draft: InterfaceCaseDraft]
}>()

const parsed = computed(() => splitAssistantCaseContent(props.message.content))
const hasCases = computed(() => parsed.value.cases.length > 0)
const introText = computed(() =>
  buildCaseIntroDisplay(parsed.value.intro, parsed.value.cases.length),
)

const showPhase = computed(
  () =>
    Boolean(props.message.streamStatusLabel) &&
    (!hasCases.value || props.message.status === 'enriching'),
)

const visibleCount = ref(0)
const animateReveal = computed(
  () => props.message.status === 'streaming' || props.message.status === 'enriching',
)
watch(
  () => parsed.value.cases.length,
  (n, prev) => {
    applyVisibleCaseCount(visibleCount, n, prev, animateReveal.value)
  },
  { immediate: true },
)
watch(animateReveal, (animate) => {
  if (!animate && parsed.value.cases.length > 0) {
    visibleCount.value = parsed.value.cases.length
  }
})

const visibleCases = computed(() => {
  const cases = parsed.value.cases.slice(0, visibleCount.value)
  const editId = props.activeEditCaseId
  if (!editId || !cases.length) return cases
  return cases.map((c, i) => {
    if (i === 0 && !c.caseId) return { ...c, caseId: editId }
    return c
  })
})
const streaming = computed(
  () => props.message.status === 'streaming' || props.message.status === 'enriching',
)
const scopedRows = computed(() => {
  const map = props.caseIdToRow || {}
  return Object.values(map)
})

const findRowOptions = computed(() => ({
  caseKeyToId: props.caseKeyToId,
  activeEditCaseId: props.activeEditCaseId,
  conversationId: props.conversationId ?? null,
  allCasesById: props.allCasesById,
}))

const resolveRow = (c: InterfaceCaseDraft): InterfaceTestCaseRow | undefined =>
  findCaseRowForDraft(c, scopedRows.value, findRowOptions.value)

const resolveCaseId = (c: InterfaceCaseDraft): number | undefined => resolveRow(c)?.id

const isSynced = (c: InterfaceCaseDraft) => {
  const row = resolveRow(c)
  if (row) return isCaseDraftSyncedWithRow(c, row)
  return false
}

const isEditing = (c: InterfaceCaseDraft) => {
  const id = resolveCaseId(c)
  return Boolean(id && props.activeEditCaseId && id === props.activeEditCaseId)
}
</script>

<template>
  <div v-if="showPhase" class="msg assistant">
    <div
      class="bubble bubble--thinking"
      :class="{ 'bubble--enriching': message.status === 'enriching' }"
    >
      <span class="assistant-case-phase__text">{{ message.streamStatusLabel }}</span>
      <span class="thinking-dots" aria-hidden="true"><span /><span /><span /></span>
    </div>
  </div>

  <div v-if="hasCases && introText && !showPhase" class="msg assistant">
    <div
      class="bubble bubble--case-intro"
      :class="{ 'bubble--streaming': message.status === 'streaming' }"
    >
      {{ introText }}
    </div>
  </div>

  <div
    v-for="(c, i) in visibleCases"
    :key="`${message.id}|${c.method}|${c.url}|${c.title}|${i}`"
    class="msg assistant case-msg"
  >
    <div
      class="bubble bubble--case-card"
      :class="{
        'bubble--case-card--saved': isSynced(c),
        'bubble--case-card--editing': isEditing(c),
        'bubble--streaming': streaming,
        'bubble--enriching': message.status === 'enriching',
      }"
    >
      <CaseDetailCard
        :case-item="c"
        :index="i"
        :total="parsed.cases.length"
        :synced="isSynced(c)"
        :case-id="resolveCaseId(c)"
        :saving="!!savingCaseKey && savingCaseKey === caseDraftKey(c)"
        :draft="streaming"
        @save="emit('save', { ...c, caseId: resolveCaseId(c) ?? c.caseId })"
      />
    </div>
  </div>
</template>

<style scoped>
.case-msg {
  width: 100%;
  max-width: min(92%, 960px);
  margin-bottom: 12px;
}
.case-msg:last-child {
  margin-bottom: 4px;
}
.bubble--case-card {
  width: 100%;
  max-width: 100%;
  padding: 0;
  overflow: hidden;
  background: var(--surface-case-detail);
  border: 1px solid var(--border-case-detail);
  border-radius: 16px;
  box-shadow:
    var(--shadow-bubble),
    inset 0 1px 0 color-mix(in srgb, var(--text-accent-strong) 8%, transparent);
}
.bubble--case-card::before {
  content: '';
  display: block;
  height: 3px;
  background: linear-gradient(
    90deg,
    color-mix(in srgb, var(--accent-strong) 88%, transparent),
    color-mix(in srgb, var(--accent-strong) 18%, transparent) 55%,
    transparent
  );
}
.bubble--case-card--saved {
  border-color: var(--border-case-row-saved);
  box-shadow:
    var(--shadow-bubble),
    inset 0 0 0 1px color-mix(in srgb, var(--text-success) 12%, transparent);
}
.bubble--case-card--editing {
  border-color: color-mix(in srgb, var(--accent-strong) 55%, var(--border-case-detail));
  box-shadow:
    var(--shadow-bubble),
    inset 0 0 0 1px color-mix(in srgb, var(--accent-strong) 22%, transparent);
}
.bubble--case-card :deep(.case-detail-card) {
  display: block;
  width: 100%;
  max-width: 100%;
  padding: 14px 16px 16px;
  box-sizing: border-box;
}
.assistant-case-phase__text {
  font-weight: 500;
}
.thinking-dots {
  display: inline-flex;
  gap: 4px;
  align-items: center;
  margin-left: 8px;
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
</style>
