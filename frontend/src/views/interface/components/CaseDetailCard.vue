<script setup lang="ts">
import { computed } from 'vue'
import {
  formatCaseJsonDisplay,
  formatProbeSummaryForDisplay,
  isEmptyJsonField,
  isProbeFailedSummary,
  shouldShowExtractData,
  shouldShowPreCase,
  shouldShowRequestParams,
  shouldShowResponseAssert,
  shouldShowResponseSummary,
  type InterfaceCaseDraft,
} from '../utils/parseCaseJson'

const props = defineProps<{
  caseItem: InterfaceCaseDraft
  index?: number
  total?: number
  /** 与用例库内容一致（已保存且未改动） */
  synced?: boolean
  /** @deprecated 使用 synced */
  saved?: boolean
  caseId?: number
  saving?: boolean
  /** 生成/探针过程中，摘要区可能仍为空 */
  draft?: boolean
}>()

const emit = defineEmits<{
  save: []
}>()

const methodClass = computed(() => (props.caseItem.method || 'GET').trim().toLowerCase())
const showParams = computed(() => shouldShowRequestParams(props.caseItem))
const showAssert = computed(() => shouldShowResponseAssert(props.caseItem))
const showSummary = computed(() => shouldShowResponseSummary(props.caseItem))
const showPre = computed(() => shouldShowPreCase(props.caseItem))
const showExtract = computed(() => shouldShowExtractData(props.caseItem))
const useSplitLayout = computed(
  () => showSummary.value && (showParams.value || showAssert.value || showPre.value || showExtract.value),
)
const paramsText = computed(() => formatCaseJsonDisplay(props.caseItem.requestParams))
const probeFailed = computed(() => isProbeFailedSummary(props.caseItem.responseSummary, props.caseItem.probeError))
const assertText = computed(() => {
  if (probeFailed.value) return '（试跑未通过，暂无断言）'
  if (isEmptyJsonField(props.caseItem.responseAssert)) {
    return 'HTTP 状态码 = 200'
  }
  return formatCaseJsonDisplay(props.caseItem.responseAssert)
})
const summaryText = computed(() =>
  props.caseItem.responseSummary
    ? formatProbeSummaryForDisplay(props.caseItem.responseSummary)
    : '',
)
const showProbeEmpty = computed(
  () => !props.draft && !showSummary.value && !showPre.value && !showExtract.value,
)
const isGet = computed(() => (props.caseItem.method || '').trim().toUpperCase() === 'GET')
const caseIndexLabel = computed(() => {
  if (!props.total || props.total <= 1) return ''
  return `${(props.index ?? 0) + 1} / ${props.total}`
})

const isSynced = computed(() => props.synced ?? props.saved ?? false)
const saveLabel = computed(() => {
  if (props.saving) return '保存中'
  if (isSynced.value) return '已保存'
  if (props.caseId) return '保存修改'
  return '保存'
})
const saveDisabled = computed(() => isSynced.value || props.saving || props.draft)

const onSaveClick = () => {
  if (saveDisabled.value) return
  emit('save')
}
</script>

<template>
  <article
    class="case-detail-card"
    :class="{
      'case-detail-card--split-layout': useSplitLayout,
      'case-detail-card--draft': draft,
    }"
  >
    <div v-if="useSplitLayout" class="case-detail-card__title-row">
      <p class="case-detail-card__title">
        <span class="case-detail-card__title-label">用例标题：</span>
        <span class="case-detail-card__title-inline">
          <span class="case-detail-card__title-text">{{ caseItem.title }}</span>
          <span v-if="caseIndexLabel" class="case-detail-card__index-inline">{{ caseIndexLabel }}</span>
        </span>
      </p>
      <button
        type="button"
        class="case-save-btn"
        :class="{
          'case-save-btn--saved': isSynced,
          'case-save-btn--loading': saving && !isSynced,
          'case-save-btn--update': !isSynced && caseId,
        }"
        :disabled="saveDisabled"
        :aria-busy="saving && !isSynced"
        :aria-label="saveLabel"
        @click="onSaveClick"
      >
        <svg
          v-if="isSynced"
          class="case-save-btn__icon"
          viewBox="0 0 16 16"
          fill="none"
          stroke="currentColor"
          stroke-width="2"
          aria-hidden="true"
        >
          <path d="M3 8.5 6.5 12 13 4" stroke-linecap="round" stroke-linejoin="round" />
        </svg>
        <span class="case-save-btn__label">{{ saveLabel }}</span>
      </button>
    </div>

    <div v-if="useSplitLayout" class="case-detail-card__field case-detail-card__field--url-row">
      <span class="case-detail-card__label">请求地址</span>
      <div class="case-detail-card__block case-detail-card__block--url">
        <span class="case-detail-card__url-line">
          <code class="case-detail-card__url">{{ caseItem.url }}</code>
          <span class="method-badge" :class="`method-badge--${methodClass}`">{{ caseItem.method }}</span>
        </span>
      </div>
      <span v-if="isGet && caseItem.url.includes('?')" class="case-detail-card__hint">
        GET 查询参数已包含在地址中
      </span>
    </div>

    <div v-if="useSplitLayout" class="case-detail-card__split">
      <div class="case-detail-card__split-left">
        <div v-if="showParams" class="case-detail-card__field case-detail-card__field--in-split">
          <span class="case-detail-card__label">请求参数</span>
          <pre class="case-detail-card__block case-detail-card__value">{{ paramsText }}</pre>
        </div>

        <div v-if="showAssert" class="case-detail-card__field case-detail-card__field--in-split">
          <span class="case-detail-card__label">响应断言</span>
          <pre
            class="case-detail-card__block case-detail-card__value"
            :class="{ 'case-detail-card__value--placeholder': isEmptyJsonField(caseItem.responseAssert) }"
          >{{ assertText }}</pre>
        </div>

        <div v-if="showPre" class="case-detail-card__field case-detail-card__field--inline case-detail-card__field--in-split">
          <span class="case-detail-card__label">前置用例</span>
          <span class="case-detail-card__inline">{{ caseItem.preCase }}</span>
        </div>

        <div
          v-if="showExtract"
          class="case-detail-card__field case-detail-card__field--inline case-detail-card__field--in-split"
        >
          <span class="case-detail-card__label">数据提取</span>
          <span class="case-detail-card__inline">{{ caseItem.extractData }}</span>
        </div>
      </div>

      <aside class="case-detail-card__split-right">
        <div class="case-detail-card__probe-panel">
          <span class="case-detail-card__label">响应体</span>
          <pre
            class="case-detail-card__block case-detail-card__value case-detail-card__probe-body"
            :class="{ 'case-detail-card__probe-body--error': probeFailed }"
          >{{ summaryText }}</pre>
        </div>
      </aside>
    </div>

    <div v-if="!useSplitLayout" class="case-detail-card__title-row">
      <p class="case-detail-card__title">
        <span class="case-detail-card__title-label">用例标题：</span>
        <span class="case-detail-card__title-inline">
          <span class="case-detail-card__title-text">{{ caseItem.title }}</span>
          <span v-if="caseIndexLabel" class="case-detail-card__index-inline">{{ caseIndexLabel }}</span>
        </span>
      </p>
      <button
        type="button"
        class="case-save-btn"
        :class="{
          'case-save-btn--saved': isSynced,
          'case-save-btn--loading': saving && !isSynced,
          'case-save-btn--update': !isSynced && caseId,
        }"
        :disabled="saveDisabled"
        :aria-busy="saving && !isSynced"
        :aria-label="saveLabel"
        @click="onSaveClick"
      >
        <svg
          v-if="isSynced"
          class="case-save-btn__icon"
          viewBox="0 0 16 16"
          fill="none"
          stroke="currentColor"
          stroke-width="2"
          aria-hidden="true"
        >
          <path d="M3 8.5 6.5 12 13 4" stroke-linecap="round" stroke-linejoin="round" />
        </svg>
        <span class="case-save-btn__label">{{ saveLabel }}</span>
      </button>
    </div>

    <template v-if="!useSplitLayout">
      <div class="case-detail-card__field">
        <span class="case-detail-card__label">请求地址</span>
        <div class="case-detail-card__block case-detail-card__block--url">
          <span class="case-detail-card__url-line">
            <code class="case-detail-card__url">{{ caseItem.url }}</code>
            <span class="method-badge" :class="`method-badge--${methodClass}`">{{ caseItem.method }}</span>
          </span>
        </div>
        <span v-if="isGet && caseItem.url.includes('?')" class="case-detail-card__hint">
          GET 查询参数已包含在地址中
        </span>
      </div>

      <div v-if="showParams" class="case-detail-card__field">
        <span class="case-detail-card__label">请求参数</span>
        <pre class="case-detail-card__block case-detail-card__value">{{ paramsText }}</pre>
      </div>

      <div v-if="showAssert" class="case-detail-card__field">
        <span class="case-detail-card__label">响应断言</span>
        <pre
          class="case-detail-card__block case-detail-card__value"
          :class="{ 'case-detail-card__value--placeholder': isEmptyJsonField(caseItem.responseAssert) }"
        >{{ assertText }}</pre>
      </div>

      <div v-if="showPre" class="case-detail-card__field case-detail-card__field--inline">
        <span class="case-detail-card__label">前置用例</span>
        <span class="case-detail-card__inline">{{ caseItem.preCase }}</span>
      </div>

      <div v-if="showExtract" class="case-detail-card__field case-detail-card__field--inline">
        <span class="case-detail-card__label">数据提取</span>
        <span class="case-detail-card__inline">{{ caseItem.extractData }}</span>
      </div>

      <div v-if="showProbeEmpty" class="case-detail-card__field">
        <span class="case-detail-card__label">响应体</span>
        <pre class="case-detail-card__block case-detail-card__value case-detail-card__value--placeholder">（本条未试跑，重新生成用例后可查看探针响应体）</pre>
      </div>

      <div v-if="showSummary" class="case-detail-card__field">
        <span class="case-detail-card__label">响应体</span>
        <pre
          class="case-detail-card__block case-detail-card__value case-detail-card__probe-body"
          :class="{ 'case-detail-card__probe-body--error': probeFailed }"
        >{{ summaryText }}</pre>
      </div>
    </template>
  </article>
</template>

<style scoped>
.case-detail-card {
  padding: 0;
  display: block;
  width: 100%;
  max-width: 100%;
  box-sizing: border-box;
}
.case-detail-card--draft {
  opacity: 0.92;
}
.case-detail-card--split-layout {
  display: flex;
  flex-direction: column;
}
.case-detail-card__title-inline {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  max-width: 100%;
  vertical-align: top;
}
.case-detail-card__title-text {
  min-width: 0;
  word-break: break-word;
}
.case-detail-card__index-inline {
  display: inline-flex;
  align-items: center;
  flex-shrink: 0;
  height: 1.35em;
  padding: 0 0.55em;
  border-radius: 999px;
  font-size: 0.786em;
  font-weight: 600;
  line-height: 1;
  letter-spacing: 0.02em;
  color: var(--text-accent-strong);
  background: color-mix(in srgb, var(--accent-strong) 14%, var(--surface-hover));
  border: 1px solid color-mix(in srgb, var(--accent-strong) 28%, var(--border-default));
  white-space: nowrap;
}
.case-detail-card__title-row {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 10px;
  width: 100%;
  max-width: 100%;
  box-sizing: border-box;
}
.case-detail-card__field--url-row {
  width: 100%;
  max-width: 100%;
  box-sizing: border-box;
}
.case-detail-card__title {
  margin: 0;
  flex: 1;
  min-width: 0;
  font-size: 14px;
  font-weight: 600;
  color: var(--text-primary);
  line-height: 1.5;
  word-break: break-word;
}
.case-detail-card__title-label {
  font-weight: 600;
  color: var(--text-muted);
}
.case-save-btn {
  flex-shrink: 0;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  box-sizing: border-box;
  min-width: 80px;
  height: 28px;
  padding: 0 12px;
  font-size: 12px;
  font-weight: 600;
  border-radius: 8px;
  border: 1px solid var(--border-save-tool);
  background: var(--btn-save-gradient);
  color: var(--btn-save-fg);
  cursor: pointer;
  line-height: 1;
}
.case-save-btn:disabled {
  cursor: default;
}
.case-save-btn--saved {
  background: var(--surface-saved-badge);
  border-color: var(--border-saved-badge);
  color: var(--text-success);
}
.case-save-btn--loading {
  opacity: 0.72;
  cursor: wait;
}
.case-save-btn--update {
  border-color: color-mix(in srgb, var(--accent-strong) 45%, var(--border-save-tool));
}
.case-save-btn__icon {
  width: 14px;
  height: 14px;
  flex-shrink: 0;
}
.case-save-btn__label {
  flex-shrink: 0;
  white-space: nowrap;
}
.case-detail-card__field {
  margin-top: 10px;
}
.case-detail-card__field--in-split {
  margin-top: 0;
}
.case-detail-card__field--in-split + .case-detail-card__field--in-split {
  margin-top: 10px;
}
.case-detail-card__split {
  display: flex;
  flex-direction: row;
  align-items: stretch;
  gap: 12px;
  margin-top: 12px;
  width: 100%;
  max-width: 100%;
  box-sizing: border-box;
}
.case-detail-card__split-left {
  flex: 1 1 0;
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-width: 0;
}
.case-detail-card__split-left .case-detail-card__value {
  width: 100%;
  max-width: 100%;
  max-height: 300px;
  overflow-y: auto;
  box-sizing: border-box;
}
.case-detail-card__split-right {
  flex: 0 0 min(420px, 42%);
  width: min(420px, 42%);
  max-width: min(420px, 42%);
  min-width: 0;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  box-sizing: border-box;
}
.case-detail-card__probe-panel {
  flex: 1 1 0;
  min-height: 0;
  width: 100%;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  box-sizing: border-box;
}
.case-detail-card__probe-panel > .case-detail-card__label {
  flex-shrink: 0;
}
.case-detail-card__probe-body {
  flex: 1 1 0;
  min-height: 0;
  width: 100%;
  max-width: 100%;
  margin-top: 4px;
  overflow-y: auto;
  overflow-x: hidden;
  white-space: pre-wrap;
  word-break: break-word;
  overflow-wrap: anywhere;
  box-sizing: border-box;
}
@media (min-width: 901px) {
  .case-detail-card__split-right {
    position: relative;
    align-self: stretch;
    display: block;
  }
  .case-detail-card__probe-panel {
    position: absolute;
    inset: 0;
    flex: none;
  }
}
/* 可滚动但不显示滚动条（请求参数 / 响应断言 / 探针响应体） */
.case-detail-card__split-left .case-detail-card__value,
.case-detail-card__probe-body {
  scrollbar-width: none;
  -ms-overflow-style: none;
}
.case-detail-card__split-left .case-detail-card__value::-webkit-scrollbar,
.case-detail-card__probe-body::-webkit-scrollbar {
  display: none;
  width: 0;
  height: 0;
}
.case-detail-card__probe-body--error {
  color: var(--text-danger, #f87171);
  border-color: color-mix(in srgb, var(--text-danger, #f87171) 35%, var(--border-case-json));
}
.case-detail-card__field--inline {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 8px;
  align-items: baseline;
}
.case-detail-card__label {
  display: block;
  font-size: 12px;
  font-weight: 600;
  color: var(--text-muted);
  margin-bottom: 4px;
  line-height: 1.4;
}
.case-detail-card__field--inline .case-detail-card__label {
  display: inline;
  margin-bottom: 0;
}
.case-detail-card__block {
  margin: 0;
  padding: 10px 12px;
  border-radius: 8px;
  border: 1px solid var(--border-case-json);
  background: var(--surface-case-json);
  box-sizing: border-box;
}
.case-detail-card__block--url {
  border-color: var(--border-case-url);
  background: var(--surface-case-url);
  width: 100%;
  box-sizing: border-box;
}
.case-detail-card__url-line {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 8px;
}
.case-detail-card__url {
  font-size: 13px;
  line-height: 1.5;
  color: var(--text-accent-strong);
  font-family: ui-monospace, Menlo, Consolas, monospace;
  word-break: break-all;
  white-space: pre-wrap;
}
.method-badge {
  flex-shrink: 0;
  font-size: 11px;
  font-weight: 700;
  padding: 2px 7px;
  border-radius: 6px;
  text-transform: uppercase;
}
.method-badge--get {
  color: var(--badge-get-fg);
  background: var(--badge-get-bg);
}
.method-badge--post {
  color: var(--badge-post-fg);
  background: var(--badge-post-bg);
}
.method-badge--put,
.method-badge--patch {
  color: var(--badge-mutate-fg);
  background: var(--badge-mutate-bg);
}
.method-badge--delete {
  color: var(--text-danger);
  background: var(--badge-delete-bg);
}
.case-detail-card__hint {
  display: block;
  margin-top: 4px;
  font-size: 11px;
  color: var(--text-hint-tip);
  line-height: 1.4;
}
.case-detail-card__value {
  font-size: 12px;
  line-height: 1.55;
  font-family: ui-monospace, Menlo, Consolas, monospace;
  color: var(--text-case-json);
  white-space: pre-wrap;
  word-break: break-word;
  overflow-wrap: anywhere;
  width: 100%;
  max-width: 100%;
  box-sizing: border-box;
}
.case-detail-card__inline {
  font-size: 12px;
  color: var(--text-secondary);
  word-break: break-word;
}
.case-detail-card__value--placeholder {
  color: var(--text-muted);
  font-style: italic;
}
.case-detail-card__field:not(.case-detail-card__field--in-split) .case-detail-card__probe-body {
  max-height: min(360px, 50vh);
  overflow-y: auto;
}
@media (max-width: 900px) {
  .case-detail-card__split {
    display: flex;
    flex-direction: column;
    width: 100%;
  }
  .case-detail-card__split-left {
    width: 100%;
  }
  .case-detail-card__split-right {
    width: 100%;
    max-width: 100%;
    flex: none;
    min-height: 120px;
    max-height: min(360px, 50vh);
  }
  .case-detail-card__probe-panel,
  .case-detail-card__probe-body {
    width: 100%;
    max-width: 100%;
  }
}
</style>
