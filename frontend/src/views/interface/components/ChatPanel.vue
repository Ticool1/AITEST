<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import http from '../../../api/http'
import type {
  InterfaceConversation,
  InterfaceMessage,
  InterfaceMode,
  InterfaceTestCaseRow,
} from '../types'
import { caseDraftKey, parseCaseJsonFromContent } from '../utils/parseCaseJson'
import AssistantCaseBubbleList from './AssistantCaseBubbleList.vue'
import { shouldRenderCaseCards } from '../utils/streamCaseDisplay'
import InlinePicker from './InlinePicker.vue'
import UserMessageBubble from './UserMessageBubble.vue'
import {
  IMPORT_KIND_SHORT,
  parseUserMessageDisplay,
  type ImportFilePayload,
} from '../utils/buildImportFileMessage'

const props = defineProps<{
  mode: InterfaceMode
  sending: boolean
  savingCaseKey?: string | null
  conversationLoading?: boolean
  conversationProjectName?: string
  conversationSystemName?: string
  conversationCaseModuleName?: string
  interfaceCases?: InterfaceTestCaseRow[]
  /** 服务端过滤后的总条数（用例管理） */
  interfaceCasesTotal?: number
  /** 当前项目+系统下的模块名 facets（不受分页影响） */
  manageModuleFacets?: string[]
  interfaceCasesLoading?: boolean
  messages: InterfaceMessage[]
  activeConversationId: number | null
  conversations: InterfaceConversation[]
  error: string
  interfaceProjectsForCreate?: { name: string; system_name: string }[]
  pendingImport?: ImportFilePayload | null
  hasMoreMessages?: boolean
  messagesOlderLoading?: boolean
  chatAutoScroll?: boolean
  /** 本会话内刚保存成功的草稿键，用于对话页「已保存」态（不依赖用例管理列表刷新） */
  chatSavedCaseKeys?: string[]
  /** 草稿键 → 用例库 ID */
  chatSavedCaseKeyToId?: Record<string, number>
  /** 本轮 AI 识别到的编辑目标用例 ID */
  activeEditCaseId?: number | null
}>()

const draft = defineModel<string>('draft', { default: '' })
const createProjectName = defineModel<string>('createProjectName', { default: '' })
const createModuleName = defineModel<string>('createModuleName', { default: '' })
const createCaseModuleName = defineModel<string>('createCaseModuleName', { default: '' })
const caseListScope = defineModel<'mine' | 'all'>('caseListScope', { default: 'mine' })

const emit = defineEmits<{
  submitCreate: []
  send: []
  importFile: [payload: { kind: 'swagger' | 'apifox' | 'postman'; file: File }]
  editCase: [conversationId: number]
  removeCase: [conversationId: number]
  saveCases: [payload: import('../utils/parseCaseJson').InterfaceCaseDraft[]]
  upsertCase: [payload: Record<string, unknown>, id?: number]
  deleteInterfaceCase: [casePk: number]
  deleteInterfaceCases: [casePks: number[]]
  updateDebugStatuses: [items: { id: number; debugStatus: 'passed' | 'failed' }[]]
  clearPendingImport: []
  loadOlderMessages: []
  /** 用例管理：按筛选条件与分页向服务端重新拉取 */
  reloadCases: [query: Record<string, string | number>]
}>()

const userMessageDisplay = (m: InterfaceMessage) =>
  m.userDisplay ?? (m.role === 'user' ? parseUserMessageDisplay(m.content) : null)

const showStructuredUserMessage = (m: InterfaceMessage) => {
  const d = userMessageDisplay(m)
  if (!d) return false
  if (d.attachment) return true
  const note = (d.note || '').trim()
  if (!note) return false
  // 导入类消息解析失败时仍含文档正文，改走普通气泡并在 parse 层修复
  if (/文档内容[：:]/.test(note) || note.includes('```')) return false
  return true
}

const hasActiveConversation = computed(() => !!props.activeConversationId)

const conversationModuleDisplay = computed(() => {
  const raw = (props.conversationCaseModuleName ?? '').trim()
  return raw || '未定义'
})

const showConversationScopeBar = computed(
  () =>
    hasActiveConversation.value &&
    Boolean((props.conversationProjectName || '').trim() || (props.conversationSystemName || '').trim()),
)

/** 已进入对话页：顶部常驻操作指引（发消息后仍保留） */
const showConversationHint = computed(
  () => hasActiveConversation.value && !props.conversationLoading,
)

/** 当前对话归属范围内，已入库用例的匹配键（method|url|title，用于保存条「已保存」态） */
const savedCaseKeySet = computed(() => {
  const pn = (props.conversationProjectName || '').trim()
  const sn = (props.conversationSystemName || '').trim()
  if (!pn || !sn) return new Set<string>()
  const set = new Set<string>()
  for (const row of props.interfaceCases || []) {
    if (row.project === pn && row.module === sn) {
      set.add(
        caseDraftKey({
          method: row.method,
          url: row.url,
          title: row.title,
          caseRequestHeaders: row.caseRequestHeaders,
          requestParams: row.requestParams,
          bodyType: row.bodyType,
        }),
      )
    }
  }
  for (const key of props.chatSavedCaseKeys || []) {
    set.add(key)
  }
  return set
})

const caseKeyToId = computed(() => {
  const map: Record<string, number> = { ...(props.chatSavedCaseKeyToId || {}) }
  const pn = (props.conversationProjectName || '').trim()
  const sn = (props.conversationSystemName || '').trim()
  if (!pn || !sn) return map
  const convId = props.activeConversationId
  const rowsById = new Map((props.interfaceCases || []).map((row) => [row.id, row]))
  for (const row of props.interfaceCases || []) {
    if (row.project !== pn || row.module !== sn) continue
    const key = caseDraftKey({
      method: row.method,
      url: row.url,
      title: row.title,
      caseRequestHeaders: row.caseRequestHeaders,
      requestParams: row.requestParams,
      bodyType: row.bodyType,
    })
    const existingId = map[key]
    if (!existingId) {
      map[key] = row.id
      continue
    }
    if (!convId || row.conversationId !== convId) continue
    const existingRow = rowsById.get(existingId)
    if (!existingRow || existingRow.conversationId !== convId) {
      map[key] = row.id
    }
  }
  return map
})

const caseIdToRow = computed(() => {
  const pn = (props.conversationProjectName || '').trim()
  const sn = (props.conversationSystemName || '').trim()
  const map: Record<number, InterfaceTestCaseRow> = {}
  if (!pn || !sn) return map
  for (const row of props.interfaceCases || []) {
    if (row.project === pn && row.module === sn) {
      map[row.id] = row
    }
  }
  return map
})

const allCasesById = computed(() => {
  const map: Record<number, InterfaceTestCaseRow> = {}
  for (const row of props.interfaceCases || []) {
    map[row.id] = row
  }
  return map
})

const chatListRef = ref<HTMLElement | null>(null)
const chatEndAnchorRef = ref<HTMLElement | null>(null)

const scrollChatToBottom = () => {
  const run = () => {
    const scroller = chatListRef.value
    if (!scroller) return
    const anchor = chatEndAnchorRef.value
    if (anchor) {
      anchor.scrollIntoView({ block: 'end', inline: 'nearest' })
    }
    const maxTop = Math.max(0, scroller.scrollHeight - scroller.clientHeight)
    scroller.scrollTop = maxTop
  }
  void nextTick(() => {
    run()
    requestAnimationFrame(() => {
      run()
      requestAnimationFrame(run)
    })
  })
}

watch(
  () =>
    props.messages
      .map((m) => `${m.id}:${m.status || ''}:${m.content.length}`)
      .join('|'),
  () => {
    if (props.chatAutoScroll !== false) scrollChatToBottom()
  },
)

const CHAT_LOAD_OLDER_THRESHOLD_PX = 72

const onChatScroll = () => {
  const el = chatListRef.value
  if (!el || !props.hasMoreMessages || props.messagesOlderLoading) return
  if (el.scrollTop > CHAT_LOAD_OLDER_THRESHOLD_PX) return
  emit('loadOlderMessages')
}

const createProjectRows = computed(() => props.interfaceProjectsForCreate || [])

const uniqueProjectNames = computed(() => {
  const names = new Set<string>()
  for (const p of createProjectRows.value) {
    const n = (p.name || '').trim()
    if (n) names.add(n)
  }
  return [...names].sort((a, b) => a.localeCompare(b, 'zh-CN'))
})

const systemNamesForProject = computed(() => {
  const pn = createProjectName.value.trim()
  if (!pn) return []
  const names = new Set<string>()
  for (const p of createProjectRows.value) {
    if ((p.name || '').trim() !== pn) continue
    const s = (p.system_name || '').trim()
    if (s) names.add(s)
  }
  return [...names].sort((a, b) => a.localeCompare(b, 'zh-CN'))
})

watch(createProjectName, () => {
  const allowed = new Set(systemNamesForProject.value)
  const cur = createModuleName.value.trim()
  if (cur && !allowed.has(cur)) createModuleName.value = ''
})

const projectPickerOpen = ref(false)
const modulePickerOpen = ref(false)

const createProjectPickerDisabled = computed(() => props.sending || !uniqueProjectNames.value.length)
const createModulePickerDisabled = computed(
  () =>
    props.sending ||
    !createProjectName.value.trim() ||
    !systemNamesForProject.value.length,
)

watch(
  () => props.mode,
  () => {
    projectPickerOpen.value = false
    modulePickerOpen.value = false
  },
)



const composerTextareaRef = ref<HTMLTextAreaElement | null>(null)
/** 与 .composer-textarea 的 min-height 一致，作为初始高度 */
const COMPOSER_MIN_HEIGHT_PX = 88
const COMPOSER_MAX_HEIGHT_PX = Math.round(COMPOSER_MIN_HEIGHT_PX * 1.5)

const syncComposerHeight = () => {
  const el = composerTextareaRef.value
  if (!el) return
  el.style.height = 'auto'
  const next = Math.min(COMPOSER_MAX_HEIGHT_PX, Math.max(COMPOSER_MIN_HEIGHT_PX, el.scrollHeight))
  el.style.height = `${next}px`
  el.style.overflowY = el.scrollHeight > COMPOSER_MAX_HEIGHT_PX ? 'auto' : 'hidden'
}

type CapabilityItem = {
  id: string
  kind: string
  kindLabel: string
  name: string
  summary: string
}

const capabilities = ref<CapabilityItem[]>([])
const mentionOpen = ref(false)
const mentionQuery = ref('')
const mentionStart = ref(0)
const mentionIndex = ref(0)

const filteredCapabilities = computed(() => {
  const query = mentionQuery.value.trim().toLowerCase()
  if (!query) return capabilities.value
  return capabilities.value.filter((item) =>
    `${item.name} ${item.kindLabel} ${item.summary}`.toLowerCase().includes(query),
  )
})

const loadCapabilities = async () => {
  if (!localStorage.getItem('token')) return
  try {
    const { data } = await http.get('/api/v1/interface-auto/capabilities')
    capabilities.value = data.items || []
  } catch {
    capabilities.value = []
  }
}

const syncMention = () => {
  const el = composerTextareaRef.value
  if (!el) return
  const value = el.value
  const caret = el.selectionStart ?? value.length
  const before = value.slice(0, caret)
  const match = before.match(/(^|[\s\n])@([^\s@]*)$/)
  if (!match || !capabilities.value.length) {
    mentionOpen.value = false
    return
  }
  mentionQuery.value = match[2]
  mentionStart.value = caret - match[2].length - 1
  mentionOpen.value = filteredCapabilities.value.length > 0
  if (mentionIndex.value >= filteredCapabilities.value.length) mentionIndex.value = 0
}

const applyMention = (item: CapabilityItem) => {
  const el = composerTextareaRef.value
  const value = el?.value ?? draft.value
  const caret = el?.selectionStart ?? value.length
  const insert = `@${item.name} `
  draft.value = `${value.slice(0, mentionStart.value)}${insert}${value.slice(caret)}`
  mentionOpen.value = false
  void nextTick(() => {
    const pos = mentionStart.value + insert.length
    el?.focus()
    el?.setSelectionRange(pos, pos)
    syncComposerHeight()
  })
}

const onComposerInput = () => {
  syncComposerHeight()
  syncMention()
}

onMounted(() => {
  void loadCapabilities()
  nextTick(() => {
    syncComposerHeight()
  })
})

watch(capabilities, () => {
  syncMention()
})

watch(
  () => props.mode,
  (m) => {
    if (m !== 'manage' && m !== 'project' && m !== 'params' && m !== 'create') {
      void nextTick(syncComposerHeight)
    }
  },
)

watch(
  () => props.conversationLoading,
  () => {
    void nextTick(syncComposerHeight)
  },
)

const toastText = ref('')
let toastTimer: ReturnType<typeof setTimeout> | null = null
const showToast = (text: string) => {
  toastText.value = text
  if (toastTimer) clearTimeout(toastTimer)
  toastTimer = setTimeout(() => {
    toastText.value = ''
  }, 1800)
}


const onSaveChatCases = (drafts: import('../utils/parseCaseJson').InterfaceCaseDraft[]) => {
  emit('saveCases', drafts)
}


const swaggerInput = ref<HTMLInputElement | null>(null)
const apifoxInput = ref<HTMLInputElement | null>(null)
const postmanInput = ref<HTMLInputElement | null>(null)

const onCreateEnter = () => emit('submitCreate')

const focusComposer = () => {
  void nextTick(() => {
    const el = composerTextareaRef.value
    if (!el || el.disabled) return
    el.focus()
  })
}

const appendDraft = (block: string) => {
  const cur = draft.value
  const join = cur.trim() ? `${cur.trimEnd()}\n\n` : ''
  draft.value = `${join}${block}`
  focusComposer()
}

const onComposerKeydown = (e: KeyboardEvent) => {
  if (mentionOpen.value && filteredCapabilities.value.length) {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault()
      const count = filteredCapabilities.value.length
      const step = e.key === 'ArrowDown' ? 1 : -1
      mentionIndex.value = (mentionIndex.value + step + count) % count
      return
    }
    if (e.key === 'Escape') {
      e.preventDefault()
      mentionOpen.value = false
      return
    }
    if ((e.key === 'Enter' && !e.shiftKey) || e.key === 'Tab') {
      e.preventDefault()
      const item = filteredCapabilities.value[mentionIndex.value]
      if (item) applyMention(item)
      return
    }
  }
  if (e.key !== 'Enter' || e.shiftKey) return
  e.preventDefault()
  if (!props.sending && draft.value.trim()) emit('send')
}

watch(
  () => draft.value,
  () => {
    void nextTick(syncComposerHeight)
  },
)

watch(
  () => props.sending,
  (sending, wasSending) => {
    if (wasSending && !sending) focusComposer()
  },
)

watch(
  () => props.conversationLoading,
  (loading, wasLoading) => {
    if (wasLoading && !loading && props.mode === 'conversation') focusComposer()
  },
)

const triggerFile = (kind: 'swagger' | 'apifox' | 'postman') => {
  if (kind === 'swagger') swaggerInput.value?.click()
  else if (kind === 'apifox') apifoxInput.value?.click()
  else postmanInput.value?.click()
}

const onFileChosen = (kind: 'swagger' | 'apifox' | 'postman', e: Event) => {
  const input = e.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (file) emit('importFile', { kind, file })
}

defineExpose({
  scrollToBottom: scrollChatToBottom,
  showToast,
  focusComposer,
  getChatScrollEl: () => chatListRef.value,
})

const shortcuts = [
  { id: 'swagger' as const, label: '导入 Swagger', action: () => triggerFile('swagger') },
  { id: 'docUrl' as const, label: '解析文档链接', action: () => appendDraft('请根据以下文档链接解析接口并生成测试用例：\n文档地址：') },
  { id: 'apifox' as const, label: '导入 Apifox', action: () => triggerFile('apifox') },
  { id: 'curl' as const, label: '粘贴 cURL', action: () => appendDraft('请将以下 cURL 生成测试用例：\n\n') },
  { id: 'postman' as const, label: '导入 Postman', action: () => triggerFile('postman') },
  { id: 'assert' as const, label: '断言要点', action: () => appendDraft('请根据上文接口，补充响应校验要点（状态码、关键字段、异常场景）：\n') },
]
</script>

<template>
  <main
    class="content"
    :class="{ 'content--create': mode === 'create', 'content--chat': mode !== 'create' && mode !== 'manage' && mode !== 'project' && mode !== 'params' }"
  >
    <template v-if="mode === 'create'">
      <section class="create-hero" aria-labelledby="create-title">
        <p v-if="error" class="err-inline" role="alert">{{ error }}</p>
        <h2 id="create-title" class="create-title">开启一条新的对话</h2>
        <div class="create-fields">
          <div class="field-block">
            <span id="create-project-label" class="field-label">项目名称</span>
            <InlinePicker
              v-model="createProjectName"
              v-model:open="projectPickerOpen"
              variant="hero"
              :options="uniqueProjectNames"
              :disabled="createProjectPickerDisabled"
              placeholder="请选择项目名称"
              empty-hint="暂无项目，请先在项目管理中创建"
              aria-label="项目名称"
              @open="modulePickerOpen = false"
            />
          </div>
          <div class="field-block">
            <span id="create-system-label" class="field-label">系统名称</span>
            <InlinePicker
              v-model="createModuleName"
              v-model:open="modulePickerOpen"
              variant="hero"
              :options="systemNamesForProject"
              :disabled="createModulePickerDisabled"
              placeholder="请选择系统名称"
              empty-hint="请先选择项目名称"
              aria-label="系统名称"
              @open="projectPickerOpen = false"
            />
          </div>
          <div class="field-block">
            <label id="create-case-module-label" class="field-label" for="create-case-module-input">模块名称</label>
            <input
              id="create-case-module-input"
              v-model="createCaseModuleName"
              class="field-input field-input--hero"
              type="text"
              maxlength="128"
              placeholder="请输入模块名称"
              autocomplete="off"
            />
          </div>
        </div>
        <button
          class="create-submit"
          type="button"
          :disabled="sending"
          @click="emit('submitCreate')"
        >
          {{ sending ? '创建中…' : '创建' }}
        </button>
      </section>
    </template>
    <template v-else>
      <div class="conversation-pane">
        <div class="conversation-body">
        <div v-if="conversationLoading" class="conversation-loading" role="status" aria-live="polite">
          <span class="conversation-loading-ring" aria-hidden="true" />
          <span class="conversation-loading-text">LOADING</span>
        </div>
        <template v-else>
      <div v-if="!hasActiveConversation && !messages.length" class="welcome inner-card">
        <h1>有什么我能帮你的吗？</h1>
        <p>可以直接提问。输入 @ 引用技能、插件或 Agent，例如 @功能用例、@接口用例、@性能方案、@飞书。</p>
      </div>
      <template v-else>
        <div ref="chatListRef" class="chat-scroll app-scrollbar" @scroll="onChatScroll">
        <div class="chat-scroll-stack">
        <div class="chat-scroll-under">
        <section v-if="showConversationHint" class="conversation-hint inner-card" aria-label="对话操作指引">
          <h2 class="conversation-hint__title">开始这条对话</h2>
          <p class="conversation-hint__lead">可以直接提问，也可以输入 @ 引用技能、插件或 Agent。生成接口用例时，提供以下任一类信息：</p>
          <ul class="conversation-hint__list">
            <li><strong>cURL</strong> 或完整 HTTP 请求（路径、方法、Body，推荐）</li>
            <li><strong>Swagger / OpenAPI / Apifox / Postman</strong> 文件或文档链接</li>
            <li>接口文字说明：参数、响应示例、断言与边界场景</li>
          </ul>
          <p class="conversation-hint__tip">
            可用下方快捷按钮插入模板；<kbd>Enter</kbd> 发送，<kbd>Shift</kbd>+<kbd>Enter</kbd> 换行。生成用例后保存；修改时可直接说用例标题、用例 ID，或「把刚才那条标题改成…」，系统会自动识别并更新原用例。
          </p>
        </section>
        <div class="chat-list">
        <div v-if="messagesOlderLoading" class="chat-older-loading" role="status">
          <span class="chat-older-loading__ring" aria-hidden="true" />
          <span>加载更早消息…</span>
        </div>
        <template v-for="m in messages" :key="m.id">
        <AssistantCaseBubbleList
          v-if="m.role === 'assistant' && shouldRenderCaseCards(m)"
          :message="m"
          :saved-case-keys="[...savedCaseKeySet]"
          :saving-case-key="savingCaseKey"
          :active-edit-case-id="activeEditCaseId"
          :case-key-to-id="caseKeyToId"
          :case-id-to-row="caseIdToRow"
          :all-cases-by-id="allCasesById"
          :conversation-id="activeConversationId"
          @save="(c) => onSaveChatCases([c])"
        />
        <div
          v-else
          class="msg"
          :class="m.role"
        >
          <div
            class="bubble"
            :class="{
              'bubble--thinking': m.role === 'assistant' && m.status === 'thinking',
              'bubble--enriching': m.role === 'assistant' && m.status === 'enriching',
              'bubble--streaming': m.role === 'assistant' && m.status === 'streaming',
            }"
          >
            <template v-if="m.role === 'assistant' && m.status === 'thinking'">
              <span class="thinking-text">思考中</span>
              <span class="thinking-dots" aria-hidden="true">
                <span /><span /><span />
              </span>
            </template>
            <template v-else-if="m.role === 'user' && showStructuredUserMessage(m)">
              <UserMessageBubble :display="userMessageDisplay(m)!" />
            </template>
            <template v-else>
              {{ m.content }}<span v-if="m.status === 'streaming'" class="stream-caret" aria-hidden="true" />
            </template>
          </div>
        </div>
        </template>
        <div ref="chatEndAnchorRef" class="chat-end-anchor" aria-hidden="true" />
        </div>
        </div>
        <div
          v-if="showConversationScopeBar"
          class="conversation-scope-notch"
          aria-label="当前对话归属"
        >
          <div class="conversation-scope-notch__pill">
            <div class="conversation-scope-notch__inner">
              <span class="conversation-scope-notch__item">
                <span class="conversation-scope-notch__label">当前项目</span>
                <span class="conversation-scope-notch__value" :title="conversationProjectName || '—'">
                  {{ conversationProjectName || '—' }}
                </span>
              </span>
              <span class="conversation-scope-notch__divider" aria-hidden="true" />
              <span class="conversation-scope-notch__item">
                <span class="conversation-scope-notch__label">当前系统</span>
                <span class="conversation-scope-notch__value" :title="conversationSystemName || '—'">
                  {{ conversationSystemName || '—' }}
                </span>
              </span>
              <span class="conversation-scope-notch__divider" aria-hidden="true" />
              <span class="conversation-scope-notch__item">
                <span class="conversation-scope-notch__label">当前模块</span>
                <span
                  class="conversation-scope-notch__value"
                  :class="{ 'conversation-scope-notch__value--placeholder': !conversationCaseModuleName?.trim() }"
                  :title="conversationModuleDisplay"
                >
                  {{ conversationModuleDisplay }}
                </span>
              </span>
            </div>
          </div>
        </div>
        </div>
        </div>
      </template>
        </template>

        <footer class="conversation-footer">
      <div class="composer-dock">
        <div v-if="pendingImport" class="composer-attach">
          <span class="composer-attach__icon" aria-hidden="true">
            <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.75">
              <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" stroke-linejoin="round" />
              <path d="M14 2v6h6" stroke-linecap="round" />
            </svg>
          </span>
          <span class="composer-attach__kind">{{ IMPORT_KIND_SHORT[pendingImport.kind] }}</span>
          <span class="composer-attach__name" :title="pendingImport.fileName">{{ pendingImport.fileName }}</span>
          <span v-if="pendingImport.endpointCount > 0" class="composer-attach__meta">
            {{ pendingImport.endpointCount }} 个接口
          </span>
          <button
            type="button"
            class="composer-attach__remove"
            title="移除附件"
            aria-label="移除导入文件"
            :disabled="sending || conversationLoading"
            @click="emit('clearPendingImport')"
          >
            ×
          </button>
        </div>
        <div v-if="mentionOpen" class="mention-menu" role="listbox" aria-label="引用能力">
          <button
            v-for="(item, index) in filteredCapabilities"
            :key="item.id"
            type="button"
            class="mention-item"
            role="option"
            :class="{ active: index === mentionIndex }"
            :aria-selected="index === mentionIndex"
            @mousedown.prevent="applyMention(item)"
            @mouseenter="mentionIndex = index"
          >
            <span class="mention-item__kind">{{ item.kindLabel }}</span>
            <span class="mention-item__name">@{{ item.name }}</span>
            <span class="mention-item__summary">{{ item.summary }}</span>
          </button>
        </div>
        <textarea
          ref="composerTextareaRef"
          v-model="draft"
          class="composer-textarea"
          :disabled="conversationLoading"
          :aria-busy="sending"
          rows="1"
          placeholder="直接提问，或输入 @ 引用技能、插件、Agent · Enter 发送"
          autocomplete="off"
          @input="onComposerInput"
          @click="syncMention"
          @keyup="syncMention"
          @keydown="onComposerKeydown"
        />
        <div class="composer-toolbar" role="toolbar" aria-label="快捷输入">
          <button
            v-for="s in shortcuts"
            :key="s.id"
            type="button"
            class="quick-chip"
            :disabled="sending || conversationLoading"
            @click="s.action()"
          >
            {{ s.label }}
          </button>
        </div>
        <input
          ref="swaggerInput"
          type="file"
          class="visually-hidden"
          accept=".json,.yaml,.yml,application/json,text/yaml"
          tabindex="-1"
          aria-hidden="true"
          @change="onFileChosen('swagger', $event)"
        />
        <input
          ref="apifoxInput"
          type="file"
          class="visually-hidden"
          accept=".json,.yaml,.yml,application/json,text/yaml"
          tabindex="-1"
          aria-hidden="true"
          @change="onFileChosen('apifox', $event)"
        />
        <input
          ref="postmanInput"
          type="file"
          class="visually-hidden"
          accept=".json,application/json"
          tabindex="-1"
          aria-hidden="true"
          @change="onFileChosen('postman', $event)"
        />
      </div>
          <p v-if="error" class="err-footer">{{ error }}</p>
        </footer>
        </div>
      </div>
    </template>
    <div v-if="toastText" class="mini-toast" role="status" aria-live="polite">{{ toastText }}</div>
  </main>
</template>

<style scoped>
.content {
  flex: 1;
  display: flex;
  flex-direction: column;
  padding: 20px 28px 28px;
  min-width: 0;
  min-height: 0;
  overflow: hidden;
  background: var(--surface-chat);
}
.content.content--create {
  padding: 24px 20px 32px;
  background: transparent;
  justify-content: center;
  align-items: center;
  min-height: 0;
}
.content.content--chat {
  min-height: 0;
  overflow: hidden;
  /* 顶栏由 conversation-scope-bar 自身 padding 控制，避免与 content 上内边距叠加 */
  padding: 0 0 16px 28px;
}
.content.content--chat .conversation-footer {
  padding-right: 28px;
  box-sizing: border-box;
}
.inner-card {
  background: var(--surface-composer);
  border: 1px solid var(--border-strong);
  border-radius: 16px;
  box-shadow: var(--shadow-composer);
  padding: 22px 24px;
}
.intro {
  margin: 0;
  color: var(--text-secondary);
  line-height: 1.65;
  font-size: 16px;
}
.manage-pane {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-height: 0;
  gap: 12px;
}
.manage-search {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  min-width: 0;
  flex-wrap: nowrap;
}
.manage-search--batch .manage-search__filters {
  flex-shrink: 1;
  min-width: 0;
}
.manage-search__filters {
  display: flex;
  align-items: center;
  gap: 10px;
  flex: 1;
  min-width: 0;
  overflow: visible;
  min-height: 34px;
}
.manage-search__inline-actions {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  flex-shrink: 0;
}
/* 筛选项与「重置/查询」按钮同高 34px */
.manage-search__filters .manage-input,
.manage-search__filters .manage-filter-picker .inline-picker {
  height: 34px;
  min-height: 34px;
  max-height: 34px;
  box-sizing: border-box;
}
.manage-search__filters .manage-input {
  padding: 0 12px;
  line-height: 32px;
  font-size: 14px;
}
.manage-search__filters .manage-filter-picker .inline-picker-value.is-placeholder {
  color: var(--text-placeholder);
  font-weight: 400;
}
.manage-search__filters .manage-filter-picker .inline-picker-value:not(.is-placeholder) {
  color: var(--text-primary);
  font-weight: 400;
}
.manage-search__filters .manage-filter-picker .inline-picker-caret {
  color: var(--text-label);
}
.manage-search__filters .manage-filter-picker .inline-picker.is-disabled {
  opacity: 1;
}
.manage-search__filters .manage-filter-picker .inline-picker.is-disabled .inline-picker-trigger {
  cursor: not-allowed;
}
.manage-search__aside {
  display: flex;
  align-items: center;
  gap: 10px;
  flex: 0 0 auto;
  flex-shrink: 0;
  min-width: 0;
}
.manage-search__batch-slot {
  flex: 0 0 0;
  width: 0;
  min-width: 0;
  min-height: 34px;
  overflow: hidden;
  display: flex;
  align-items: center;
  justify-content: flex-end;
  transition: width 0.15s ease, flex-basis 0.15s ease, opacity 0.15s ease;
  opacity: 0;
  pointer-events: none;
}
.manage-search__batch-slot--active {
  flex: 0 0 auto;
  width: max-content;
  min-width: max-content;
  overflow: visible;
  opacity: 1;
  pointer-events: auto;
}
.manage-search__batch-slot .batch-actions {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  flex-wrap: nowrap;
  white-space: nowrap;
}
.manage-search__tool-btn {
  flex: 0 0 auto;
}
.manage-search__more {
  position: relative;
  flex-shrink: 0;
}
.manage-search__more-trigger--open {
  border-color: var(--border-accent);
  background: var(--surface-hover-strong);
}
.manage-search__more-panel {
  position: absolute;
  top: calc(100% + 8px);
  left: 0;
  z-index: 30;
  min-width: 280px;
  padding: 12px;
  border-radius: 12px;
  border: 1px solid var(--border-default);
  background: var(--surface-dropdown);
  box-shadow: var(--shadow-dropdown);
}
.manage-search__more-field {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-bottom: 10px;
}
.manage-search__more-field:last-child {
  margin-bottom: 0;
}
.manage-search__more-label {
  font-size: 12px;
  font-weight: 600;
  color: var(--text-table-head);
}
.manage-search__more-field .manage-input {
  width: 100%;
}
.manage-input {
  min-width: 0;
  box-sizing: border-box;
  margin: 0;
  padding: 10px 12px;
  border-radius: 10px;
  border: 1px solid var(--border-default);
  background: var(--surface-input);
  color: var(--text-primary);
  font-size: 14px;
}
.manage-filter-input {
  flex-shrink: 0;
}
.manage-scope-toggle {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  height: 34px;
  padding: 0 12px 0 10px;
  border-radius: 10px;
  border: 1px solid var(--border-default);
  background: var(--surface-ghost);
  color: var(--text-accent);
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  white-space: nowrap;
  transition:
    border-color 0.15s ease,
    background 0.15s ease;
}
.manage-scope-toggle:hover {
  background: var(--surface-hover-strong);
  border-color: var(--border-accent);
}
.manage-scope-toggle__track {
  position: relative;
  width: 36px;
  height: 20px;
  flex-shrink: 0;
  border-radius: 999px;
  background: var(--border-default);
  transition: background 0.2s ease;
}
.manage-scope-toggle__thumb {
  position: absolute;
  top: 2px;
  left: 2px;
  width: 16px;
  height: 16px;
  border-radius: 50%;
  background: var(--text-on-accent, #fff);
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.25);
  transition: transform 0.2s ease;
}
.manage-scope-toggle--all .manage-scope-toggle__track {
  background: var(--accent-btn, var(--accent-strong));
}
.manage-scope-toggle--all .manage-scope-toggle__thumb {
  transform: translateX(16px);
}
.manage-scope-toggle__text {
  min-width: 3em;
  text-align: left;
}
.manage-filter-input--project,
.manage-filter-picker.manage-filter-input--project,
.manage-filter-input--system,
.manage-filter-picker.manage-filter-input--system,
.manage-filter-input--module-name,
.manage-filter-picker.manage-filter-input--module-name {
  width: 168px;
  flex: 0 0 168px;
}
.manage-filter-picker {
  flex-shrink: 0;
  position: relative;
  z-index: 2;
}
.manage-filter-picker:has(.is-open) {
  z-index: 100;
}
.manage-filter-input--title {
  width: 200px;
  flex: 0 0 200px;
}
.manage-filter-input--url {
  width: 168px;
  flex: 0 0 168px;
}
.manage-filter-input--case-id {
  width: 120px;
  flex: 0 0 120px;
}
.manage-filter-picker.manage-filter-input--debug-status {
  width: 148px;
  flex: 0 0 148px;
}
.manage-filter-input--updated-by {
  width: 140px;
  flex: 0 0 140px;
}
.manage-input::placeholder {
  color: var(--text-placeholder);
}
.ghost-btn {
  border-radius: 10px;
  border: 1px solid var(--border-default);
  background: var(--surface-ghost);
  color: var(--text-accent);
  font-weight: 600;
  height: 34px;
  padding: 0 14px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  line-height: 1;
  white-space: nowrap;
  cursor: pointer;
}
.ghost-btn:hover {
  background: var(--surface-hover-strong);
  border-color: var(--border-accent);
}
.query-btn {
  border-radius: 10px;
  border: 1px solid var(--border-strong);
  background: var(--accent-btn);
  color: var(--text-on-accent);
  font-weight: 700;
  height: 34px;
  padding: 0 14px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  line-height: 1;
  white-space: nowrap;
  cursor: pointer;
}
.query-btn:hover {
  filter: brightness(1.06);
}
.batch-btn {
  min-width: 0;
  width: fit-content;
}
.batch-btn--danger {
  border-color: var(--border-danger);
  color: var(--text-danger-soft);
}
.batch-btn--danger:hover {
  background: var(--danger-hover-bg);
  border-color: var(--danger-hover-border);
}
.batch-delete-modal {
  width: min(520px, 100%);
}
.batch-delete-modal__warn {
  margin: 0 0 12px;
  font-size: 14px;
  line-height: 1.55;
  color: var(--text-chat);
}
.batch-delete-modal__warn strong {
  color: var(--text-danger);
}
.batch-delete-modal__list {
  margin: 0 0 14px;
  padding: 8px 10px;
  max-height: 200px;
  overflow-y: auto;
  list-style: none;
  border-radius: 10px;
  border: 1px solid var(--border-danger-soft);
  background: var(--surface-danger-subtle);
}
.batch-delete-modal__list li {
  display: flex;
  align-items: baseline;
  gap: 10px;
  padding: 6px 4px;
  font-size: 13px;
  color: var(--text-chat);
  border-bottom: 1px solid var(--border-ghost);
}
.batch-delete-modal__list li:last-child {
  border-bottom: none;
}
.batch-delete-modal__list code {
  flex-shrink: 0;
  font-size: 12px;
  color: var(--text-accent-strong);
}
.batch-delete-modal__list span {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.delete-confirm-check {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 0 0 14px;
  font-size: 14px;
  color: var(--text-chat);
  cursor: pointer;
  user-select: none;
}
.delete-confirm-check .app-checkbox {
  flex-shrink: 0;
}
.batch-actions {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}
.danger-btn {
  border-radius: 10px;
  border: 1px solid var(--border-danger);
  background: var(--surface-danger-btn);
  color: var(--text-danger-soft);
  font-weight: 700;
  height: 34px;
  padding: 0 14px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  line-height: 1;
  white-space: nowrap;
  cursor: pointer;
}
.danger-btn:hover {
  background: var(--danger-solid-hover);
  border-color: var(--danger-hover-border);
}
.add-btn {
  border-radius: 10px;
  border: 1px solid var(--border-strong);
  background: var(--surface-ghost);
  color: var(--text-accent);
  font-weight: 700;
  height: 34px;
  padding: 0 14px;
  cursor: pointer;
}
.add-btn:hover {
  background: var(--surface-hover-strong);
  border-color: var(--border-accent-hover);
}
.manage-table-wrap {
  position: relative;
  flex: 1;
  min-height: 0;
  overflow: hidden;
  display: flex;
  flex-direction: column;
  border-radius: 12px;
  border: 1px solid var(--border-default);
  background: var(--surface-table-wrap);
  --manage-table-cell-bg: #0a2236;
  --manage-table-cell-hover-bg: #0f3048;
  --manage-table-head-bg: #0c2a42;
  /* 操作列：复制 + 编辑 + 删除，固定宽度不随表格拉伸 */
  --manage-op-col-width: 168px;
  /* 除标题、Url 外各列像素宽之和（含操作列） */
  --manage-fixed-cols-width: 1658px;
}
.manage-table-scroll {
  flex: 1;
  min-height: 0;
  overflow: auto;
  overscroll-behavior-y: contain;
  background: var(--manage-table-cell-bg);
  scrollbar-gutter: auto;
}
.manage-table-scroll.app-scrollbar {
  scrollbar-gutter: auto;
}
.manage-table-head-track {
  flex-shrink: 0;
  overflow: hidden;
  background-color: var(--manage-table-head-bg);
  padding-right: var(--scrollbar-size);
  box-sizing: border-box;
  box-shadow: inset 0 -1px 0 var(--border-faint);
}
.manage-table--head th {
  position: static;
  box-shadow: none;
}
.manage-table--head th.check-col {
  position: sticky;
  left: 0;
  z-index: 6;
  background-color: var(--manage-table-head-bg);
  box-shadow:
    inset 0 -1px 0 var(--border-faint),
    6px 0 10px -6px color-mix(in srgb, var(--border-strong) 55%, transparent);
}
/* 操作列表头吸右 + 向右延伸盖住滚动条占位 */
.manage-table--head th.op-col {
  position: sticky;
  right: 0;
  z-index: 5;
  overflow: visible;
  background-color: var(--manage-table-head-bg);
  box-shadow:
    inset 0 -1px 0 var(--border-faint),
    -6px 0 10px -6px color-mix(in srgb, var(--border-strong) 55%, transparent);
}
.manage-table--head th.op-col::after {
  content: '';
  position: absolute;
  top: 0;
  bottom: 0;
  right: calc(-1 * var(--scrollbar-size));
  width: var(--scrollbar-size);
  background-color: var(--manage-table-head-bg);
  box-shadow: inset 0 -1px 0 var(--border-faint);
}
.manage-table-empty-overlay {
  position: absolute;
  inset: 0;
  z-index: 4;
  display: flex;
  align-items: center;
  justify-content: center;
  pointer-events: none;
}
.manage-table-empty-overlay .case-empty-state {
  pointer-events: auto;
  min-height: 0;
  padding: 32px 28px;
}
.manage-table-scroll.is-empty,
.manage-table-wrap--empty .manage-table-scroll.is-empty {
  min-height: min(520px, calc(100vh - 240px));
}
.manage-table-loading-overlay {
  position: absolute;
  inset: 0;
  z-index: 6;
  display: flex;
  align-items: center;
  justify-content: center;
  background: color-mix(in srgb, var(--surface-table-wrap) 88%, transparent);
  pointer-events: none;
}
.manage-table-loading-overlay .case-loading {
  min-height: 0;
  padding: 24px 20px;
}
.manage-table {
  width: 100%;
  /* 固定列 + 标题/Url 最小宽度；标题与 Url 平分剩余空间，操作列不参与伸缩 */
  min-width: 1402px;
  border-collapse: separate;
  border-spacing: 0;
  table-layout: fixed;
}
.manage-table col.w-op {
  width: var(--manage-op-col-width) !important;
}
.manage-table th,
.manage-table td {
  padding: 10px 12px;
  border-bottom: 1px solid var(--border-faint);
  color: var(--text-chat);
  font-size: 13px;
  line-height: 1.45;
  white-space: nowrap;
  text-align: center;
  vertical-align: middle;
}
.manage-table th:not(.check-col):not(.op-col),
.manage-table td:not(.check-col):not(.op-col) {
  overflow: hidden;
  text-overflow: ellipsis;
}
.row-check {
  width: 15px;
  height: 15px;
}
.manage-table th {
  z-index: 3;
  background-color: var(--manage-table-head-bg);
  color: var(--text-table-head);
  font-weight: 700;
  box-shadow: inset 0 -1px 0 var(--border-faint);
}
[data-theme='light'] .manage-table-wrap {
  background: var(--surface-table-wrap);
  border-color: var(--border-default);
  --manage-table-cell-bg: var(--surface-table-wrap);
  --manage-table-cell-hover-bg: var(--surface-table-row-hover);
  --manage-table-head-bg: var(--surface-table-head);
}
.manage-table tbody td {
  background: var(--manage-table-cell-bg);
}
.manage-table tbody tr:not(.case-empty-row):hover td {
  background: var(--manage-table-cell-hover-bg);
}
.manage-table--body td.check-col {
  position: sticky;
  left: 0;
  z-index: 5;
  background: var(--manage-table-cell-bg);
  box-shadow: 6px 0 10px -6px color-mix(in srgb, var(--border-strong) 55%, transparent);
}
.manage-table th.check-col {
  z-index: 6;
  background-color: var(--manage-table-head-bg);
  box-shadow:
    inset 0 -1px 0 var(--border-faint),
    6px 0 10px -6px color-mix(in srgb, var(--border-strong) 55%, transparent);
}
.manage-table tbody tr:not(.case-empty-row):hover .check-col {
  background: var(--manage-table-cell-hover-bg);
}
.manage-table--body td.op-col {
  position: sticky;
  right: 0;
  z-index: 4;
  background: var(--manage-table-cell-bg);
  text-align: center;
  width: var(--manage-op-col-width) !important;
  min-width: var(--manage-op-col-width) !important;
  max-width: var(--manage-op-col-width) !important;
  padding: 10px 6px;
  overflow: hidden;
  box-shadow: -6px 0 10px -6px color-mix(in srgb, var(--border-strong) 55%, transparent);
}
.op-col-actions {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  flex-wrap: nowrap;
}
.op-col-actions .table-action {
  margin-left: 0;
  flex: 0 0 auto;
  padding: 4px 8px;
  white-space: nowrap;
}
.manage-table th.op-col {
  z-index: 5;
  background-color: var(--manage-table-head-bg);
  box-shadow:
    inset 0 -1px 0 var(--border-faint),
    -6px 0 10px -6px color-mix(in srgb, var(--border-strong) 55%, transparent);
}
.manage-table tbody tr:not(.case-empty-row):hover .op-col {
  background: var(--manage-table-cell-hover-bg);
}
.case-loading {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 14px;
  color: var(--text-secondary);
  font-size: 14px;
}
.case-loading-ring {
  width: 36px;
  height: 36px;
  border-radius: 50%;
  border: 2px solid var(--border-spinner);
  border-top-color: var(--accent-strong);
  animation: case-loading-spin 0.85s linear infinite;
}
.case-loading-text {
  letter-spacing: 0.02em;
}
@keyframes case-loading-spin {
  to {
    transform: rotate(360deg);
  }
}
.case-empty-state {
  position: relative;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  text-align: center;
  max-width: 460px;
  margin: 0 auto;
  box-sizing: border-box;
}
.case-empty-state::before {
  content: '';
  position: absolute;
  left: 50%;
  top: 38%;
  width: 240px;
  height: 240px;
  transform: translate(-50%, -50%);
  border-radius: 50%;
  background: var(--overlay-glow-cyan);
  pointer-events: none;
  animation: case-empty-glow 3.2s ease-in-out infinite;
}
@keyframes case-empty-glow {
  0%,
  100% {
    opacity: 0.5;
    transform: translate(-50%, -50%) scale(1);
  }
  50% {
    opacity: 1;
    transform: translate(-50%, -50%) scale(1.08);
  }
}
.case-empty-icon-wrap {
  position: relative;
  z-index: 1;
  width: 80px;
  height: 80px;
  display: flex;
  align-items: center;
  justify-content: center;
  margin-bottom: 20px;
  border-radius: 20px;
  background: var(--surface-panel);
  border: 1px solid var(--border-default);
  box-shadow: var(--shadow-thumb);
}
.case-empty-icon {
  width: 44px;
  height: 44px;
  color: var(--text-table-head);
  filter: drop-shadow(0 0 12px var(--accent-glow));
}
[data-theme='light'] .case-empty-icon {
  filter: none;
}
.case-empty-title {
  position: relative;
  z-index: 1;
  margin: 0 0 12px;
  font-size: 20px;
  font-weight: 800;
  color: var(--text-heading);
  letter-spacing: 0.05em;
}
.case-empty-desc {
  position: relative;
  z-index: 1;
  margin: 0 0 24px;
  font-size: 14px;
  line-height: 1.75;
  color: var(--text-hint-tip);
  max-width: 400px;
}
.case-empty-strong {
  color: var(--text-accent-strong);
  font-weight: 700;
}
.case-empty-cta {
  position: relative;
  z-index: 1;
  min-width: 168px;
  height: 38px;
}
.table-action {
  border: 1px solid var(--border-default);
  background: var(--surface-ghost);
  color: var(--text-cyan-soft);
  border-radius: 8px;
  padding: 4px 10px;
  font-size: 12px;
  cursor: pointer;
  margin-left: 8px;
}
.table-action:first-child {
  margin-left: 0;
}
/* 勾选：固定窄列 */
.w-check {
  width: 42px;
  min-width: 42px;
  max-width: 42px;
}
/* 用例 ID：固定宽度，容纳 5 位数字（如 99999） */
.w-caseid {
  width: 72px;
  min-width: 72px;
  max-width: 72px;
}
/* 项目名称 / 系统名称 / 模块名称 / 调试状态：同宽固定列 */
.w-project,
.w-system,
.w-module-name,
.w-debug-status {
  width: 108px;
  min-width: 108px;
  max-width: 108px;
}
/* 用例标题 / URL：平分剩余空间 */
.w-title,
.w-url {
  width: calc((100% - var(--manage-fixed-cols-width)) / 2);
  min-width: 0;
}
.w-title {
  min-width: 300px;
}
.w-url {
  min-width: 250px;
}
/* 请求方法：枚举值，固定宽度即可（最长常见为 DELETE / OPTIONS） */
.w-method {
  width: 84px;
  min-width: 84px;
  max-width: 84px;
}
/* 请求参数 / 断言：单元格仅「查看」，列宽需容纳四字表头 */
.w-params,
.w-assert,
.w-extract {
  width: 104px;
  min-width: 104px;
  max-width: 104px;
}
.w-pre-case {
  width: 120px;
  min-width: 120px;
  max-width: 120px;
}
.w-skipped {
  width: 96px;
  min-width: 96px;
  max-width: 96px;
}
.w-wait {
  width: 80px;
  min-width: 80px;
  max-width: 80px;
}
.debug-status {
  display: inline-block;
  font-size: 12px;
  font-weight: 600;
  white-space: nowrap;
}
.debug-status--pending {
  color: var(--text-muted);
}
.debug-status--passed {
  color: var(--text-success, #3dd68c);
}
.debug-status--failed {
  color: var(--text-danger);
}
.w-updater {
  width: 96px;
  min-width: 96px;
  max-width: 96px;
}
.w-updated-at {
  width: 156px;
  min-width: 156px;
  max-width: 156px;
}
.json-field-col {
  text-align: center;
  white-space: normal !important;
  line-height: 1.45;
}
.field-editor-modal {
  width: min(720px, 100%);
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
.field-editor-textarea {
  width: 100%;
  box-sizing: border-box;
  min-height: 280px;
  max-height: min(56vh, 520px);
  resize: none;
  font-family: ui-monospace, Menlo, Monaco, Consolas, monospace;
  font-size: 13px;
  line-height: 1.5;
  white-space: pre-wrap;
  word-break: break-word;
  overflow-wrap: anywhere;
  overflow-x: hidden;
  overflow-y: auto;
  -webkit-overflow-scrolling: touch;
}
.field-editor-textarea:focus,
.field-editor-textarea:focus-visible {
  outline: none;
  box-shadow: none;
  border-color: var(--border-default);
}
.field-editor-error {
  margin: 8px 0 0;
  color: var(--text-danger);
  font-size: 12px;
}
.field-editor-actions {
  justify-content: flex-end;
}
.w-op {
  width: var(--manage-op-col-width) !important;
  min-width: var(--manage-op-col-width) !important;
  max-width: var(--manage-op-col-width) !important;
}
.table-action:hover {
  border-color: var(--border-accent);
  background: var(--surface-hover-strong);
}
.table-action--danger {
  color: var(--text-danger);
  border-color: var(--border-danger-soft);
}
.table-action--danger:hover {
  color: var(--text-danger-soft);
  background: var(--danger-hover-bg);
  border-color: var(--danger-hover-border);
}
.manage-pagination {
  display: flex;
  align-items: baseline;
  justify-content: flex-end;
  gap: 8px;
  padding: 2px 4px;
  color: var(--text-secondary);
  font-size: 13px;
  line-height: 1.45;
  flex-shrink: 0;
}
.manage-page-size-group {
  display: inline-flex;
  align-items: baseline;
  gap: 4px;
  line-height: 1.45;
  color: inherit;
}
.manage-page-size-group :deep(.inline-picker--inline) {
  font-size: inherit;
  line-height: inherit;
  color: inherit;
}
.case-modal-mask {
  position: fixed;
  inset: 0;
  /* 须高于 MainLayout .shell-sidebar(50)，否则左侧导航会挡住调试结果 */
  z-index: 200;
  background: var(--surface-modal-mask);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 20px;
}
.case-modal-mask--debug {
  padding: 16px;
  align-items: center;
  justify-content: center;
}
.case-modal {
  width: min(760px, 100%);
  max-height: min(86vh, 920px);
  overflow: auto;
  border-radius: 14px;
  border: 1px solid var(--border-strong);
  background: linear-gradient(180deg, var(--surface-table-head) 0%, var(--surface-sticky-footer) 100%);
  box-shadow: var(--shadow-modal);
  padding: 16px;
}
.case-modal-title {
  color: var(--text-heading);
  font-size: 18px;
  font-weight: 700;
}
.case-modal-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 12px;
}
.case-modal-close {
  width: 28px;
  height: 28px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border-radius: 8px;
  border: 1px solid var(--border-default);
  background: var(--surface-ghost);
  color: var(--text-accent);
  font-size: 20px;
  line-height: 0;
  padding: 0;
  cursor: pointer;
}
.case-modal-close:hover {
  background: var(--surface-hover-strong);
  border-color: var(--border-accent-hover);
}
.case-form-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 10px 12px;
}
.modal-label {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.modal-label span {
  color: var(--text-secondary);
  font-size: 12px;
}
.case-req {
  color: var(--text-danger);
  font-weight: 800;
  text-decoration: none;
  cursor: help;
}
.modal-label__head {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}
.modal-label__format-btn {
  margin: 0;
  padding: 0 7px;
  height: auto;
  line-height: 1.4;
  font-size: 12px;
  font-weight: inherit;
  font-family: inherit;
  letter-spacing: inherit;
  border: 1px solid var(--border-default);
  border-radius: 4px;
  background: transparent;
  color: var(--text-secondary);
  cursor: pointer;
  white-space: nowrap;
  transition:
    border-color 0.15s ease,
    color 0.15s ease,
    background 0.15s ease;
}
.modal-label__format-btn:hover {
  border-color: var(--border-accent);
  color: var(--text-accent);
  background: var(--surface-hover);
}
.code-area-wrap {
  position: relative;
  width: 100%;
}
.code-area-wrap--grow {
  flex: 1;
  display: flex;
  flex-direction: column;
  min-height: 0;
}
.code-area-format-btn {
  position: absolute;
  top: 8px;
  right: 8px;
  z-index: 2;
  margin: 0;
  padding: 2px 8px;
  line-height: 1.4;
  font-size: 12px;
  font-weight: 500;
  font-family: inherit;
  border: 1px solid var(--border-default);
  border-radius: 4px;
  background: color-mix(in srgb, var(--manage-table-cell-bg, #0a2236) 88%, transparent);
  color: var(--text-secondary);
  cursor: pointer;
  white-space: nowrap;
  backdrop-filter: blur(4px);
  transition:
    border-color 0.15s ease,
    color 0.15s ease,
    background 0.15s ease;
}
[data-theme='light'] .code-area-format-btn {
  background: color-mix(in srgb, var(--surface-card) 92%, transparent);
}
.code-area-format-btn:hover {
  border-color: var(--border-accent);
  color: var(--text-accent);
  background: var(--surface-hover);
}
.modal-code-area--float-btn {
  padding-top: 34px;
}
.modal-label--full {
  grid-column: 1 / -1;
}
.modal-input {
  width: 100%;
  box-sizing: border-box;
  margin: 0;
  padding: 9px 11px;
  border-radius: 10px;
  border: 1px solid var(--border-default);
  background: var(--surface-input-deep);
  color: var(--text-primary);
  font-size: 13px;
}
.modal-textarea {
  resize: vertical;
  min-height: 62px;
}
.case-modal-actions {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  margin-top: 14px;
}
.case-modal--form {
  width: min(1040px, calc(100vw - 48px));
  max-height: min(92vh, 980px);
  display: flex;
  flex-direction: column;
  overflow: hidden;
  padding: 0;
  --case-control-h: 36px;
}
.case-modal--form .modal-label :deep(.inline-picker) {
  height: var(--case-control-h);
}
.case-modal--form .modal-label :deep(.inline-picker-trigger) {
  height: 100%;
  min-height: 0;
  box-sizing: border-box;
}
.case-modal--form .modal-input:not(.modal-code-area) {
  height: var(--case-control-h);
  padding: 0 12px;
  font-size: 14px;
  line-height: 1.25;
}
.case-modal-actions .ghost-btn,
.case-modal-actions .query-btn {
  box-sizing: border-box;
  height: var(--case-control-h, 36px);
  min-width: 72px;
  padding: 0 16px;
  font-size: 14px;
}
.case-modal--form .case-modal-header {
  flex-shrink: 0;
  margin-bottom: 0;
  padding: 16px 20px 12px;
  border-bottom: 1px solid var(--border-faint);
}
.case-modal__body {
  flex: 1;
  min-height: 0;
  overflow-x: hidden;
  overflow-y: auto;
  padding: 14px 20px 8px;
  -webkit-overflow-scrolling: touch;
}
.case-modal-actions--sticky {
  flex-shrink: 0;
  margin-top: 0;
  padding: 12px 20px 16px;
  border-top: 1px solid var(--border-faint);
  background: var(--surface-sticky-footer);
}
.case-form-section + .case-form-section {
  margin-top: 16px;
}
.case-form-section__title {
  margin: 0 0 12px;
  font-size: 13px;
  font-weight: 700;
  letter-spacing: 0.04em;
  color: var(--text-table-head);
}
.case-form-section__stack {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.case-form-section__grid {
  display: grid;
  gap: 12px 14px;
}
.case-form-section__grid--quad,
.case-form-section__grid--pair {
  grid-template-columns: repeat(2, minmax(0, 1fr));
}
.case-form-section__grid--meta {
  grid-template-columns: repeat(3, minmax(0, 1fr));
}
.case-form-section__grid--meta--single {
  grid-template-columns: minmax(0, 1fr);
  max-width: 240px;
}
.case-form-section__grid--meta--quad {
  grid-template-columns: repeat(2, minmax(0, 1fr));
  margin-top: 12px;
}
.case-form-subfield {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.case-form-subfield__label {
  font-size: 13px;
  font-weight: 600;
  color: var(--text-chat);
}
.case-form-subfield__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.case-form-body--nested {
  margin-top: 4px;
}
.case-form-hint--nested {
  margin-top: 4px;
}
.case-form-method {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}
.case-form-method__label {
  font-size: 13px;
  font-weight: 600;
  color: var(--text-chat);
  white-space: nowrap;
}
.case-form-method__picker {
  width: auto;
  min-width: 92px;
  border-radius: 999px;
}
.case-form-method__picker :deep(.inline-picker-trigger) {
  padding: 6px 12px;
  font-size: 12px;
  line-height: 1.2;
}
.case-form-method__picker :deep(.inline-picker-caret) {
  font-size: 10px;
}
.body-type-tabs {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.body-type-tab {
  border: 1px solid var(--border-default);
  background: transparent;
  color: var(--text-muted);
  font-size: 12px;
  padding: 6px 12px;
  border-radius: 999px;
  cursor: pointer;
}
.body-type-tab--active {
  color: var(--text-chat);
  border-color: color-mix(in srgb, var(--accent, #3b82f6) 55%, var(--border-default));
  background: color-mix(in srgb, var(--accent, #3b82f6) 14%, transparent);
}
.case-form-body .modal-code-area {
  min-height: 200px;
  max-height: min(40vh, 320px);
}
.case-form-hint {
  margin: 0;
  font-size: 12px;
  color: var(--text-muted);
}
.case-form-side-stack {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-height: 0;
  height: 100%;
}
.case-form-assert-row {
  align-items: stretch;
}
.case-form-assert-main {
  display: flex;
  flex-direction: column;
  min-height: 0;
}
.case-form-assert-main .modal-code-area--assert {
  flex: 1;
  min-height: 120px;
  max-height: none;
}
.case-form-assert-main .code-area-wrap--grow .modal-code-area--assert {
  flex: 1;
  min-height: 120px;
}
.case-form-side-stack .modal-label--grow {
  flex: 1;
  display: flex;
  flex-direction: column;
  min-height: 0;
}
.modal-code-area--precase-compact {
  min-height: 48px;
  max-height: 72px;
  resize: vertical;
}
.case-form-side-stack .modal-label--grow .modal-code-area--extract-grow {
  flex: 1;
  min-height: 96px;
  max-height: none;
}
.modal-code-area--xs {
  min-height: 72px;
  max-height: 120px;
}
.modal-label--block {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-top: 12px;
}
.case-form-split {
  display: grid;
  grid-template-columns: minmax(0, 1.15fr) minmax(0, 0.85fr);
  gap: 14px 16px;
  align-items: stretch;
}
.case-form-split__main {
  display: flex;
  flex-direction: column;
  min-height: 0;
}
.case-form-split__main .modal-code-area {
  flex: 1;
  min-height: 280px;
  max-height: min(52vh, 420px);
}
.case-form-split__side {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-height: 0;
}
.modal-code-area {
  width: 100%;
  box-sizing: border-box;
  resize: none;
  font-family: ui-monospace, Menlo, Monaco, Consolas, monospace;
  font-size: 13px;
  line-height: 1.5;
  white-space: pre-wrap;
  word-break: break-word;
  overflow-wrap: anywhere;
  overflow-x: hidden;
  overflow-y: auto;
  -webkit-overflow-scrolling: touch;
}
.modal-code-area--sm {
  min-height: 96px;
  max-height: 140px;
}
.case-modal--form .modal-input:focus,
.case-modal--form .modal-code-area:focus {
  outline: none;
  box-shadow: none;
  border-color: var(--border-default);
}
.batch-modal {
  width: min(560px, 100%);
}
.debug-modal {
  width: min(1180px, 96vw);
  height: min(90vh, 920px);
  max-height: 90vh;
  min-height: min(640px, 85vh);
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
.debug-modal .case-modal-header,
.debug-modal .case-modal-actions {
  flex-shrink: 0;
}
.case-modal-actions--debug {
  align-items: center;
}
.case-modal-actions__grow {
  flex: 1 1 auto;
  min-width: 8px;
}
.debug-log {
  flex: 1 1 auto;
  min-height: 0;
  margin-bottom: 12px;
  padding: 14px 10px 14px 16px;
  border-radius: 10px;
  border: 1px solid var(--border-default);
  background: var(--surface-inset, var(--surface-btn-icon));
  font-family: ui-monospace, 'SF Mono', Menlo, Consolas, monospace;
  font-size: 12px;
  line-height: 1.45;
  overflow-x: hidden;
  overflow-y: auto;
  overscroll-behavior: contain;
}
.debug-log__empty {
  margin: 0;
  color: var(--text-tips);
}
.debug-log__line {
  margin: 0 0 4px;
  white-space: pre-wrap;
  word-break: break-word;
}
.debug-log__line--info {
  color: var(--text-heading);
}
.debug-log__line--ok {
  color: var(--text-success, #3dd68c);
}
.debug-log__line--warn {
  color: var(--text-warning, #e6b84d);
}
.debug-log__line--error {
  color: var(--text-danger);
}
.debug-log__line--muted {
  color: var(--text-tips);
}
.mini-toast {
  position: fixed;
  top: 20px;
  left: 50%;
  right: auto;
  bottom: auto;
  transform: translateX(-50%);
  z-index: 2000;
  max-width: min(90vw, 420px);
  padding: 10px 16px;
  border-radius: 10px;
  border: 1px solid var(--border-default);
  background: var(--surface-input-overlay);
  color: var(--text-heading);
  font-size: 13px;
  text-align: center;
  box-shadow: var(--shadow-thumb);
  pointer-events: none;
}
.page-btn {
  border: 1px solid transparent;
  background: transparent;
  color: inherit;
  border-radius: 6px;
  padding: 0 8px;
  font: inherit;
  line-height: inherit;
  cursor: pointer;
  transition:
    border-color 0.15s ease,
    background-color 0.15s ease;
}
.page-btn:hover:not(:disabled) {
  border-color: var(--border-default);
  background: var(--surface-hover);
}
.page-btn:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}
.create-hero {
  width: 100%;
  max-width: 440px;
  margin: 0 auto;
  text-align: center;
  display: flex;
  flex-direction: column;
  align-items: stretch;
  gap: 0;
  overflow: visible;
}
.create-title {
  margin: 0 0 32px;
  font-size: clamp(1.75rem, 2.5vw, 2.25rem);
  font-weight: 800;
  color: var(--text-heading);
  letter-spacing: 0.03em;
  text-shadow: 0 0 24px var(--accent-glow);
}
[data-theme='light'] .create-title,
[data-theme='light'] .welcome h1 {
  text-shadow: none;
}
.create-fields {
  display: flex;
  flex-direction: column;
  gap: 22px;
  margin-bottom: 20px;
  text-align: left;
  overflow: visible;
}
.field-block {
  position: relative;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.field-label {
  font-size: 13px;
  color: var(--text-label);
  font-weight: 600;
  letter-spacing: 0.04em;
}
.field-input {
  width: 100%;
  box-sizing: border-box;
  padding: 12px 14px;
  margin: 0;
  border-radius: 10px;
  border: 1px solid var(--border-strong);
  background: var(--surface-input);
  color: var(--text-primary);
  font-size: 15px;
}
.field-input--hero {
  padding: 14px 16px;
  font-size: 16px;
  border-radius: 12px;
  border: 1px solid var(--border-default);
  background: var(--surface-picker-field);
}
.field-input::placeholder {
  color: var(--text-placeholder);
}
.field-input:focus {
  outline: none;
  border-color: var(--border-accent-hover);
  box-shadow: 0 0 0 3px var(--surface-hover-strong);
}
.create-submit {
  align-self: stretch;
  width: 100%;
  box-sizing: border-box;
  margin: 0;
  padding: 12px 20px;
  border: none;
  border-radius: 12px;
  cursor: pointer;
  font-size: 15px;
  font-weight: 700;
  letter-spacing: 0.06em;
  background: var(--accent-btn);
  color: var(--text-on-accent);
  box-shadow: var(--shadow-btn-primary);
  transition:
    transform 0.18s ease,
    box-shadow 0.18s ease,
    filter 0.18s ease;
}
.create-submit:hover:not(:disabled) {
  transform: translateY(-1px);
  box-shadow: var(--shadow-btn-primary-hover);
}
.create-submit:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}
.err-inline {
  margin: 0 0 16px;
  padding: 10px 14px;
  border-radius: 10px;
  font-size: 14px;
  color: var(--text-error-banner);
  background: var(--surface-error-banner);
  border: 1px solid var(--border-error-banner);
}
.conversation-pane {
  flex: 1;
  display: grid;
  grid-template-rows: minmax(0, 1fr) auto;
  gap: 10px;
  min-height: 0;
  overflow: hidden;
}
.conversation-body {
  min-height: 0;
  overflow: hidden;
  display: flex;
  flex-direction: column;
}
.chat-scroll {
  flex: 1;
  min-height: 0;
  overflow-x: hidden;
  overflow-y: auto;
  -webkit-overflow-scrolling: touch;
  scroll-padding-bottom: 56px;
}
.chat-scroll-stack {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  align-items: start;
}
.chat-scroll-under,
.conversation-scope-notch {
  grid-column: 1;
  grid-row: 1;
  min-width: 0;
}
.chat-scroll-under {
  z-index: 1;
}
.conversation-scope-notch {
  position: sticky;
  top: 0;
  z-index: 4;
  display: flex;
  justify-content: center;
  align-items: flex-start;
  width: 100%;
  padding-block: 10px;
  margin: 0;
  pointer-events: none;
  background: transparent;
}
.conversation-scope-notch__pill {
  pointer-events: auto;
  display: flex;
  align-items: center;
  justify-content: center;
  max-width: min(96%, 920px);
  padding-block: 10px;
  padding-inline: clamp(16px, 3vw, 28px);
  border-radius: 999px;
  border: 1px solid var(--border-faint, var(--border-default));
  background: color-mix(in srgb, var(--surface-nav-sidebar, var(--surface-panel)) 96%, transparent);
  backdrop-filter: blur(12px) saturate(1.15);
  -webkit-backdrop-filter: blur(12px) saturate(1.15);
  box-shadow:
    0 6px 24px color-mix(in srgb, var(--shadow-panel, #000) 22%, transparent),
    0 0 0 1px color-mix(in srgb, var(--border-accent, var(--border-default)) 18%, transparent);
}
.conversation-scope-notch__inner {
  display: flex;
  align-items: center;
  justify-content: center;
  max-width: 100%;
  min-width: 0;
  margin: 0;
  padding: 0;
  line-height: 1;
}
.conversation-scope-notch__item {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  flex-shrink: 1;
}
.conversation-scope-notch__label {
  flex-shrink: 0;
  font-size: 12px;
  font-weight: 500;
  line-height: 1;
  letter-spacing: 0.03em;
  color: var(--text-muted);
}
.conversation-scope-notch__value {
  min-width: 0;
  max-width: min(30vw, 260px);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 13px;
  font-weight: 600;
  line-height: 1;
  letter-spacing: 0.01em;
  color: var(--text-heading, var(--text-primary));
}
.conversation-scope-notch__value--placeholder {
  font-weight: 500;
  color: var(--text-muted);
}
.conversation-scope-notch__divider {
  flex-shrink: 0;
  width: 3px;
  height: 3px;
  margin: 0 16px;
  border-radius: 50%;
  background: var(--text-accent-strong, var(--border-accent));
  opacity: 0.45;
}
.conversation-footer {
  min-height: 0;
  position: relative;
  z-index: 1;
}
.conversation-loading {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 22px;
  min-height: min(420px, 55vh);
  margin: auto 0;
}
.conversation-loading-ring {
  width: 56px;
  height: 56px;
  border-radius: 50%;
  border: 3px solid var(--border-spinner);
  border-top-color: var(--accent-strong);
  animation: conversation-spin 0.9s linear infinite;
}
.conversation-loading-text {
  font-size: 20px;
  font-weight: 800;
  letter-spacing: 0.28em;
  color: var(--text-accent-strong);
  text-shadow: 0 0 20px var(--accent-shadow);
}
@keyframes conversation-spin {
  to {
    transform: rotate(360deg);
  }
}
.welcome {
  text-align: center;
  margin: 48px auto 32px;
  max-width: 640px;
}
.welcome h1 {
  margin: 0 0 14px;
  color: var(--text-heading);
  font-size: 34px;
  font-weight: 800;
  text-shadow: 0 0 18px var(--accent-glow);
}
.welcome p {
  margin: 0;
  font-size: 16px;
  color: var(--text-secondary);
  line-height: 1.65;
}
.conversation-hint {
  margin: 20px 8px 24px 8px;
  max-width: 720px;
  padding: 20px 22px;
  text-align: left;
  border-radius: 14px;
  border: 1px solid var(--border-default);
  background: var(--surface-hint);
}
.conversation-hint__title {
  margin: 0 0 10px;
  font-size: 20px;
  font-weight: 700;
  color: var(--text-hint-title);
}
.conversation-hint__scope {
  margin: 0 0 12px;
  font-size: 13px;
  color: var(--text-secondary);
}
.conversation-hint__scope strong {
  color: var(--text-accent-strong);
  font-weight: 600;
}
.conversation-hint__lead {
  margin: 0 0 10px;
  font-size: 14px;
  color: var(--text-hint-lead);
  line-height: 1.6;
}
.conversation-hint__list {
  margin: 0 0 12px;
  padding-left: 1.25em;
  font-size: 14px;
  color: var(--text-secondary);
  line-height: 1.7;
}
.conversation-hint__list li {
  margin-bottom: 4px;
}
.conversation-hint__list strong {
  color: var(--text-heading);
}
.conversation-hint__tip {
  margin: 0;
  font-size: 13px;
  color: var(--text-hint-tip);
  line-height: 1.6;
}
.conversation-hint__tip kbd {
  display: inline-block;
  padding: 1px 6px;
  margin: 0 2px;
  font-size: 12px;
  font-family: inherit;
  border-radius: 4px;
  border: 1px solid var(--border-kbd);
  background: var(--surface-kbd);
  color: var(--text-accent);
}
.chat-older-loading {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  margin-bottom: 12px;
  font-size: 12px;
  color: var(--text-muted);
}
.chat-older-loading__ring {
  width: 14px;
  height: 14px;
  border-radius: 50%;
  border: 2px solid var(--border-spinner);
  border-top-color: var(--accent-strong);
  animation: conversation-spin 0.85s linear infinite;
}
.chat-list {
  /* 28px(content 原右内边距) + 4px(原列表右内边距)，气泡水平位置不变 */
  padding: 8px 32px 16px 4px;
  box-sizing: border-box;
}
.chat-end-anchor {
  height: 72px;
  flex-shrink: 0;
  pointer-events: none;
}
.msg {
  display: flex;
  margin-bottom: 14px;
  min-width: 0;
  max-width: 100%;
  scroll-margin-bottom: 48px;
}
.msg.assistant {
  justify-content: flex-start;
}
.msg.user {
  justify-content: flex-end;
}
.bubble:has(.assistant-case-content) {
  width: fit-content;
  max-width: min(92%, 960px);
  min-width: 0;
  overflow-x: hidden;
}
.bubble--case-intro {
  width: fit-content;
  max-width: min(78%, 520px);
  margin-bottom: 4px;
}
.bubble--case-card {
  width: fit-content;
  max-width: min(92%, 960px);
  min-width: 0;
}
.bubble--case-card :deep(.case-detail-card) {
  margin: 0;
}
.bubble {
  flex: 0 1 auto;
  width: fit-content;
  min-width: 0;
  max-width: 78%;
  background: var(--surface-bubble-assistant);
  border: 1px solid var(--border-default);
  border-radius: 14px;
  padding: 12px 14px;
  line-height: 1.65;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  word-break: break-word;
  overflow-x: hidden;
  color: var(--text-primary);
  box-shadow: var(--shadow-bubble);
}
.msg.assistant .bubble {
  border: none;
}
.msg.user .bubble {
  width: fit-content;
  min-width: 0;
  max-width: 78%;
  background: var(--surface-bubble-user);
  border-color: var(--border-accent);
}
.bubble--thinking {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  min-height: 40px;
  color: var(--text-thinking);
}
.bubble--enriching {
  display: flex;
  flex-direction: column;
  gap: 10px;
  color: var(--text-thinking);
}
.enriching-preview {
  max-height: 240px;
  overflow-y: auto;
  white-space: pre-wrap;
  word-break: break-word;
  color: var(--text-primary);
  font-size: 14px;
  line-height: 1.5;
  opacity: 0.92;
}
.enriching-label {
  display: inline-flex;
  align-items: center;
}
.thinking-text {
  font-size: inherit;
  line-height: inherit;
  letter-spacing: 0.04em;
}
.thinking-dots {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}
.thinking-dots span {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--surface-thinking-dot);
  animation: thinking-bounce 1.1s ease-in-out infinite;
}
.thinking-dots span:nth-child(2) {
  animation-delay: 0.15s;
}
.thinking-dots span:nth-child(3) {
  animation-delay: 0.3s;
}
@keyframes thinking-bounce {
  0%,
  80%,
  100% {
    transform: translateY(0);
    opacity: 0.45;
  }
  40% {
    transform: translateY(-3px);
    opacity: 1;
  }
}
.bubble--streaming {
  border: none;
  box-shadow: var(--shadow-bubble);
}
.stream-caret {
  display: inline-block;
  width: 2px;
  height: 1em;
  margin-left: 2px;
  vertical-align: text-bottom;
  background: var(--surface-caret);
  animation: stream-caret-blink 0.9s step-end infinite;
}
@keyframes stream-caret-blink {
  50% {
    opacity: 0;
  }
}
.composer-dock {
  position: relative;
  padding: 14px 16px 12px;
  border-radius: 20px;
  border: none;
  background: var(--surface-composer-dock);
  box-shadow: var(--shadow-composer-dock);
  backdrop-filter: blur(12px);
}
.mention-menu {
  position: absolute;
  left: 12px;
  right: 12px;
  bottom: calc(100% + 8px);
  z-index: 5;
  display: flex;
  flex-direction: column;
  gap: 2px;
  max-height: 280px;
  overflow: auto;
  padding: 6px;
  border-radius: 12px;
  background: var(--surface-composer-dock, #fff);
  box-shadow: var(--shadow-composer);
}
.mention-item {
  width: 100%;
  display: grid;
  grid-template-columns: 52px minmax(72px, auto) minmax(0, 1fr);
  gap: 8px;
  align-items: center;
  justify-content: flex-start;
  min-height: 36px;
  padding: 6px 8px;
  border: 0;
  border-radius: 8px;
  background: transparent;
  color: var(--text-primary);
  text-align: left;
  cursor: pointer;
}
.mention-item.active,
.mention-item:hover {
  background: var(--shell-nav-hover-bg, var(--surface-hover));
  color: var(--text-primary);
  filter: none;
}
.mention-item__kind {
  font-size: 12px;
  color: var(--text-accent);
}
.mention-item__name {
  font-size: 13px;
  font-weight: 650;
}
.mention-item__summary {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 12px;
  color: var(--text-muted);
}
[data-theme='light'] .composer-dock {
  backdrop-filter: none;
}
.composer-attach {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px 10px;
  margin-bottom: 10px;
  padding: 8px 10px;
  border-radius: 10px;
  background: var(--surface-import-attach);
  border: 1px solid var(--border-import-attach);
}
.composer-attach__icon {
  display: inline-flex;
  color: var(--text-accent-strong);
}
.composer-attach__kind {
  font-size: 12px;
  font-weight: 700;
  color: var(--text-accent-strong);
}
.composer-attach__name {
  flex: 1;
  min-width: 0;
  font-size: 13px;
  font-weight: 600;
  color: var(--text-heading);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.composer-attach__meta {
  font-size: 12px;
  color: var(--text-muted);
}
.composer-attach__remove {
  flex-shrink: 0;
  width: 24px;
  height: 24px;
  margin-left: auto;
  padding: 0;
  border: none;
  border-radius: 6px;
  background: transparent;
  color: var(--text-muted);
  font-size: 18px;
  line-height: 1;
  cursor: pointer;
  transition:
    background 0.15s ease,
    color 0.15s ease;
}
.composer-attach__remove:hover:not(:disabled) {
  background: var(--surface-hover);
  color: var(--text-heading);
}
.composer-attach__remove:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}
.composer-textarea {
  display: block;
  width: 100%;
  box-sizing: border-box;
  margin: 0 0 10px;
  min-height: 88px;
  max-height: 132px;
  padding: 4px 2px 8px;
  resize: none;
  overflow-y: hidden;
  border: none;
  border-radius: 0;
  background: transparent;
  color: var(--text-primary);
  font-size: 15px;
  line-height: 1.55;
  font-family: inherit;
  outline: none;
  scrollbar-width: none;
  -ms-overflow-style: none;
}
.composer-textarea::-webkit-scrollbar {
  width: 0;
  height: 0;
  display: none;
}
.composer-textarea::placeholder {
  color: var(--text-composer-placeholder);
}
.composer-textarea:focus,
.composer-textarea:focus-visible {
  border: none;
  outline: none;
  box-shadow: none;
}
.composer-textarea:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}
.composer-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 10px;
  padding-top: 10px;
  border-top: 1px solid var(--border-subtle);
}
.quick-chip {
  padding: 6px 11px;
  border-radius: 999px;
  border: 1px solid var(--border-chip);
  background: var(--surface-chip);
  color: var(--text-secondary);
  font-size: 12px;
  font-weight: 600;
  letter-spacing: 0.02em;
  cursor: pointer;
  transition:
    background 0.15s ease,
    border-color 0.15s ease,
    color 0.15s ease;
}
.quick-chip:hover:not(:disabled) {
  background: var(--surface-hover-strong);
  border-color: var(--border-accent);
  color: var(--text-heading);
}
.quick-chip:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
.visually-hidden {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: -1px;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
  white-space: nowrap;
  border: 0;
}
.err-footer {
  margin: 10px 0 0;
  color: var(--text-danger);
  font-size: 14px;
}
@media (max-width: 920px) {
  .manage-search {
    flex-wrap: wrap;
    align-items: flex-start;
  }
  .manage-search__filters {
    flex: 1 1 100%;
    flex-wrap: wrap;
  }
  .manage-search__aside {
    flex: 1 1 100%;
    flex-wrap: wrap;
    justify-content: flex-end;
  }
  .manage-search__batch-slot--active {
    flex: 1 1 100%;
    width: 100%;
    min-width: 0;
    justify-content: flex-start;
  }
  .case-form-grid {
    grid-template-columns: 1fr;
  }
  .case-modal--form {
    width: calc(100vw - 24px);
    max-height: 94vh;
  }
  .case-form-section__grid--quad,
  .case-form-section__grid--meta {
    grid-template-columns: 1fr;
  }
  .case-form-split {
    grid-template-columns: 1fr;
  }
  .case-form-split__main .modal-code-area {
    min-height: 200px;
    max-height: 240px;
  }
}
</style>
