<script setup lang="ts">
import { nextTick, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import http from '../../../api/http'
import CaseManagePane from '../components/CaseManagePane.vue'
import ChatPanel from '../components/ChatPanel.vue'
import ParamManagePane from '../components/ParamManagePane.vue'
import ProjectManagePane from '../components/ProjectManagePane.vue'
const CHAT_MESSAGE_PAGE_SIZE = 10

type ChatPanelExpose = {
  scrollToBottom?: () => void
  showToast?: (text: string) => void
  focusComposer?: () => void
  getChatScrollEl?: () => HTMLElement | null
}
import type {
  InterfaceConversation,
  InterfaceMessage,
  InterfaceMode,
  InterfaceTestCaseRow,
} from '../types'
import { scrubAssistantReplyText } from '../utils/assistantIntroSanitize'
import {
  caseDraftKey,
  embedCaseIdsInAssistantContent,
  findCaseRowForDraft,
  isCaseDraftSyncedWithRow,
  splitAssistantCaseContent,
  type InterfaceCaseDraft,
} from '../utils/parseCaseJson'
import {
  buildImportFilePayload,
  mergeImportDraft,
  type ImportFilePayload,
  type UserMessageDisplay,
} from '../utils/buildImportFileMessage'
import { streamConversationSend } from '../utils/streamConversationSend'
import { clearUserDisplay } from '../../../utils/userDisplay'
import {
  buildInterfaceQuery,
  parseInterfaceNav,
  saveInterfaceNav,
  type InterfaceNavState,
} from '../utils/interfaceRoute'

const route = useRoute()
const router = useRouter()
const initialNav = parseInterfaceNav(route.query)
const mode = ref<InterfaceMode>(initialNav.mode)
const sending = ref(false)
const savingCaseKey = ref<string | null>(null)
const conversationLoading = ref(false)
const conversationsLoading = ref(true)
const interfaceCasesLoading = ref(true)
const interfaceCases = ref<InterfaceTestCaseRow[]>([])
const interfaceCasesTotal = ref(0)
const manageModuleFacets = ref<string[]>([])
const lastManageQuery = ref<Record<string, string | number> | null>(null)
/** 防止用例列表并发请求乱序回写（会导致「仅自己/全部」看起来反了） */
let interfaceCasesRequestSeq = 0
const conversationScope = ref({ projectName: '', systemName: '', caseModuleName: '' })
/** 当前对话内已从卡片保存成功的 method|url|title 键（补全列表 scope=mine 刷新前的「已保存」态） */
const chatSavedCaseKeys = ref<string[]>([])
/** 草稿键 → 用例库 ID，用于编辑后按 ID 更新 */
const chatSavedCaseKeyToId = ref<Record<string, number>>({})
/** 本轮对话 AI 识别到的编辑目标用例 ID（由后端 meta 返回） */
const activeEditCaseId = ref<number | null>(null)
const conversations = ref<InterfaceConversation[]>([])
const activeConversationId = ref<number | null>(initialNav.conversationId)
let skipRouteSync = false
const messages = ref<InterfaceMessage[]>([])
const hasMoreMessages = ref(false)
const messagesOlderLoading = ref(false)
const chatAutoScroll = ref(true)
const draft = ref('')
/** 已选文件完整正文，发送时与输入框说明合并；不在聊天区展示正文 */
const pendingImport = ref<ImportFilePayload | null>(null)
const createProjectName = ref('')
const createModuleName = ref('')
const createCaseModuleName = ref('')
const error = ref('')

type InterfaceProjectPick = { name: string; system_name: string }
const interfaceProjectsForCreate = ref<InterfaceProjectPick[]>([])
const chatPanelRef = ref<ChatPanelExpose | null>(null)
const caseManageRef = ref<{ showToast?: (text: string) => void } | null>(null)

const loadInterfaceProjectsForCreate = async () => {
  try {
    const { data } = await http.get('/api/v1/interface-auto/projects')
    interfaceProjectsForCreate.value = (data.items || []).map(
      (x: { name?: string; system_name?: string }) => ({
        name: (x.name || '').trim(),
        system_name: (x.system_name || '').trim(),
      }),
    )
  } catch {
    interfaceProjectsForCreate.value = []
  }
}

const getErrorMessage = (e: unknown, fallback: string) => {
  const err = e as { response?: { status?: number; data?: { message?: string; detail?: string } } }
  const status = err?.response?.status
  const data = err?.response?.data || {}
  if (status === 401) {
    localStorage.removeItem('token')
    clearUserDisplay()
    setTimeout(() => {
      router.push('/login')
    }, 300)
    return '登录已失效或未登录，即将跳转到登录页'
  }
  return data.message || data.detail || fallback
}

const caseListScope = ref<'mine' | 'all'>('mine')

const mapCaseItem = (row: Record<string, unknown>): InterfaceTestCaseRow => ({
  id: Number(row.id),
  project: String(row.project || ''),
  module: String(row.module || ''),
  moduleName: String(row.moduleName ?? row.module_name ?? ''),
  debugStatus: (['pending', 'passed', 'failed'].includes(String(row.debugStatus || row.debug_status))
    ? String(row.debugStatus || row.debug_status)
    : 'pending') as InterfaceTestCaseRow['debugStatus'],
  title: String(row.title || ''),
  url: String(row.url || ''),
  method: String(row.method || 'GET'),
  bodyType: (['none', 'json', 'form-urlencoded', 'form-data', 'text'].includes(
    String(row.bodyType || row.body_type || 'json'),
  )
    ? String(row.bodyType || row.body_type || 'json')
    : 'json') as InterfaceTestCaseRow['bodyType'],
  requestParams: String(row.requestParams ?? row.request_params ?? '{}'),
  caseRequestHeaders: String(row.caseRequestHeaders ?? row.case_request_headers ?? '{}'),
  responseAssert: String(row.responseAssert ?? '{}'),
  extractData: String(row.extractData ?? ''),
  preCase: String(row.preCase ?? ''),
  preSql: String(row.preSql ?? row.pre_sql ?? ''),
  postSql: String(row.postSql ?? row.post_sql ?? ''),
  skipped: Boolean(row.skipped),
  waitSeconds: Number(row.waitSeconds ?? 0),
  conversationId:
    row.conversationId != null && row.conversationId !== ''
      ? Number(row.conversationId)
      : null,
  updatedBy: String(row.updatedBy ?? row.updated_by_username ?? ''),
  updatedAt: String(row.updatedAt ?? row.updated_at ?? ''),
})

const allCasesByIdMap = (): Record<number, InterfaceTestCaseRow> => {
  const map: Record<number, InterfaceTestCaseRow> = {}
  for (const row of interfaceCases.value) {
    map[row.id] = row
  }
  return map
}

/** 根据当前对话消息与用例库，重建「已保存」态映射（刷新/重进对话后仍显示已保存） */
const rebuildChatSavedCaseState = () => {
  const pn = conversationScope.value.projectName.trim()
  const sn = conversationScope.value.systemName.trim()
  if (!pn || !sn) {
    chatSavedCaseKeys.value = []
    chatSavedCaseKeyToId.value = {}
    return
  }
  const scoped = interfaceCases.value.filter((c) => c.project === pn && c.module === sn)
  const allById = allCasesByIdMap()
  const nextKeys = new Set<string>()
  const nextMap: Record<string, number> = {}
  const convId = activeConversationId.value

  for (const m of messages.value) {
    if (m.role !== 'assistant') continue
    const { cases } = splitAssistantCaseContent(m.content)
    for (const draft of cases) {
      const row = findCaseRowForDraft(draft, scoped, {
        caseKeyToId: nextMap,
        activeEditCaseId: activeEditCaseId.value,
        conversationId: convId,
        allCasesById: allById,
      })
      if (!row) continue
      nextMap[caseDraftKey(draft)] = row.id
      nextMap[caseDraftKey(row)] = row.id
      if (isCaseDraftSyncedWithRow(draft, row)) {
        nextKeys.add(caseDraftKey(row))
      }
    }
  }
  chatSavedCaseKeys.value = [...nextKeys]
  chatSavedCaseKeyToId.value = nextMap
}

const patchMessagesWithSavedCaseIds = (
  msgs: InterfaceMessage[],
  savedRows: Array<Record<string, unknown>>,
): InterfaceMessage[] => {
  const idByKey: Record<string, number> = {}
  for (const row of savedRows) {
    const id = Number(row.id)
    if (!Number.isFinite(id) || id <= 0) continue
    idByKey[
      caseDraftKey({
        method: String(row.method || 'GET'),
        url: String(row.url || ''),
        title: String(row.title || ''),
        caseRequestHeaders: String(row.caseRequestHeaders ?? row.case_request_headers ?? ''),
        requestParams: String(row.requestParams ?? row.request_params ?? '{}'),
        bodyType: String(row.bodyType ?? row.body_type ?? 'json') as InterfaceCaseDraft['bodyType'],
      })
    ] = id
  }
  if (!Object.keys(idByKey).length) return msgs
  return msgs.map((m) => {
    if (m.role !== 'assistant') return m
    const nextContent = embedCaseIdsInAssistantContent(m.content, idByKey)
    return nextContent === m.content ? m : { ...m, content: nextContent }
  })
}

const effectiveCaseScope = (): 'mine' | 'all' =>
  mode.value === 'conversation' ? 'all' : caseListScope.value

type CaseListQuery = {
  silent?: boolean
  scope?: 'mine' | 'all'
  page?: number
  page_size?: number
  project?: string
  system?: string
  moduleName?: string
  title?: string
  url?: string
  caseId?: string
  debugStatus?: string
  updatedBy?: string
  include_facets?: boolean
  /** 管理页完整查询（服务端分页） */
  manage?: boolean
}

const loadInterfaceCases = async (opts?: CaseListQuery) => {
  const requestSeq = ++interfaceCasesRequestSeq
  if (!opts?.silent) interfaceCasesLoading.value = true
  try {
    const scope = opts?.scope ?? effectiveCaseScope()
    const params: Record<string, string | number> = { scope }
    const isManage = opts?.manage || mode.value === 'manage'
    if (isManage) {
      params.page = opts?.page ?? 1
      params.page_size = opts?.page_size ?? 30
      if (opts?.project) params.project = opts.project
      if (opts?.system) params.system = opts.system
      if (opts?.moduleName) params.moduleName = opts.moduleName
      if (opts?.title) params.title = opts.title
      if (opts?.url) params.url = opts.url
      if (opts?.caseId) params.caseId = opts.caseId
      if (opts?.debugStatus) params.debugStatus = opts.debugStatus
      if (opts?.updatedBy) params.updatedBy = opts.updatedBy
      params.include_facets = '1'
      lastManageQuery.value = { ...params }
    } else {
      // 对话页：用于匹配已入库用例，取较新一批即可
      params.page = 1
      params.page_size = 500
    }
    const { data } = await http.get('/api/v1/interface-auto/cases', { params })
    // 过期响应直接丢弃，避免旧 scope 覆盖新筛选结果
    if (requestSeq !== interfaceCasesRequestSeq) return
    interfaceCases.value = (data.items || []).map((row: Record<string, unknown>) =>
      mapCaseItem(row),
    )
    interfaceCasesTotal.value = Number(data.total ?? interfaceCases.value.length) || 0
    const facets = data.facets?.module_names
    manageModuleFacets.value = Array.isArray(facets)
      ? facets.map((x: unknown) => String(x || '').trim()).filter(Boolean)
      : []
    if (mode.value === 'conversation' && activeConversationId.value) {
      rebuildChatSavedCaseState()
    }
  } catch (e: unknown) {
    if (requestSeq !== interfaceCasesRequestSeq) return
    error.value = getErrorMessage(e, '加载用例失败')
  } finally {
    if (requestSeq === interfaceCasesRequestSeq && !opts?.silent) {
      interfaceCasesLoading.value = false
    }
  }
}

const reloadManageCases = (query: Record<string, string | number>) => {
  const scopeRaw = String(query.scope || caseListScope.value || 'mine')
  const scope: 'mine' | 'all' = scopeRaw === 'all' ? 'all' : 'mine'
  // 与按钮文案同步，避免子组件 emit 与 v-model 更新时序不一致
  if (caseListScope.value !== scope) caseListScope.value = scope
  void loadInterfaceCases({
    silent: false,
    manage: true,
    scope,
    page: Number(query.page) || 1,
    page_size: Number(query.page_size) || 30,
    project: query.project ? String(query.project) : undefined,
    system: query.system ? String(query.system) : undefined,
    moduleName: query.moduleName ? String(query.moduleName) : undefined,
    title: query.title ? String(query.title) : undefined,
    url: query.url ? String(query.url) : undefined,
    caseId: query.caseId ? String(query.caseId) : undefined,
    debugStatus: query.debugStatus ? String(query.debugStatus) : undefined,
    updatedBy: query.updatedBy ? String(query.updatedBy) : undefined,
  })
}

const reloadCasesAfterMutation = async () => {
  if (mode.value === 'manage' && lastManageQuery.value) {
    await loadInterfaceCases({
      silent: true,
      manage: true,
      scope: (lastManageQuery.value.scope as 'mine' | 'all') || caseListScope.value,
      page: Number(lastManageQuery.value.page) || 1,
      page_size: Number(lastManageQuery.value.page_size) || 30,
      project: lastManageQuery.value.project ? String(lastManageQuery.value.project) : undefined,
      system: lastManageQuery.value.system ? String(lastManageQuery.value.system) : undefined,
      moduleName: lastManageQuery.value.moduleName
        ? String(lastManageQuery.value.moduleName)
        : undefined,
      title: lastManageQuery.value.title ? String(lastManageQuery.value.title) : undefined,
      url: lastManageQuery.value.url ? String(lastManageQuery.value.url) : undefined,
      caseId: lastManageQuery.value.caseId ? String(lastManageQuery.value.caseId) : undefined,
      debugStatus: lastManageQuery.value.debugStatus
        ? String(lastManageQuery.value.debugStatus)
        : undefined,
      updatedBy: lastManageQuery.value.updatedBy
        ? String(lastManageQuery.value.updatedBy)
        : undefined,
    })
    return
  }
  await loadInterfaceCases({ silent: true })
}

const loadConversations = async (opts?: { silent?: boolean }) => {
  if (!opts?.silent) conversationsLoading.value = true
  try {
    const { data } = await http.get('/api/v1/interface-auto/conversations')
    conversations.value = data.items || []
  } catch (e: unknown) {
    error.value = getErrorMessage(e, '加载会话失败')
  } finally {
    if (!opts?.silent) conversationsLoading.value = false
  }
}

const prependConversation = (item: InterfaceConversation) => {
  conversations.value = [item, ...conversations.value.filter((x) => x.id !== item.id)]
}

let openConversationSeq = 0

const currentNav = (): InterfaceNavState => ({
  mode: mode.value,
  conversationId: mode.value === 'conversation' ? activeConversationId.value : null,
})

const syncNavToUrl = async (state: InterfaceNavState) => {
  saveInterfaceNav(state)
  skipRouteSync = true
  try {
    await router.replace({
      path: '/interface-auto',
      query: buildInterfaceQuery(state),
    })
  } finally {
    skipRouteSync = false
  }
}

const openConversation = async (conversationId: number, options?: { skipUrl?: boolean }) => {
  const seq = ++openConversationSeq
  mode.value = 'conversation'
  activeConversationId.value = conversationId
  if (!options?.skipUrl) {
    await syncNavToUrl({ mode: 'conversation', conversationId })
  }
  messages.value = []
  hasMoreMessages.value = false
  conversationLoading.value = true
  error.value = ''
  try {
    const [detailRes] = await Promise.all([
      http.get(`/api/v1/interface-auto/conversations/${conversationId}`, {
        params: { limit: CHAT_MESSAGE_PAGE_SIZE },
      }),
      loadInterfaceCases({ silent: true }),
    ])
    const { data } = detailRes
    if (seq !== openConversationSeq) return
    messages.value = data.messages || []
    hasMoreMessages.value = Boolean(data.has_more_messages)
    chatAutoScroll.value = true
    conversationScope.value = {
      projectName: (data.project_name || '').trim(),
      systemName: (data.system_name || data.module_name || '').trim(),
      caseModuleName: (data.case_module_name || '').trim(),
    }
    activeEditCaseId.value = null
    rebuildChatSavedCaseState()
  } catch (e: unknown) {
    if (seq !== openConversationSeq) return
    error.value = getErrorMessage(e, '加载会话详情失败')
  } finally {
    if (seq === openConversationSeq) conversationLoading.value = false
  }
}

const loadOlderMessages = async () => {
  const cid = activeConversationId.value
  const oldestId = messages.value[0]?.id
  if (!cid || !oldestId || !hasMoreMessages.value || messagesOlderLoading.value) return

  const scrollEl = chatPanelRef.value?.getChatScrollEl?.()
  const prevScrollHeight = scrollEl?.scrollHeight ?? 0

  messagesOlderLoading.value = true
  chatAutoScroll.value = false
  error.value = ''
  try {
    const { data } = await http.get(`/api/v1/interface-auto/conversations/${cid}`, {
      params: { limit: CHAT_MESSAGE_PAGE_SIZE, before_id: oldestId },
    })
    const older = (data.messages || []) as InterfaceMessage[]
    if (older.length) {
      messages.value = [...older, ...messages.value]
    }
    hasMoreMessages.value = Boolean(data.has_more_messages)
    await nextTick()
    if (scrollEl) {
      scrollEl.scrollTop += scrollEl.scrollHeight - prevScrollHeight
    }
  } catch (e: unknown) {
    error.value = getErrorMessage(e, '加载更早消息失败')
  } finally {
    messagesOlderLoading.value = false
  }
}

const createDraftConversation = async (options?: { skipUrl?: boolean }) => {
  mode.value = 'create'
  activeConversationId.value = null
  messages.value = []
  hasMoreMessages.value = false
  chatSavedCaseKeys.value = []
  chatSavedCaseKeyToId.value = {}
  activeEditCaseId.value = null
  draft.value = ''
  createProjectName.value = ''
  createModuleName.value = ''
  createCaseModuleName.value = ''
  error.value = ''
  await loadInterfaceProjectsForCreate()
  if (!options?.skipUrl) {
    await syncNavToUrl({ mode: 'create', conversationId: null })
  }
}

const submitCreateConversation = async () => {
  const projectName = createProjectName.value.trim()
  const moduleName = createModuleName.value.trim()
  if (!projectName || !moduleName || sending.value) {
    if (!projectName) error.value = '请选择项目名称'
    else if (!moduleName) error.value = '请选择系统名称'
    return
  }
  sending.value = true
  error.value = ''
  try {
    const { data } = await http.post('/api/v1/interface-auto/conversations/create', {
      purpose: 'interface',
      project_name: projectName,
      module_name: moduleName,
      case_module_name: createCaseModuleName.value.trim(),
    })
    activeConversationId.value = data.conversation_id
    messages.value = []
    mode.value = 'conversation'
    prependConversation({
      id: data.conversation_id,
      title: data.title,
      project_name: (data.project_name || projectName).trim(),
      updated_at: new Date().toISOString(),
      owner: typeof data.owner === 'string' ? data.owner : undefined,
    })
    conversationScope.value = {
      projectName: (data.project_name || projectName).trim(),
      systemName: (data.system_name || data.module_name || moduleName).trim(),
      caseModuleName: (data.case_module_name || createCaseModuleName.value || '').trim(),
    }
    await syncNavToUrl({ mode: 'conversation', conversationId: data.conversation_id })
  } catch (e: unknown) {
    error.value = getErrorMessage(e, '创建会话失败')
  } finally {
    sending.value = false
  }
}

const sendMessageWithContent = async (
  content: string,
  opts?: {
    restoreDraftOnError?: boolean
    userDisplay?: UserMessageDisplay
    draftSnapshot?: string
    pendingSnapshot?: ImportFilePayload | null
  },
) => {
  const text = content.trim()
  if (!text || sending.value) return
  sending.value = true
  error.value = ''
  const userMsgId = Date.now()
  const assistantMsgId = userMsgId + 1
  const optimisticUser: InterfaceMessage = {
    id: userMsgId,
    role: 'user',
    content: text,
    userDisplay: opts?.userDisplay,
    created_at: new Date().toISOString(),
  }
  const thinkingAssistant: InterfaceMessage = {
    id: assistantMsgId,
    role: 'assistant',
    content: '',
    status: 'thinking',
    created_at: new Date().toISOString(),
  }
  messages.value.push(optimisticUser, thinkingAssistant)
  chatAutoScroll.value = true
  await nextTick()
  chatPanelRef.value?.scrollToBottom?.()
  const patchAssistant = (patch: Partial<InterfaceMessage>) => {
    messages.value = messages.value.map((m) =>
      m.id === assistantMsgId ? { ...m, ...patch } : m,
    )
  }
  let assistantAcc = ''
  let streamMode: 'text' | 'cases' = 'text'
  try {
    await streamConversationSend({
      conversationId: activeConversationId.value,
      content: text,
      onEvent: (evt) => {
        if (evt.type === 'meta') {
          activeEditCaseId.value = evt.edit_case_id ?? null
          if (!activeConversationId.value) {
            activeConversationId.value = evt.conversation_id
            prependConversation({
              id: evt.conversation_id,
              title: evt.title,
              updated_at: new Date().toISOString(),
              owner: evt.owner,
            })
          }
          mode.value = 'conversation'
          void syncNavToUrl({ mode: 'conversation', conversationId: evt.conversation_id })
          streamMode = evt.expect_case_json ? 'cases' : 'text'
          if (streamMode === 'cases') {
            patchAssistant({
              status: 'streaming',
              streamMode: 'cases',
              streamStatusLabel: '正在分析并生成用例…',
              content: '',
            })
          }
          return
        }
        if (evt.type === 'status') {
          patchAssistant({
            streamStatusLabel: evt.label,
            status: 'streaming',
            streamMode: streamMode === 'cases' ? 'cases' : undefined,
          })
          chatPanelRef.value?.scrollToBottom?.()
          return
        }
        if (evt.type === 'token') {
          if (!evt.delta) return
          assistantAcc += evt.delta
          if (streamMode === 'cases') return
          patchAssistant({
            content: assistantAcc,
            status: 'streaming',
            streamMode: 'text',
          })
          chatPanelRef.value?.scrollToBottom?.()
          return
        }
        if (evt.type === 'done') {
          assistantAcc = scrubAssistantReplyText(evt.assistant || assistantAcc)
          const hasCases = /```case-json|"\s*cases\s*"\s*:/i.test(assistantAcc)
          const mode = hasCases ? 'cases' : 'text'
          streamMode = mode
          patchAssistant({
            content: assistantAcc,
            status: evt.needs_enrichment ? 'enriching' : 'done',
            streamMode: mode,
            streamStatusLabel:
              evt.needs_enrichment && hasCases ? '正在验证接口并完善断言…' : undefined,
          })
          chatPanelRef.value?.scrollToBottom?.()
          return
        }
        if (evt.type === 'enriching') {
          patchAssistant({
            content: assistantAcc,
            status: 'enriching',
            streamMode: 'cases',
            streamStatusLabel: '正在验证接口并完善断言…',
          })
          chatPanelRef.value?.scrollToBottom?.()
          return
        }
        if (evt.type === 'final') {
          assistantAcc = scrubAssistantReplyText(evt.assistant || assistantAcc)
          const hasCases = /```case-json|"\s*cases\s*"\s*:/i.test(assistantAcc)
          patchAssistant({
            content: assistantAcc,
            status: 'done',
            streamMode: hasCases ? 'cases' : 'text',
            streamStatusLabel: undefined,
          })
          conversations.value = conversations.value.map((x) =>
            x.id === activeConversationId.value
              ? { ...x, updated_at: new Date().toISOString() }
              : x,
          )
          chatPanelRef.value?.scrollToBottom?.()
          return
        }
        if (evt.type === 'error') {
          throw new Error(evt.message)
        }
      },
    })
    if (messages.value.find((m) => m.id === assistantMsgId)?.status !== 'done') {
      patchAssistant({ content: assistantAcc || '抱歉，AI 暂时无法响应，请稍后重试。', status: 'done' })
    }
  } catch (e: unknown) {
    error.value = getErrorMessage(e, '发送失败，请重试')
    messages.value = messages.value.filter(
      (x) => x.id !== optimisticUser.id && x.id !== assistantMsgId,
    )
    if (opts?.restoreDraftOnError) {
      draft.value = opts.draftSnapshot ?? ''
      pendingImport.value = opts.pendingSnapshot ?? null
    }
  } finally {
    sending.value = false
    chatPanelRef.value?.focusComposer?.()
  }
}

const sendMessage = async () => {
  const draftText = draft.value.trim()
  const pending = pendingImport.value
  if (!draftText && !pending) return
  if (sending.value) return

  let apiContent = draftText
  let userDisplay: UserMessageDisplay | undefined
  if (pending) {
    const merged = mergeImportDraft(draftText, pending)
    apiContent = merged.apiContent
    userDisplay = merged.display
  }
  const draftSnapshot = draft.value
  const pendingSnapshot = pendingImport.value
  draft.value = ''
  pendingImport.value = null
  await sendMessageWithContent(apiContent, {
    restoreDraftOnError: true,
    userDisplay,
    draftSnapshot,
    pendingSnapshot,
  })
}

const removeConversation = async (conversationId: number) => {
  const prev = conversations.value
  const wasActive = activeConversationId.value === conversationId
  conversations.value = prev.filter((x) => x.id !== conversationId)
  try {
    await http.delete(`/api/v1/interface-auto/conversations/${conversationId}/delete`)
    if (wasActive) {
      const { data } = await http.get('/api/v1/interface-auto/conversations')
      const next = (data.items || [])[0]
      if (next?.id) await openConversation(Number(next.id))
      else await createDraftConversation()
    }
  } catch (e: unknown) {
    conversations.value = prev
    error.value = getErrorMessage(e, '删除会话失败')
  }
}

/** 快捷栏选择文件：写入输入框预览，发送时再附带完整文档 */
const onImportFile = async (payload: { kind: 'swagger' | 'apifox' | 'postman'; file: File }) => {
  if (sending.value) return
  error.value = ''
  try {
    const imp = await buildImportFilePayload(payload.kind, payload.file)
    pendingImport.value = imp
    chatPanelRef.value?.showToast?.(`已导入 ${imp.fileName}`)
  } catch (e: unknown) {
    error.value = e instanceof Error ? e.message : '导入文件失败，请检查格式后重试'
  }
}

const onEditCase = (conversationId: number) => {
  openConversation(conversationId)
}

const switchTopMode = async (
  targetMode: Extract<InterfaceMode, 'manage' | 'project' | 'params'>,
  options?: { skipUrl?: boolean },
) => {
  const enteringManage = targetMode === 'manage' && mode.value !== 'manage'
  if (enteringManage) {
    // 仅从其它页切入管理时清空对话页缓存；刷新时 mode 已是 manage，不能再清，否则会转圈且不再请求
    interfaceCases.value = []
    interfaceCasesTotal.value = 0
    interfaceCasesLoading.value = true
  }
  mode.value = targetMode
  activeConversationId.value = null
  messages.value = []
  hasMoreMessages.value = false
  error.value = ''
  if (!options?.skipUrl) {
    await syncNavToUrl({ mode: targetMode, conversationId: null })
  }
}

const applyNav = async (nav: InterfaceNavState, options?: { skipUrl?: boolean }) => {
  if (nav.mode === 'conversation' && nav.conversationId) {
    await openConversation(nav.conversationId, options)
    return
  }
  if (nav.mode === 'create') {
    await createDraftConversation(options)
    return
  }
  if (nav.mode === 'manage' || nav.mode === 'project' || nav.mode === 'params') {
    await switchTopMode(nav.mode, options)
  }
}

const serializeCaseDraft = (d: InterfaceCaseDraft) => ({
  title: d.title,
  url: d.url,
  method: d.method,
  bodyType: d.bodyType || 'json',
  requestParams:
    typeof d.requestParams === 'object' ? JSON.stringify(d.requestParams) : d.requestParams,
  responseAssert:
    typeof d.responseAssert === 'object' ? JSON.stringify(d.responseAssert) : d.responseAssert,
  extractData: d.extractData || '',
  preCase: d.preCase || '',
})

const resolveSaveCaseId = (d: InterfaceCaseDraft): number | undefined => {
  const pn = conversationScope.value.projectName.trim()
  const sn = conversationScope.value.systemName.trim()
  if (!pn || !sn) return d.caseId && d.caseId > 0 ? d.caseId : undefined
  const scoped = interfaceCases.value.filter((c) => c.project === pn && c.module === sn)
  const row = findCaseRowForDraft(d, scoped, {
    caseKeyToId: chatSavedCaseKeyToId.value,
    activeEditCaseId: activeEditCaseId.value,
    conversationId: activeConversationId.value,
    allCasesById: allCasesByIdMap(),
  })
  return row?.id ?? (d.caseId && d.caseId > 0 ? d.caseId : undefined)
}

const saveCasesFromChat = async (drafts: InterfaceCaseDraft[]) => {
  if (!drafts.length) return
  const projectName = conversationScope.value.projectName.trim()
  const systemName = conversationScope.value.systemName.trim()
  if (!projectName || !systemName) {
    error.value = '当前对话未绑定项目/系统，请先通过「创建对话」选择项目与系统'
    return
  }
  savingCaseKey.value = drafts.length === 1 ? caseDraftKey(drafts[0]) : null
  error.value = ''
  try {
    const { data } = await http.post('/api/v1/interface-auto/cases/batch-save', {
      conversation_id: activeConversationId.value,
      project_name: projectName,
      system_name: systemName,
      cases: drafts.map((d) => {
        const caseId = resolveSaveCaseId(d)
        return {
          ...serializeCaseDraft(d),
          ...(caseId ? { case_id: caseId } : {}),
        }
      }),
    })
    const errCount = (data.errors || []).length
    const okCount = (data.saved || []).length
    const savedRows = (data.saved || []) as Array<Record<string, unknown>>
    const nextKeys = new Set(chatSavedCaseKeys.value)
    const nextMap = { ...chatSavedCaseKeyToId.value }
    for (const row of savedRows) {
      const id = Number(row.id)
      const newKey = caseDraftKey({
        method: String(row.method || 'GET'),
        url: String(row.url || ''),
        title: String(row.title || ''),
        caseRequestHeaders: String(row.caseRequestHeaders ?? row.case_request_headers ?? ''),
        requestParams: String(row.requestParams ?? row.request_params ?? '{}'),
        bodyType: String(row.bodyType ?? row.body_type ?? 'json') as InterfaceCaseDraft['bodyType'],
      })
      nextKeys.add(newKey)
      for (const [k, v] of Object.entries(nextMap)) {
        if (v === id) delete nextMap[k]
      }
      nextMap[newKey] = id
    }
    chatSavedCaseKeys.value = [...nextKeys]
    chatSavedCaseKeyToId.value = nextMap
    await reloadCasesAfterMutation()
    for (const row of savedRows) {
      const item = mapCaseItem({
        ...row,
        project: row.project || projectName,
        module: row.module || systemName,
      })
      const idx = interfaceCases.value.findIndex((c) => c.id === item.id)
      if (idx >= 0) interfaceCases.value[idx] = item
      else interfaceCases.value.unshift(item)
    }
    messages.value = patchMessagesWithSavedCaseIds(messages.value, savedRows)
    rebuildChatSavedCaseState()
    if (errCount && !okCount) {
      error.value = (data.errors || [])[0]?.message || `用例保存失败（${errCount} 条）`
    } else if (errCount) {
      error.value = `部分用例保存失败（${errCount} 条）`
    }
    if (!okCount && !errCount) {
      error.value = '用例保存失败，请稍后重试'
    }
    if (okCount) {
      chatPanelRef.value?.showToast?.(
        errCount ? `已保存 ${okCount} 条，${errCount} 条失败` : `已保存 ${okCount} 条到用例库`,
      )
    }
  } catch (e: unknown) {
    error.value = getErrorMessage(e, '保存用例失败')
  } finally {
    savingCaseKey.value = null
  }
}

const updateCaseDebugStatuses = async (
  items: { id: number; debugStatus: 'passed' | 'failed' }[],
) => {
  if (!items.length) return
  try {
    await http.post('/api/v1/interface-auto/cases/debug-status', { items })
    await reloadCasesAfterMutation()
  } catch (e: unknown) {
    error.value = getErrorMessage(e, '更新调试状态失败')
  }
}

const upsertInterfaceCase = async (payload: Record<string, unknown>, id?: number) => {
  try {
    if (id) {
      await http.put(`/api/v1/interface-auto/cases/${id}`, payload)
    } else {
      await http.post('/api/v1/interface-auto/cases/create', payload)
    }
    await reloadCasesAfterMutation()
  } catch (e: unknown) {
    error.value = getErrorMessage(e, id ? '更新用例失败' : '创建用例失败')
    throw e
  }
}

const deleteInterfaceCase = async (casePk: number) => {
  try {
    await http.delete(`/api/v1/interface-auto/cases/${casePk}/delete`)
    await reloadCasesAfterMutation()
  } catch (e: unknown) {
    error.value = getErrorMessage(e, '删除用例失败')
  }
}

const deleteInterfaceCases = async (casePks: number[]) => {
  if (!casePks.length) return
  let okCount = 0
  let failCount = 0
  for (const id of casePks) {
    try {
      await http.delete(`/api/v1/interface-auto/cases/${id}/delete`)
      okCount += 1
    } catch {
      failCount += 1
    }
  }
  await reloadCasesAfterMutation()
  if (failCount) {
    error.value =
      okCount > 0
        ? `已删除 ${okCount} 条，${failCount} 条删除失败`
        : '批量删除失败'
  } else {
    error.value = ''
    caseManageRef.value?.showToast?.(`已删除 ${okCount} 条用例`)
  }
}

const onProjectScopeRenamed = async () => {
  await Promise.all([
    loadConversations({ silent: true }),
    reloadCasesAfterMutation(),
    loadInterfaceProjectsForCreate(),
  ])
  const cid = activeConversationId.value
  if (cid && mode.value === 'conversation') {
    await openConversation(cid)
  }
}

onMounted(async () => {
  const nav = parseInterfaceNav(route.query)
  const initialLoad =
    nav.mode === 'manage'
      ? loadInterfaceCases({ manage: true, page: 1, page_size: 30 })
      : loadInterfaceCases()
  await Promise.all([loadConversations(), initialLoad, loadInterfaceProjectsForCreate()])
  const hasQuery = Boolean(String(route.query.mode ?? '').trim())
  await applyNav(nav, { skipUrl: hasQuery })
  if (!hasQuery) {
    await syncNavToUrl(nav)
  }
})

watch(
  () => [route.query.mode, route.query.cid, route.query.conversation_id],
  async () => {
    if (skipRouteSync) return
    const nav = parseInterfaceNav(route.query)
    const cur = currentNav()
    if (nav.mode === cur.mode && nav.conversationId === cur.conversationId) return
    await applyNav(nav, { skipUrl: true })
  },
)
</script>

<template>
    <div class="auto-page">
      <CaseManagePane
        v-if="mode === 'manage'"
        ref="caseManageRef"
        mode="manage"
        v-model:case-list-scope="caseListScope"
        :interface-cases="interfaceCases"
        :interface-cases-total="interfaceCasesTotal"
        :manage-module-facets="manageModuleFacets"
        :interface-cases-loading="interfaceCasesLoading"
        :interface-projects-for-create="interfaceProjectsForCreate"
        @reload-cases="reloadManageCases"
        @upsert-case="upsertInterfaceCase"
        @delete-interface-case="deleteInterfaceCase"
        @delete-interface-cases="deleteInterfaceCases"
        @update-debug-statuses="updateCaseDebugStatuses"
      />
      <main v-else-if="mode === 'project'" class="pane-shell">
        <section class="pane-body">
          <ProjectManagePane @scope-renamed="onProjectScopeRenamed" />
        </section>
      </main>
      <main v-else-if="mode === 'params'" class="pane-shell">
        <section class="pane-body">
          <ParamManagePane />
        </section>
      </main>
      <ChatPanel
        v-else
        ref="chatPanelRef"
        v-model:draft="draft"
        v-model:create-project-name="createProjectName"
        v-model:create-module-name="createModuleName"
        v-model:create-case-module-name="createCaseModuleName"
        :interface-projects-for-create="interfaceProjectsForCreate"
        :mode="mode"
        :sending="sending"
        :conversation-loading="conversationLoading"
        :conversation-project-name="conversationScope.projectName"
        :conversation-system-name="conversationScope.systemName"
        :conversation-case-module-name="conversationScope.caseModuleName"
        v-model:case-list-scope="caseListScope"
        :interface-cases="interfaceCases"
        :interface-cases-total="interfaceCasesTotal"
        :manage-module-facets="manageModuleFacets"
        :interface-cases-loading="interfaceCasesLoading"
        :saving-case-key="savingCaseKey"
        :chat-saved-case-keys="chatSavedCaseKeys"
        :chat-saved-case-key-to-id="chatSavedCaseKeyToId"
        :active-edit-case-id="activeEditCaseId"
        :messages="messages"
        :active-conversation-id="activeConversationId"
        :conversations="conversations"
        :error="error"
        :pending-import="pendingImport"
        :has-more-messages="hasMoreMessages"
        :messages-older-loading="messagesOlderLoading"
        :chat-auto-scroll="chatAutoScroll"
        @clear-pending-import="pendingImport = null"
        @load-older-messages="loadOlderMessages"
        @reload-cases="reloadManageCases"
        @submit-create="submitCreateConversation"
        @send="sendMessage"
        @import-file="onImportFile"
        @edit-case="onEditCase"
        @remove-case="removeConversation"
        @save-cases="saveCasesFromChat"
        @upsert-case="upsertInterfaceCase"
        @delete-interface-case="deleteInterfaceCase"
        @delete-interface-cases="deleteInterfaceCases"
        @update-debug-statuses="updateCaseDebugStatuses"
      />
    </div>
</template>

<style scoped>
.auto-page {
  display: flex;
  flex: 1;
  min-height: 0;
  height: 100%;
  max-height: 100%;
  overflow: hidden;
  align-items: stretch;
}
.pane-shell {
  flex: 1;
  display: flex;
  flex-direction: column;
  padding: 20px 28px 28px;
  min-width: 0;
  min-height: 0;
  overflow: hidden;
  background: var(--surface-chat);
}
.pane-body {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-height: 0;
  gap: 12px;
}
</style>
