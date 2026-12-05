<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import type { InterfaceMode, InterfaceTestCaseRow } from '../types'
import {
  createDebugEventFormatter,
  countRunEndTotal,
  filterDebugLogLines,
  formatBatchDebugErrorMessage,
  retagDebugRunProgress,
  streamBatchDebug,
  tagDebugLogsCaseStatus,
  type DebugCaseStatus,
  type DebugLogLine,
  type DebugSseEvent,
} from '../utils/streamDebugRun'
import InlinePicker from './InlinePicker.vue'
import KeyValueEditor from './KeyValueEditor.vue'
import {
  BODY_TYPE_OPTIONS,
  formBodyFromRows,
  newKvRow,
  parseHeadersJson,
  rowsFromFormBody,
  rowsToObject,
  serializeHeadersRows,
  type BodyType,
  type KeyValueRow,
} from '../utils/keyValuePairs'

const props = defineProps<{
  mode?: InterfaceMode
  interfaceCases?: InterfaceTestCaseRow[]
  interfaceCasesTotal?: number
  manageModuleFacets?: string[]
  interfaceCasesLoading?: boolean
  interfaceProjectsForCreate?: { name: string; system_name: string }[]
}>()

const caseListScope = defineModel<'mine' | 'all'>('caseListScope', { default: 'mine' })

const emit = defineEmits<{
  upsertCase: [payload: Record<string, unknown>, id?: number]
  deleteInterfaceCase: [casePk: number]
  deleteInterfaceCases: [casePks: number[]]
  updateDebugStatuses: [items: { id: number; debugStatus: 'passed' | 'failed' }[]]
  reloadCases: [query: Record<string, string | number>]
}>()

const manageHeadScrollRef = ref<HTMLElement | null>(null)
const manageTableScrollRef = ref<HTMLElement | null>(null)

const onManageTableBodyScroll = () => {
  const head = manageHeadScrollRef.value
  const body = manageTableScrollRef.value
  if (head && body) head.scrollLeft = body.scrollLeft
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

/** 用例管理筛选项：项目管理 API + 已加载用例里的项目名 */
const manageFilterProjectNames = computed(() => {
  const names = new Set<string>(uniqueProjectNames.value)
  for (const row of props.interfaceCases || []) {
    const n = (row.project || '').trim()
    if (n) names.add(n)
  }
  return [...names].sort((a, b) => a.localeCompare(b, 'zh-CN'))
})
const onCreatePickerDocumentClick = (e: MouseEvent) => {
  const target = e.target as Node
  if (manageMoreRef.value?.contains(target)) return
  manageMoreOpen.value = false
}

/** 用例管理筛选：从左到右展示，宽度不足时从右侧字段起收入「更多」 */
const MANAGE_FILTER_KEYS = [
  'project',
  'system',
  'moduleName',
  'debugStatus',
  'title',
  'url',
  'caseId',
  'updatedBy',
] as const
type ManageFilterKey = (typeof MANAGE_FILTER_KEYS)[number]
const MANAGE_FILTER_META: Record<ManageFilterKey, { placeholder: string; width: number }> = {
  project: { placeholder: '项目名称', width: 168 },
  system: { placeholder: '系统名称', width: 168 },
  moduleName: { placeholder: '模块名称', width: 168 },
  title: { placeholder: '用例标题', width: 200 },
  url: { placeholder: 'URL', width: 168 },
  caseId: { placeholder: '用例ID', width: 120 },
  debugStatus: { placeholder: '调试状态', width: 148 },
  updatedBy: { placeholder: '操作人', width: 140 },
}
const MANAGE_SEARCH_GAP = 10
const MANAGE_MORE_BTN_WIDTH = 64
const MANAGE_INLINE_ACTIONS_WIDTH = 148

const manageSearchRef = ref<HTMLElement | null>(null)
const manageSearchFiltersRef = ref<HTMLElement | null>(null)
const manageMoreRef = ref<HTMLElement | null>(null)
const manageMoreOpen = ref(false)
const visibleFilterCount = ref(1)

const overflowFilters = computed(() => MANAGE_FILTER_KEYS.slice(visibleFilterCount.value))
const hasOverflowFilters = computed(() => overflowFilters.value.length > 0)

const fitManageFiltersInWidth = (space: number, reserveMore = false) => {
  const actionsReserve = MANAGE_INLINE_ACTIONS_WIDTH + MANAGE_SEARCH_GAP
  const moreReserve = reserveMore ? MANAGE_MORE_BTN_WIDTH + MANAGE_SEARCH_GAP : 0
  let left = Math.max(0, space - moreReserve - actionsReserve)
  let count = 0
  for (const key of MANAGE_FILTER_KEYS) {
    const need = MANAGE_FILTER_META[key].width + MANAGE_SEARCH_GAP
    if (left < need) break
    left -= need
    count += 1
  }
  return count
}

const calcManageSearchLayout = () => {
  const filtersEl = manageSearchFiltersRef.value
  if (!filtersEl) return

  const applyCount = (count: number) => {
    visibleFilterCount.value = count
    if (count >= MANAGE_FILTER_KEYS.length) manageMoreOpen.value = false
  }

  const width = filtersEl.clientWidth
  if (width === lastManageFiltersWidth && visibleFilterCount.value > 0) return
  lastManageFiltersWidth = width
  let count = fitManageFiltersInWidth(width, false)
  if (count < MANAGE_FILTER_KEYS.length) {
    count = fitManageFiltersInWidth(width, true)
  }
  applyCount(count)

  if (count < MANAGE_FILTER_KEYS.length) {
    requestAnimationFrame(() => {
      const el = manageSearchFiltersRef.value
      if (!el) return
      const w = el.clientWidth
      let next = fitManageFiltersInWidth(w, false)
      if (next < MANAGE_FILTER_KEYS.length) next = fitManageFiltersInWidth(w, true)
      if (next !== visibleFilterCount.value) applyCount(next)
    })
  }
}

let manageSearchRo: ResizeObserver | null = null
let lastManageFiltersWidth = 0

const bindManageSearchObserver = () => {
  manageSearchRo?.disconnect()
  manageSearchRo = null
  lastManageFiltersWidth = 0
  const root = manageSearchRef.value
  const filters = manageSearchFiltersRef.value
  if (!root || !filters) return
  manageSearchRo = new ResizeObserver(() => calcManageSearchLayout())
  manageSearchRo.observe(root)
  manageSearchRo.observe(filters)
  calcManageSearchLayout()
}
const manageProject = ref('')
const manageSystem = ref('')
const manageModuleName = ref('')
const manageTitle = ref('')
const manageUrl = ref('')
const manageCaseId = ref('')
const manageDebugStatus = ref('')
const manageUpdatedBy = ref('')
const manageDebugStatusOptions = [
  { value: 'pending', label: '未调试' },
  { value: 'passed', label: '调试成功' },
  { value: 'failed', label: '调试失败' },
] as const
const managePage = ref(1)
const MANAGE_PAGE_SIZE_OPTIONS = [10, 20, 30, 50] as const
const managePageSize = ref(30)
const managePageSizePickerOptions = MANAGE_PAGE_SIZE_OPTIONS.map((n) => String(n))
const managePageSizeStr = computed({
  get: () => String(managePageSize.value),
  set: (v: string) => {
    const n = Number(v)
    if ((MANAGE_PAGE_SIZE_OPTIONS as readonly number[]).includes(n)) managePageSize.value = n
  },
})
const selectedCaseIds = ref<number[]>([])
const showCaseModal = ref(false)
const showBatchDeleteModal = ref(false)
const showSingleDeleteModal = ref(false)
const singleDeleteId = ref<number | null>(null)
const singleDeleteChecked = ref(false)
const modalMode = ref<'create' | 'edit'>('create')
const editingCaseId = ref<number | null>(null)
const toastText = ref('')
let toastTimer: ReturnType<typeof setTimeout> | null = null

const manageFilterSystemNames = computed(() => {
  const pn = manageProject.value.trim()
  if (!pn) return []
  const names = new Set<string>()
  for (const p of createProjectRows.value) {
    if ((p.name || '').trim() !== pn) continue
    const s = (p.system_name || '').trim()
    if (s) names.add(s)
  }
  for (const row of props.interfaceCases || []) {
    if ((row.project || '').trim() !== pn) continue
    const s = (row.module || '').trim()
    if (s) names.add(s)
  }
  return [...names].sort((a, b) => a.localeCompare(b, 'zh-CN'))
})

const manageFilterModuleNames = computed(() => {
  const facets = props.manageModuleFacets || []
  if (facets.length) {
    return [...facets].sort((a, b) => a.localeCompare(b, 'zh-CN'))
  }
  // 兜底：当前页数据中的模块名
  const pn = manageProject.value.trim()
  const sn = manageSystem.value.trim()
  if (!pn || !sn) return []
  const names = new Set<string>()
  for (const row of props.interfaceCases || []) {
    if ((row.project || '').trim() !== pn || (row.module || '').trim() !== sn) continue
    const m = (row.moduleName || '').trim()
    if (m) names.add(m)
  }
  return [...names].sort((a, b) => a.localeCompare(b, 'zh-CN'))
})

watch(manageProject, () => {
  const allowedSys = new Set(manageFilterSystemNames.value)
  if (manageSystem.value.trim() && !allowedSys.has(manageSystem.value.trim())) {
    manageSystem.value = ''
  }
  manageModuleName.value = ''
})

watch(manageSystem, () => {
  const allowedMod = new Set(manageFilterModuleNames.value)
  if (manageModuleName.value.trim() && !allowedMod.has(manageModuleName.value.trim())) {
    manageModuleName.value = ''
  }
})

watch(
  () => props.manageModuleFacets,
  () => {
    const allowedMod = new Set(manageFilterModuleNames.value)
    if (manageModuleName.value.trim() && !allowedMod.has(manageModuleName.value.trim())) {
      manageModuleName.value = ''
    }
  },
)

const defaultForm = (): Omit<InterfaceTestCaseRow, 'id'> => ({
  project: '',
  module: '',
  moduleName: '',
  debugStatus: 'pending',
  title: '',
  url: '',
  method: 'POST',
  bodyType: 'json',
  requestParams: '{}',
  caseRequestHeaders: '{}',
  responseAssert: '{}',
  extractData: '',
  preCase: '',
  preSql: '',
  postSql: '',
  skipped: false,
  waitSeconds: 0,
})
const caseForm = ref<Omit<InterfaceTestCaseRow, 'id'>>(defaultForm())
const caseHeaderRows = ref<KeyValueRow[]>([newKvRow()])
const caseBodyKvRows = ref<KeyValueRow[]>([newKvRow()])
const bodyTypeOptions = [...BODY_TYPE_OPTIONS]

const syncCaseHeaderRowsFromForm = () => {
  const rows = parseHeadersJson(caseForm.value.caseRequestHeaders)
  caseHeaderRows.value = rows.length ? rows : [newKvRow()]
}

const syncCaseBodyRowsFromForm = () => {
  const bt = caseForm.value.bodyType
  if (bt === 'form-urlencoded' || bt === 'form-data') {
    caseBodyKvRows.value = rowsFromFormBody(caseForm.value.requestParams)
  }
}

watch(caseHeaderRows, (rows) => {
  caseForm.value.caseRequestHeaders = serializeHeadersRows(rows)
}, { deep: true })

watch(caseBodyKvRows, (rows) => {
  const bt = caseForm.value.bodyType
  if (bt === 'form-urlencoded' || bt === 'form-data') {
    caseForm.value.requestParams = formBodyFromRows(rows)
  }
}, { deep: true })

watch(
  () => caseForm.value.bodyType,
  (bt, prev) => {
    if (bt === prev) return
    if (bt === 'form-urlencoded' || bt === 'form-data') {
      if (caseForm.value.requestParams.trim() && caseForm.value.requestParams.trim() !== '{}') {
        caseBodyKvRows.value = rowsFromFormBody(caseForm.value.requestParams)
      } else {
        caseBodyKvRows.value = [newKvRow()]
      }
    } else if (bt === 'none') {
      caseForm.value.requestParams = ''
    } else if (bt === 'text' && caseForm.value.requestParams.trim() === '{}') {
      caseForm.value.requestParams = ''
    } else if (bt === 'json' && !caseForm.value.requestParams.trim()) {
      caseForm.value.requestParams = '{}'
    }
  },
)

const caseFormSystemOptions = computed(() => {
  const pn = caseForm.value.project.trim()
  if (!pn) return []
  const names = new Set<string>()
  for (const p of createProjectRows.value) {
    if ((p.name || '').trim() !== pn) continue
    const s = (p.system_name || '').trim()
    if (s) names.add(s)
  }
  return [...names].sort((a, b) => a.localeCompare(b, 'zh-CN'))
})

const methodPickerOptions = ['GET', 'POST', 'PUT', 'PATCH', 'DELETE'] as const
const skippedPickerOptions = [
  { value: 'false', label: '否' },
  { value: 'true', label: '是' },
] as const
const caseFormSkipped = computed({
  get: () => String(caseForm.value.skipped),
  set: (v: string) => {
    caseForm.value.skipped = v === 'true'
  },
})

watch(
  () => caseForm.value.project,
  () => {
    const allowed = new Set(caseFormSystemOptions.value)
    const cur = caseForm.value.module.trim()
    if (cur && !allowed.has(cur)) caseForm.value.module = ''
  },
)

const manageRows = computed(() => props.interfaceCases || [])
const manageTotal = computed(() => Number(props.interfaceCasesTotal ?? manageRows.value.length) || 0)

const savableCasesForMessage = (m: InterfaceMessage) => casesForAssistantMessage(m)

const hasActiveManageFilters = computed(
  () =>
    !!(
      manageProject.value.trim() ||
      manageSystem.value.trim() ||
      manageModuleName.value.trim() ||
      manageTitle.value.trim() ||
      manageUrl.value.trim() ||
      manageCaseId.value.trim() ||
      manageDebugStatus.value.trim() ||
      manageUpdatedBy.value.trim()
    ),
)

const buildManageQuery = (page = managePage.value): Record<string, string | number> => {
  const q: Record<string, string | number> = {
    scope: caseListScope.value,
    page,
    page_size: managePageSize.value,
  }
  if (manageProject.value.trim()) q.project = manageProject.value.trim()
  if (manageSystem.value.trim()) q.system = manageSystem.value.trim()
  if (manageModuleName.value.trim()) q.moduleName = manageModuleName.value.trim()
  if (manageTitle.value.trim()) q.title = manageTitle.value.trim()
  if (manageUrl.value.trim()) q.url = manageUrl.value.trim()
  if (manageCaseId.value.trim()) q.caseId = manageCaseId.value.trim()
  if (manageDebugStatus.value.trim()) q.debugStatus = manageDebugStatus.value.trim()
  if (manageUpdatedBy.value.trim()) q.updatedBy = manageUpdatedBy.value.trim()
  return q
}

const emitReloadCases = (page = managePage.value) => {
  if (props.mode !== 'manage') return
  emit('reloadCases', buildManageQuery(page))
}

/** 服务端已按条件分页，当前页即接口返回 items */
const pagedManageRows = computed(() => manageRows.value)
const totalPages = computed(() => Math.max(1, Math.ceil(manageTotal.value / managePageSize.value)))
const currentManagePage = computed(() => Math.min(managePage.value, totalPages.value))
const isPageAllSelected = computed(
  () => !!pagedManageRows.value.length && pagedManageRows.value.every((row) => selectedCaseIds.value.includes(row.id)),
)
const hasSelectedCases = computed(() => selectedCaseIds.value.length > 0)

watch(hasSelectedCases, () => {
  if (props.mode === 'manage') nextTick(calcManageSearchLayout)
})

watch(managePageSize, () => {
  managePage.value = 1
  emitReloadCases(1)
})

watch(totalPages, (tp) => {
  if (props.mode !== 'manage') return
  if (props.interfaceCasesLoading) return
  if (managePage.value > tp) {
    managePage.value = tp
    emitReloadCases(tp)
  }
})

const manageEmptyKind = computed<'no-data' | 'no-match' | null>(() => {
  if (props.interfaceCasesLoading) return null
  if (pagedManageRows.value.length) return null
  if (manageTotal.value > 0) return null
  return hasActiveManageFilters.value ? 'no-match' : 'no-data'
})

const batchDeleteRows = computed(() => {
  const idSet = new Set(selectedCaseIds.value)
  return manageRows.value.filter((row) => idSet.has(row.id))
})

const singleDeleteRow = computed(() =>
  manageRows.value.find((row) => row.id === singleDeleteId.value) ?? null,
)

/** 文本筛选项变更：仅重置页码，点「查询」再请求 */
const onSearchChange = () => {
  managePage.value = 1
}

/** 下拉筛选项变更：立即请求 */
const onFilterSelectChange = () => {
  managePage.value = 1
  selectedCaseIds.value = []
  emitReloadCases(1)
}

const caseListScopeLabel = computed(() => (caseListScope.value === 'all' ? '全部' : '仅自己'))

const toggleCaseListScope = () => {
  const next: 'mine' | 'all' = caseListScope.value === 'all' ? 'mine' : 'all'
  caseListScope.value = next
  managePage.value = 1
  selectedCaseIds.value = []
  if (props.mode !== 'manage') return
  emit('reloadCases', { ...buildManageQuery(1), scope: next })
}

const submitManageSearch = () => {
  managePage.value = 1
  selectedCaseIds.value = []
  emitReloadCases(1)
}

const resetSearch = () => {
  caseListScope.value = 'mine'
  manageProject.value = ''
  manageSystem.value = ''
  manageModuleName.value = ''
  manageTitle.value = ''
  manageUrl.value = ''
  manageCaseId.value = ''
  manageDebugStatus.value = ''
  manageUpdatedBy.value = ''
  managePage.value = 1
  selectedCaseIds.value = []
  if (props.mode !== 'manage') return
  emit('reloadCases', { ...buildManageQuery(1), scope: 'mine' })
}

const showToast = (text: string) => {
  toastText.value = text
  if (toastTimer) clearTimeout(toastTimer)
  toastTimer = setTimeout(() => {
    toastText.value = ''
  }, 1800)
}

const prevPage = () => {
  const next = Math.max(1, currentManagePage.value - 1)
  if (next === managePage.value) return
  managePage.value = next
  emitReloadCases(next)
}

const nextPage = () => {
  const next = Math.min(totalPages.value, currentManagePage.value + 1)
  if (next === managePage.value) return
  managePage.value = next
  emitReloadCases(next)
}

const confirmDeleteCase = (id: number) => {
  singleDeleteId.value = id
  singleDeleteChecked.value = false
  showSingleDeleteModal.value = true
}

const closeSingleDeleteConfirm = () => {
  showSingleDeleteModal.value = false
  singleDeleteId.value = null
  singleDeleteChecked.value = false
}

const submitSingleDelete = () => {
  if (singleDeleteId.value == null) return
  if (!singleDeleteChecked.value) {
    showToast('请先勾选确认删除')
    return
  }
  const id = singleDeleteId.value
  closeSingleDeleteConfirm()
  emit('deleteInterfaceCase', id)
  selectedCaseIds.value = selectedCaseIds.value.filter((x) => x !== id)
}

const toggleCaseSelection = (id: number, checked: boolean) => {
  const set = new Set(selectedCaseIds.value)
  if (checked) set.add(id)
  else set.delete(id)
  selectedCaseIds.value = [...set]
}

const toggleSelectAllOnPage = (checked: boolean) => {
  const pageIds = pagedManageRows.value.map((x) => x.id)
  const set = new Set(selectedCaseIds.value)
  pageIds.forEach((id) => {
    if (checked) set.add(id)
    else set.delete(id)
  })
  selectedCaseIds.value = [...set]
}

const clearCaseSelection = () => {
  selectedCaseIds.value = []
}

const openBatchDeleteConfirm = () => {
  if (!hasSelectedCases.value) return
  showBatchDeleteModal.value = true
}

const closeBatchDeleteConfirm = () => {
  showBatchDeleteModal.value = false
}

const submitBatchDelete = () => {
  const ids = [...selectedCaseIds.value]
  if (!ids.length) return
  showBatchDeleteModal.value = false
  selectedCaseIds.value = []
  emit('deleteInterfaceCases', ids)
}

const showDebugModal = ref(false)
const debugLogs = ref<DebugLogLine[]>([])
const debugRunning = ref(false)
const debugLogRef = ref<HTMLElement | null>(null)
const debugShowFailedOnly = ref(false)
const debugCompactView = ref(false)
let debugAbort: AbortController | null = null
const debugFormatter = createDebugEventFormatter()

const displayDebugLogs = computed(() =>
  filterDebugLogLines(debugLogs.value, {
    failedOnly: debugShowFailedOnly.value,
    compact: debugCompactView.value,
  }),
)

const toggleDebugFailedOnly = () => {
  debugShowFailedOnly.value = !debugShowFailedOnly.value
}

const toggleDebugCompactView = () => {
  debugCompactView.value = !debugCompactView.value
}

const scrollDebugLog = () => {
  void nextTick(() => {
    requestAnimationFrame(() => {
      requestAnimationFrame(() => {
        const el = debugLogRef.value
        if (!el) return
        el.scrollTop = el.scrollHeight
      })
    })
  })
}

const appendDebugLines = (lines: DebugLogLine | DebugLogLine[] | null) => {
  if (!lines) return
  const arr = Array.isArray(lines) ? lines : [lines]
  debugLogs.value = [...debugLogs.value, ...arr]
  scrollDebugLog()
}

const onDebugEvent = (evt: DebugSseEvent) => {
  appendDebugLines(debugFormatter.format(evt))
  const t = String(evt.type || '').toLowerCase()
  if (t === 'case_start') {
    debugLogs.value = retagDebugRunProgress(debugLogs.value, debugFormatter.getCaseSeq())
    return
  }
  if (t === 'run_end' || t === 'run_done') {
    const total = countRunEndTotal(evt) || debugFormatter.getCaseSeq()
    if (total > 0) {
      debugFormatter.setConfirmedTotal(total)
      debugLogs.value = retagDebugRunProgress(debugLogs.value, total)
    }
    return
  }
  if (t === 'case_skipped') {
    const id = Number(evt.case_id ?? evt.db_id)
    if (id > 0) {
      debugLogs.value = tagDebugLogsCaseStatus(debugLogs.value, id, 'skipped')
    }
    return
  }
  if (t !== 'case_end' && t !== 'case_done' && t !== 'case_error') return
  const id = Number(evt.case_id ?? evt.db_id) || debugFormatter.getCurrentCaseId() || 0
  const st = String(evt.status ?? '').toLowerCase()
  const caseStatus: DebugCaseStatus =
    st === 'passed' ? 'passed' : st === 'skipped' ? 'skipped' : st === 'error' ? 'error' : 'failed'
  if (id > 0) {
    debugLogs.value = tagDebugLogsCaseStatus(debugLogs.value, id, caseStatus)
    if (caseStatus === 'passed' || caseStatus === 'failed') {
      pendingDebugStatusUpdates.value.set(id, caseStatus)
    }
  }
}

const pendingDebugStatusUpdates = ref(new Map<number, 'passed' | 'failed'>())

const closeDebugModal = () => {
  if (debugRunning.value) return
  showDebugModal.value = false
  debugLogs.value = []
  debugShowFailedOnly.value = false
  debugCompactView.value = false
}

const stopDebug = () => {
  debugAbort?.abort()
  debugAbort = null
  debugRunning.value = false
}

const startBatchDebug = async () => {
  const ids = [...selectedCaseIds.value]
  if (!ids.length) return
  debugLogs.value = []
  debugFormatter.reset()
  pendingDebugStatusUpdates.value = new Map()
  debugRunning.value = true
  debugAbort = new AbortController()
  try {
    await streamBatchDebug(ids, onDebugEvent, {
      signal: debugAbort.signal,
    })
    const items = [...pendingDebugStatusUpdates.value.entries()].map(([id, debugStatus]) => ({
      id,
      debugStatus,
    }))
    if (items.length) emit('updateDebugStatuses', items)
  } catch (e: unknown) {
    if (e instanceof DOMException && e.name === 'AbortError') {
      appendDebugLines({ id: Date.now(), level: 'warn', text: '已停止执行' })
    } else {
      const msg = formatBatchDebugErrorMessage(e instanceof Error ? e.message : '批量调试失败')
      appendDebugLines({ id: Date.now(), level: 'error', text: msg })
    }
  } finally {
    debugRunning.value = false
    debugAbort = null
  }
}

const batchDebug = () => {
  if (!hasSelectedCases.value) return
  showDebugModal.value = true
  void startBatchDebug()
}

const showDash = (value: unknown) => {
  if (value === null || value === undefined) return '-'
  if (typeof value === 'string' && !value.trim()) return '-'
  return String(value)
}

const DEBUG_STATUS_LABEL: Record<InterfaceTestCaseRow['debugStatus'], string> = {
  pending: '未调试',
  passed: '调试成功',
  failed: '调试失败',
}

const debugStatusLabel = (status: InterfaceTestCaseRow['debugStatus'] | undefined) =>
  DEBUG_STATUS_LABEL[status || 'pending'] || '未调试'

const debugStatusClass = (status: InterfaceTestCaseRow['debugStatus'] | undefined) => {
  const s = status || 'pending'
  return {
    'debug-status': true,
    'debug-status--pending': s === 'pending',
    'debug-status--passed': s === 'passed',
    'debug-status--failed': s === 'failed',
  }
}

const skippedLabel = (skipped: boolean) => (skipped ? '是' : '否')

const fmtTime = (iso: string | undefined) => {
  if (!iso) return '-'
  try {
    const d = new Date(iso)
    return Number.isNaN(d.getTime()) ? iso : d.toLocaleString('zh-CN', { hour12: false })
  } catch {
    return iso
  }
}

type JsonFieldKey = 'requestParams' | 'responseAssert' | 'preCase' | 'extractData'

const JSON_FIELD_LABELS: Record<JsonFieldKey, string> = {
  requestParams: '请求参数',
  responseAssert: '响应断言',
  preCase: '前置用例',
  extractData: '数据提取',
}

const FIELD_EDITOR_PLACEHOLDERS: Record<JsonFieldKey, string> = {
  requestParams: '请输入请求参数',
  responseAssert: '请输入响应断言',
  preCase: '请输入前置用例',
  extractData: '请输入数据提取',
}

const showFieldEditor = ref(false)
const fieldEditorKey = ref<JsonFieldKey | null>(null)
const fieldEditorRow = ref<InterfaceTestCaseRow | null>(null)
const fieldEditorDraft = ref('')
const fieldEditorError = ref('')

const isEmptyJsonField = (value: unknown) => {
  if (value === null || value === undefined) return true
  const text = typeof value === 'string' ? value.trim() : String(value).trim()
  if (!text || text === '{}' || text === 'null') return true
  try {
    const parsed = JSON.parse(text) as unknown
    return (
      typeof parsed === 'object' &&
      parsed !== null &&
      !Array.isArray(parsed) &&
      Object.keys(parsed as object).length === 0
    )
  } catch {
    return false
  }
}

const hasFieldData = (value: unknown) => !isEmptyJsonField(value)

const fieldEditorTitle = computed(() => {
  const key = fieldEditorKey.value
  if (!key) return ''
  const row = fieldEditorRow.value
  const suffix = row?.id ? ` · 用例ID ${row.id}` : ''
  return `编辑${JSON_FIELD_LABELS[key]}${suffix}`
})

const openFieldEditor = (row: InterfaceTestCaseRow, key: JsonFieldKey) => {
  fieldEditorRow.value = row
  fieldEditorKey.value = key
  fieldEditorDraft.value = (row[key] || '').trim() ? String(row[key]) : ''
  fieldEditorError.value = ''
  showFieldEditor.value = true
}

const closeFieldEditor = () => {
  showFieldEditor.value = false
  fieldEditorRow.value = null
  fieldEditorKey.value = null
  fieldEditorDraft.value = ''
  fieldEditorError.value = ''
}

const formatFieldEditorJson = () => {
  const raw = fieldEditorDraft.value.trim()
  if (!raw) {
    fieldEditorError.value = ''
    return
  }
  try {
    fieldEditorDraft.value = JSON.stringify(JSON.parse(raw), null, 2)
    fieldEditorError.value = ''
  } catch {
    fieldEditorError.value = 'JSON 格式不正确，无法格式化'
  }
}

type CaseFormJsonField = 'requestParams' | 'responseAssert'

const formatCaseFormJson = (key: CaseFormJsonField) => {
  const raw = String(caseForm.value[key] ?? '').trim()
  if (!raw) return
  try {
    caseForm.value[key] = JSON.stringify(JSON.parse(raw), null, 2)
  } catch {
    showToast('JSON 格式不正确，无法格式化')
  }
}

const validateCaseJsonField = (value: string, label: string): string | null => {
  const raw = value.trim()
  if (!raw) return `请填写${label}`
  try {
    JSON.parse(raw)
    return null
  } catch {
    return `${label} 不是合法 JSON`
  }
}

const validateCaseForm = (): string | null => {
  const f = caseForm.value
  if (!f.title.trim()) return '请填写用例标题'
  if (!f.url.trim()) return '请填写 Url'
  if (!f.project.trim()) return '请选择项目名称'
  if (!f.module.trim()) return '请选择系统名称'
  if (!f.method.trim()) return '请选择请求方法'
  const bt = f.bodyType
  if (bt === 'json') {
    const reqErr = validateCaseJsonField(f.requestParams, '请求体')
    if (reqErr) return reqErr
  } else if (bt === 'form-urlencoded' || bt === 'form-data') {
    const obj = rowsToObject(caseBodyKvRows.value)
    if (!Object.keys(obj).length) return '请至少填写一组表单键值对'
  } else if (bt === 'text' && !f.requestParams.trim()) {
    return '请填写 Text 请求体'
  }
  const assertErr = validateCaseJsonField(f.responseAssert, '响应断言')
  if (assertErr) return assertErr
  return null
}

const saveFieldEditor = () => {
  const row = fieldEditorRow.value
  const key = fieldEditorKey.value
  if (!row || !key) return

  const form = {
    project: row.project.trim(),
    module: row.module.trim(),
    moduleName: row.moduleName?.trim() || '',
    title: row.title.trim(),
    url: row.url.trim(),
    method: row.method,
    requestParams: row.requestParams,
    responseAssert: row.responseAssert,
    extractData: row.extractData,
    preCase: row.preCase,
    skipped: row.skipped,
    waitSeconds: Number(row.waitSeconds) || 0,
  }
  form[key] = fieldEditorDraft.value.trim()

  if (!form.project || !form.module || !form.title || !form.url) return

  emit('upsertCase', form, row.id)
  closeFieldEditor()
  showToast(`${JSON_FIELD_LABELS[key]}已保存`)
}

const openCreateModal = () => {
  modalMode.value = 'create'
  editingCaseId.value = null
  caseForm.value = defaultForm()
  syncCaseHeaderRowsFromForm()
  syncCaseBodyRowsFromForm()
  showCaseModal.value = true
}

const COPY_TITLE_SUFFIX = '-复制'

const buildCopyTitle = (title: string) => {
  const base = (title || '').trim()
  const combined = `${base}${COPY_TITLE_SUFFIX}`
  return combined.length <= 256 ? combined : `${base.slice(0, 256 - COPY_TITLE_SUFFIX.length)}${COPY_TITLE_SUFFIX}`
}

const rowToCaseForm = (row: InterfaceTestCaseRow): Omit<InterfaceTestCaseRow, 'id'> => ({
  project: row.project,
  module: row.module,
  moduleName: row.moduleName || '',
  debugStatus: row.debugStatus || 'pending',
  title: row.title,
  url: row.url,
  method: row.method,
  bodyType: row.bodyType || 'json',
  requestParams: row.requestParams,
  caseRequestHeaders: row.caseRequestHeaders || '{}',
  responseAssert: row.responseAssert,
  extractData: row.extractData,
  preCase: row.preCase,
  preSql: row.preSql || '',
  postSql: row.postSql || '',
  skipped: row.skipped,
  waitSeconds: row.waitSeconds,
})

const hydrateCaseForm = (row: InterfaceTestCaseRow) => {
  caseForm.value = rowToCaseForm(row)
  syncCaseHeaderRowsFromForm()
  syncCaseBodyRowsFromForm()
}

const openCopyModal = (row: InterfaceTestCaseRow) => {
  modalMode.value = 'create'
  editingCaseId.value = null
  hydrateCaseForm(row)
  caseForm.value.title = buildCopyTitle(row.title)
  showCaseModal.value = true
}

const openEditModal = (row: InterfaceTestCaseRow) => {
  modalMode.value = 'edit'
  editingCaseId.value = row.id
  hydrateCaseForm(row)
  showCaseModal.value = true
}

const saveCase = () => {
  const err = validateCaseForm()
  if (err) {
    showToast(err)
    return
  }
  const form = {
    project: caseForm.value.project.trim(),
    module: caseForm.value.module.trim(),
    moduleName: caseForm.value.moduleName.trim(),
    title: caseForm.value.title.trim(),
    url: caseForm.value.url.trim(),
    method: caseForm.value.method,
    bodyType: caseForm.value.bodyType,
    requestParams: caseForm.value.requestParams.trim(),
    caseRequestHeaders: caseForm.value.caseRequestHeaders.trim() || '{}',
    responseAssert: caseForm.value.responseAssert.trim(),
    extractData: caseForm.value.extractData.trim(),
    preCase: caseForm.value.preCase.trim(),
    preSql: caseForm.value.preSql.trim(),
    postSql: caseForm.value.postSql.trim(),
    skipped: caseForm.value.skipped,
    waitSeconds: Number(caseForm.value.waitSeconds) || 0,
  }
  emit('upsertCase', form, editingCaseId.value ?? undefined)
  showCaseModal.value = false
  showToast(modalMode.value === 'create' ? '用例已创建' : '用例已更新')
}
const closeCaseModal = () => {
  showCaseModal.value = false
}

onMounted(() => {
  document.addEventListener('click', onCreatePickerDocumentClick)
  managePage.value = 1
  emit('reloadCases', { ...buildManageQuery(1), scope: caseListScope.value })
  nextTick(() => bindManageSearchObserver())
})
onUnmounted(() => {
  document.removeEventListener('click', onCreatePickerDocumentClick)
  manageSearchRo?.disconnect()
})

defineExpose({ showToast })
</script>

<template>
  <main class="content">
      <section class="manage-pane">
        <div
          ref="manageSearchRef"
          class="manage-search"
          :class="{ 'manage-search--batch': hasSelectedCases }"
        >
          <div ref="manageSearchFiltersRef" class="manage-search__filters">
            <div v-show="visibleFilterCount >= 1" class="manage-filter-picker manage-filter-input--project">
              <InlinePicker
                v-model="manageProject"
                variant="compact"
                :options="manageFilterProjectNames"
                clear-label="全部项目"
                placeholder="项目名称"
                empty-hint="暂无项目"
                aria-label="项目名称"
                @change="onFilterSelectChange"
              />
            </div>
            <div v-show="visibleFilterCount >= 2" class="manage-filter-picker manage-filter-input--system">
              <InlinePicker
                v-model="manageSystem"
                variant="compact"
                :options="manageFilterSystemNames"
                :disabled="!manageProject.trim()"
                clear-label="全部系统"
                placeholder="系统名称"
                empty-hint="请先选择项目"
                aria-label="系统名称"
                @change="onFilterSelectChange"
              />
            </div>
            <div v-show="visibleFilterCount >= 3" class="manage-filter-picker manage-filter-input--module-name">
              <InlinePicker
                v-model="manageModuleName"
                variant="compact"
                :options="manageFilterModuleNames"
                :disabled="!manageProject.trim() || !manageSystem.trim()"
                clear-label="全部模块"
                placeholder="模块名称"
                empty-hint="请先选择项目与系统"
                aria-label="模块名称"
                @change="onFilterSelectChange"
              />
            </div>
            <div v-show="visibleFilterCount >= 4" class="manage-filter-picker manage-filter-input--debug-status">
              <InlinePicker
                v-model="manageDebugStatus"
                variant="compact"
                :options="manageDebugStatusOptions"
                clear-label="全部状态"
                placeholder="调试状态"
                empty-hint="暂无选项"
                aria-label="调试状态"
                @change="onFilterSelectChange"
              />
            </div>
            <input
              v-show="visibleFilterCount >= 5"
              v-model="manageTitle"
              class="manage-input manage-filter-input manage-filter-input--title"
              type="text"
              placeholder="用例标题"
              @input="onSearchChange"
            />
            <input
              v-show="visibleFilterCount >= 6"
              v-model="manageUrl"
              class="manage-input manage-filter-input manage-filter-input--url"
              type="text"
              placeholder="URL"
              @input="onSearchChange"
            />
            <input
              v-show="visibleFilterCount >= 7"
              v-model="manageCaseId"
              class="manage-input manage-filter-input manage-filter-input--case-id"
              type="text"
              inputmode="numeric"
              placeholder="用例ID"
              @input="onSearchChange"
            />
            <input
              v-show="visibleFilterCount >= 8"
              v-model="manageUpdatedBy"
              class="manage-input manage-filter-input manage-filter-input--updated-by"
              type="text"
              placeholder="操作人"
              @input="onSearchChange"
            />
            <div v-if="hasOverflowFilters" ref="manageMoreRef" class="manage-search__more">
              <button
                type="button"
                class="ghost-btn manage-search__tool-btn manage-search__more-btn"
                :class="{ 'manage-search__more-trigger--open': manageMoreOpen }"
                @click.stop="manageMoreOpen = !manageMoreOpen"
              >
                更多
              </button>
              <div v-show="manageMoreOpen" class="manage-search__more-panel" role="dialog" @click.stop>
                <label v-if="overflowFilters.includes('updatedBy')" class="manage-search__more-field">
                  <span class="manage-search__more-label">操作人</span>
                  <input
                    v-model="manageUpdatedBy"
                    class="manage-input"
                    type="text"
                    placeholder="操作人"
                    @input="onSearchChange"
                  />
                </label>
                <label v-if="overflowFilters.includes('debugStatus')" class="manage-search__more-field">
                  <span class="manage-search__more-label">调试状态</span>
                  <InlinePicker
                    v-model="manageDebugStatus"
                    variant="compact"
                    :options="manageDebugStatusOptions"
                    clear-label="全部状态"
                    placeholder="调试状态"
                    empty-hint="暂无选项"
                    aria-label="调试状态"
                    @change="onFilterSelectChange"
                  />
                </label>
                <label v-if="overflowFilters.includes('caseId')" class="manage-search__more-field">
                  <span class="manage-search__more-label">用例ID</span>
                  <input
                    v-model="manageCaseId"
                    class="manage-input"
                    type="text"
                    inputmode="numeric"
                    placeholder="用例ID"
                    @input="onSearchChange"
                  />
                </label>
                <label v-if="overflowFilters.includes('url')" class="manage-search__more-field">
                  <span class="manage-search__more-label">URL</span>
                  <input v-model="manageUrl" class="manage-input" type="text" placeholder="URL" @input="onSearchChange" />
                </label>
                <label v-if="overflowFilters.includes('title')" class="manage-search__more-field">
                  <span class="manage-search__more-label">用例标题</span>
                  <input
                    v-model="manageTitle"
                    class="manage-input"
                    type="text"
                    placeholder="用例标题"
                    @input="onSearchChange"
                  />
                </label>
                <label v-if="overflowFilters.includes('moduleName')" class="manage-search__more-field">
                  <span class="manage-search__more-label">模块名称</span>
                  <InlinePicker
                    v-model="manageModuleName"
                    variant="compact"
                    :options="manageFilterModuleNames"
                    :disabled="!manageProject.trim() || !manageSystem.trim()"
                    clear-label="全部模块"
                    placeholder="模块名称"
                    empty-hint="请先选择项目与系统"
                    aria-label="模块名称"
                    @change="onFilterSelectChange"
                  />
                </label>
                <label v-if="overflowFilters.includes('system')" class="manage-search__more-field">
                  <span class="manage-search__more-label">系统名称</span>
                  <InlinePicker
                    v-model="manageSystem"
                    variant="compact"
                    :options="manageFilterSystemNames"
                    :disabled="!manageProject.trim()"
                    clear-label="全部系统"
                    placeholder="系统名称"
                    empty-hint="请先选择项目"
                    aria-label="系统名称"
                    @change="onFilterSelectChange"
                  />
                </label>
                <label v-if="overflowFilters.includes('project')" class="manage-search__more-field">
                  <span class="manage-search__more-label">项目名称</span>
                  <InlinePicker
                    v-model="manageProject"
                    variant="compact"
                    :options="manageFilterProjectNames"
                    clear-label="全部项目"
                    placeholder="项目名称"
                    empty-hint="暂无项目"
                    aria-label="项目名称"
                    @change="onFilterSelectChange"
                  />
                </label>
              </div>
            </div>
            <div class="manage-search__inline-actions">
              <button type="button" class="ghost-btn manage-search__tool-btn" @click="resetSearch">重置</button>
              <button type="button" class="query-btn manage-search__tool-btn" @click="submitManageSearch">查询</button>
            </div>
          </div>
          <div class="manage-search__aside">
            <div class="manage-search__batch-slot" :class="{ 'manage-search__batch-slot--active': hasSelectedCases }">
              <div v-show="hasSelectedCases" class="batch-actions">
                <button type="button" class="ghost-btn batch-btn" @click="clearCaseSelection">取消勾选</button>
                <button type="button" class="ghost-btn batch-btn batch-btn--danger" @click="openBatchDeleteConfirm">
                  批量删除
                </button>
                <button type="button" class="ghost-btn batch-btn" @click="batchDebug">批量调试</button>
              </div>
            </div>
            <button
              type="button"
              class="manage-scope-toggle manage-search__tool-btn"
              :class="{ 'manage-scope-toggle--all': caseListScope === 'all' }"
              :aria-pressed="caseListScope === 'all'"
              :title="caseListScope === 'all' ? '当前显示全部用例，点击切换为仅自己' : '当前仅显示自己的用例，点击切换为全部'"
              @click="toggleCaseListScope"
            >
              <span class="manage-scope-toggle__track" aria-hidden="true">
                <span class="manage-scope-toggle__thumb" />
              </span>
              <span class="manage-scope-toggle__text">{{ caseListScopeLabel }}</span>
            </button>
            <button type="button" class="add-btn manage-search__tool-btn" @click="openCreateModal">新增</button>
          </div>
        </div>
        <div
          class="manage-table-wrap"
          :class="{ 'manage-table-wrap--empty': manageEmptyKind && !interfaceCasesLoading }"
        >
          <div v-if="interfaceCasesLoading" class="manage-table-loading-overlay" role="status" aria-live="polite">
            <div class="case-loading">
              <span class="case-loading-ring" aria-hidden="true" />
              <span class="case-loading-text">正在加载用例…</span>
            </div>
          </div>
          <div
            v-if="manageEmptyKind && !interfaceCasesLoading"
            class="manage-table-empty-overlay"
            aria-live="polite"
          >
            <div class="case-empty-state">
              <div class="case-empty-icon-wrap" aria-hidden="true">
                <svg class="case-empty-icon" viewBox="0 0 64 64" fill="none" xmlns="http://www.w3.org/2000/svg">
                  <path
                    d="M18 14h28l6 8v30H12V22l6-8z"
                    stroke="currentColor"
                    stroke-width="2.2"
                    stroke-linejoin="round"
                    opacity="0.9"
                  />
                  <path d="M12 30h40" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" opacity="0.4" />
                  <path
                    d="M24 38h16M24 44h10"
                    stroke="currentColor"
                    stroke-width="2"
                    stroke-linecap="round"
                    opacity="0.55"
                  />
                  <path
                    d="M28 14V11a2 2 0 012-2h4a2 2 0 012 2v3"
                    stroke="currentColor"
                    stroke-width="2.2"
                    stroke-linecap="round"
                    opacity="0.85"
                  />
                  <circle cx="44" cy="18" r="7" stroke="currentColor" stroke-width="2" opacity="0.5" />
                  <path d="M41 18h6M44 15v6" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" />
                </svg>
              </div>
              <h3 class="case-empty-title">
                {{ manageEmptyKind === 'no-match' ? '未找到匹配的用例' : '暂无用例数据' }}
              </h3>
              <p class="case-empty-desc">
                <template v-if="manageEmptyKind === 'no-match'">
                  当前筛选条件下没有结果，可调整<strong class="case-empty-strong">项目名称</strong>、
                  <strong class="case-empty-strong">用例标题</strong> 等条件后重试。
                </template>
                <template v-else>
                  在对话中生成用例并保存，或点击右上角<strong class="case-empty-strong">新增</strong>手动录入；
                  支持批量调试与断言配置。
                </template>
              </p>
              <button
                v-if="manageEmptyKind === 'no-data'"
                type="button"
                class="query-btn case-empty-cta"
                @click="openCreateModal"
              >
                新增第一条用例
              </button>
              <button
                v-else-if="manageEmptyKind === 'no-match'"
                type="button"
                class="ghost-btn case-empty-cta"
                @click="resetSearch"
              >
                重置筛选
              </button>
            </div>
          </div>
          <div ref="manageHeadScrollRef" class="manage-table-head-track">
            <table class="manage-table manage-table--head" aria-hidden="true">
              <colgroup>
                <col class="w-check" />
                <col class="w-caseid" />
                <col class="w-project" />
                <col class="w-system" />
                <col class="w-module-name" />
                <col class="w-debug-status" />
                <col class="w-title" />
                <col class="w-url" />
                <col class="w-method" />
                <col class="w-params" />
                <col class="w-assert" />
                <col class="w-pre-case" />
                <col class="w-extract" />
                <col class="w-skipped" />
                <col class="w-wait" />
                <col class="w-updater" />
                <col class="w-updated-at" />
                <col class="w-op" />
              </colgroup>
              <thead>
                <tr>
                  <th class="check-col">
                    <input
                      type="checkbox"
                      class="row-check app-checkbox"
                      :checked="isPageAllSelected"
                      @change="toggleSelectAllOnPage(($event.target as HTMLInputElement).checked)"
                    />
                  </th>
                  <th>用例ID</th>
                  <th>项目名称</th>
                  <th>系统名称</th>
                  <th>模块名称</th>
                  <th>调试状态</th>
                  <th>用例标题</th>
                  <th>Url</th>
                  <th>Method</th>
                  <th>请求参数</th>
                  <th>响应断言</th>
                  <th>前置用例</th>
                  <th>数据提取</th>
                  <th>是否跳过</th>
                  <th>等待时长</th>
                  <th>操作人</th>
                  <th>操作时间</th>
                  <th class="op-col">操作</th>
                </tr>
              </thead>
            </table>
          </div>
          <div
            ref="manageTableScrollRef"
            class="manage-table-scroll app-scrollbar"
            :class="{ 'is-empty': manageEmptyKind && !interfaceCasesLoading }"
            @scroll="onManageTableBodyScroll"
          >
            <table class="manage-table manage-table--body">
              <colgroup>
                <col class="w-check" />
                <col class="w-caseid" />
                <col class="w-project" />
                <col class="w-system" />
                <col class="w-module-name" />
                <col class="w-debug-status" />
                <col class="w-title" />
                <col class="w-url" />
                <col class="w-method" />
                <col class="w-params" />
                <col class="w-assert" />
                <col class="w-pre-case" />
                <col class="w-extract" />
                <col class="w-skipped" />
                <col class="w-wait" />
                <col class="w-updater" />
                <col class="w-updated-at" />
                <col class="w-op" />
              </colgroup>
              <tbody>
                  <template v-if="!interfaceCasesLoading">
                    <tr v-for="row in pagedManageRows" :key="row.id">
                    <td class="check-col">
                      <input
                        type="checkbox"
                        class="row-check app-checkbox"
                        :checked="selectedCaseIds.includes(row.id)"
                        @change="toggleCaseSelection(row.id, ($event.target as HTMLInputElement).checked)"
                      />
                    </td>
                    <td :title="String(row.id)">{{ row.id }}</td>
                    <td :title="showDash(row.project)">{{ showDash(row.project) }}</td>
                    <td :title="showDash(row.module)">{{ showDash(row.module) }}</td>
                    <td :title="showDash(row.moduleName)">{{ showDash(row.moduleName) }}</td>
                    <td>
                      <span :class="debugStatusClass(row.debugStatus)">{{ debugStatusLabel(row.debugStatus) }}</span>
                    </td>
                    <td :title="showDash(row.title)">{{ showDash(row.title) }}</td>
                    <td :title="showDash(row.url)">{{ showDash(row.url) }}</td>
                    <td :title="showDash(row.method)">{{ showDash(row.method) }}</td>
                    <td class="json-field-col">
                      <button
                        v-if="hasFieldData(row.requestParams)"
                        type="button"
                        class="cell-link"
                        @click="openFieldEditor(row, 'requestParams')"
                      >
                        查看
                      </button>
                      <span v-else>-</span>
                    </td>
                    <td class="json-field-col">
                      <button
                        v-if="hasFieldData(row.responseAssert)"
                        type="button"
                        class="cell-link"
                        @click="openFieldEditor(row, 'responseAssert')"
                      >
                        查看
                      </button>
                      <span v-else>-</span>
                    </td>
                    <td :title="showDash(row.preCase)">{{ showDash(row.preCase) }}</td>
                    <td class="json-field-col">
                      <button
                        v-if="hasFieldData(row.extractData)"
                        type="button"
                        class="cell-link"
                        @click="openFieldEditor(row, 'extractData')"
                      >
                        查看
                      </button>
                      <span v-else>-</span>
                    </td>
                    <td :title="skippedLabel(row.skipped)">{{ skippedLabel(row.skipped) }}</td>
                    <td :title="String(row.waitSeconds ?? 0)">{{ row.waitSeconds ?? 0 }}</td>
                    <td :title="showDash(row.updatedBy)">{{ showDash(row.updatedBy) }}</td>
                    <td :title="fmtTime(row.updatedAt)">{{ fmtTime(row.updatedAt) }}</td>
                    <td class="op-col">
                      <div class="op-col-actions">
                        <button type="button" class="table-action" @click="openCopyModal(row)">复制</button>
                        <button type="button" class="table-action" @click="openEditModal(row)">编辑</button>
                        <button type="button" class="table-action table-action--danger" @click="confirmDeleteCase(row.id)">删除</button>
                      </div>
                    </td>
                    </tr>
                  </template>
              </tbody>
            </table>
          </div>
        </div>
        <div class="manage-pagination">
          <span>{{ interfaceCasesLoading ? '加载中…' : `共 ${manageTotal} 条` }}</span>
          <span class="manage-page-size-group">
            每页
            <InlinePicker
              v-model="managePageSizeStr"
              variant="inline"
              placement="top"
              :options="managePageSizePickerOptions"
              aria-label="每页条数"
            />
            条
          </span>
          <button type="button" class="page-btn" :disabled="currentManagePage <= 1" @click="prevPage">上一页</button>
          <span>第 {{ currentManagePage }} / {{ totalPages }} 页</span>
          <button type="button" class="page-btn" :disabled="currentManagePage >= totalPages" @click="nextPage">下一页</button>
        </div>

        <div v-if="showFieldEditor" class="case-modal-mask" @click.self="closeFieldEditor">
          <div class="case-modal field-editor-modal app-scrollbar">
            <div class="case-modal-header">
              <div class="case-modal-title">{{ fieldEditorTitle }}</div>
              <button type="button" class="case-modal-close" aria-label="关闭弹窗" @click="closeFieldEditor">×</button>
            </div>
            <textarea
              v-model="fieldEditorDraft"
              class="modal-input field-editor-textarea app-scrollbar"
              rows="14"
              spellcheck="false"
              :placeholder="fieldEditorKey ? FIELD_EDITOR_PLACEHOLDERS[fieldEditorKey] : ''"
            />
            <p v-if="fieldEditorError" class="field-editor-error">{{ fieldEditorError }}</p>
            <div class="case-modal-actions field-editor-actions">
              <button type="button" class="ghost-btn" @click="formatFieldEditorJson">格式化</button>
              <button type="button" class="ghost-btn" @click="closeFieldEditor">取消</button>
              <button type="button" class="query-btn" @click="saveFieldEditor">保存</button>
            </div>
          </div>
        </div>

        <div v-if="showBatchDeleteModal" class="case-modal-mask" @click.self="closeBatchDeleteConfirm">
          <div class="case-modal batch-modal batch-delete-modal" role="dialog" aria-modal="true">
            <div class="case-modal-header">
              <div class="case-modal-title">批量删除确认</div>
              <button type="button" class="case-modal-close" aria-label="关闭弹窗" @click="closeBatchDeleteConfirm">×</button>
            </div>
            <p class="batch-delete-modal__warn">
              即将删除 <strong>{{ batchDeleteRows.length }}</strong> 条用例，删除后不可恢复，请再次确认。
            </p>
            <ul v-if="batchDeleteRows.length" class="batch-delete-modal__list app-scrollbar">
              <li v-for="row in batchDeleteRows" :key="row.id">
                <code>{{ row.id }}</code>
                <span>{{ row.title }}</span>
              </li>
            </ul>
            <div class="case-modal-actions">
              <button type="button" class="ghost-btn" @click="closeBatchDeleteConfirm">取消</button>
              <button type="button" class="danger-btn" @click="submitBatchDelete">确认删除</button>
            </div>
          </div>
        </div>

        <div v-if="showSingleDeleteModal" class="case-modal-mask" @click.self="closeSingleDeleteConfirm">
          <div class="case-modal batch-modal batch-delete-modal" role="dialog" aria-modal="true">
            <div class="case-modal-header">
              <div class="case-modal-title">删除用例确认</div>
              <button type="button" class="case-modal-close" aria-label="关闭弹窗" @click="closeSingleDeleteConfirm">×</button>
            </div>
            <p class="batch-delete-modal__warn">即将删除以下用例，删除后不可恢复。</p>
            <ul v-if="singleDeleteRow" class="batch-delete-modal__list app-scrollbar">
              <li>
                <code>{{ singleDeleteRow.id }}</code>
                <span>{{ singleDeleteRow.title }}</span>
              </li>
            </ul>
            <label class="delete-confirm-check">
              <input v-model="singleDeleteChecked" type="checkbox" class="app-checkbox" />
              <span>我已知晓该用例将被永久删除</span>
            </label>
            <div class="case-modal-actions">
              <button type="button" class="ghost-btn" @click="closeSingleDeleteConfirm">取消</button>
              <button
                type="button"
                class="danger-btn"
                @click="submitSingleDelete"
              >
                确认删除
              </button>
            </div>
          </div>
        </div>

        <div
          v-if="showDebugModal"
          class="case-modal-mask case-modal-mask--debug"
          @click.self="!debugRunning && closeDebugModal()"
        >
          <div class="case-modal debug-modal" role="dialog" aria-modal="true" aria-labelledby="debug-modal-title">
            <div class="case-modal-header">
              <div id="debug-modal-title" class="case-modal-title">批量调试</div>
              <button
                type="button"
                class="case-modal-close"
                aria-label="关闭弹窗"
                :disabled="debugRunning"
                @click="closeDebugModal"
              >
                ×
              </button>
            </div>
            <div ref="debugLogRef" class="debug-log app-scrollbar" role="log" aria-live="polite">
              <p v-if="!displayDebugLogs.length && debugRunning" class="debug-log__empty">连接执行引擎…</p>
              <p
                v-else-if="!displayDebugLogs.length && debugLogs.length"
                class="debug-log__empty"
              >
                当前筛选条件下无匹配日志
              </p>
              <p
                v-for="line in displayDebugLogs"
                :key="line.id"
                class="debug-log__line"
                :class="`debug-log__line--${line.level}`"
              >
                {{ line.text }}
              </p>
            </div>
            <div class="case-modal-actions case-modal-actions--debug">
              <button v-if="debugRunning" type="button" class="danger-btn" @click="stopDebug">停止</button>
              <span class="case-modal-actions__grow" aria-hidden="true" />
              <button
                type="button"
                class="ghost-btn"
                @click="toggleDebugFailedOnly"
              >
                {{ debugShowFailedOnly ? '显示全部用例' : '显示失败用例' }}
              </button>
              <button
                type="button"
                class="ghost-btn"
                @click="toggleDebugCompactView"
              >
                {{ debugCompactView ? '完整显示' : '精简显示' }}
              </button>
              <button type="button" class="ghost-btn" :disabled="debugRunning" @click="closeDebugModal">关闭</button>
              <button
                v-if="!debugRunning"
                type="button"
                class="query-btn"
                :disabled="!selectedCaseIds.length"
                @click="startBatchDebug"
              >
                重新执行
              </button>
            </div>
          </div>
        </div>

        <div v-if="showCaseModal" class="case-modal-mask">
          <div class="case-modal case-modal--form" role="dialog" aria-modal="true">
            <div class="case-modal-header">
              <div class="case-modal-title">{{ modalMode === 'create' ? '新增用例' : '编辑用例' }}</div>
              <button type="button" class="case-modal-close" aria-label="关闭弹窗" @click="closeCaseModal">×</button>
            </div>

            <div class="case-modal__body app-scrollbar">
              <section class="case-form-section">
                <h3 class="case-form-section__title">基础信息</h3>
                <div class="case-form-section__stack">
                <div class="case-form-section__grid case-form-section__grid--pair">
                  <label class="modal-label modal-label--full">
                    <span>用例标题 <abbr class="case-req" title="必填">*</abbr></span>
                    <input
                      v-model="caseForm.title"
                      class="modal-input"
                      type="text"
                      placeholder="请输入用例标题"
                    />
                  </label>
                  <label class="modal-label">
                    <span>Url <abbr class="case-req" title="必填">*</abbr></span>
                    <input v-model="caseForm.url" class="modal-input" type="text" placeholder="请输入Url" />
                  </label>
                  <label class="modal-label">
                    <span>项目名称 <abbr class="case-req" title="必填">*</abbr></span>
                    <InlinePicker
                      v-model="caseForm.project"
                      variant="compact"
                      :options="uniqueProjectNames"
                      :disabled="!uniqueProjectNames.length"
                      placeholder="请选择项目名称"
                      empty-hint="暂无项目，请先在项目管理中创建"
                      aria-label="项目名称"
                    />
                  </label>
                  <label class="modal-label">
                    <span>系统名称 <abbr class="case-req" title="必填">*</abbr></span>
                    <InlinePicker
                      v-model="caseForm.module"
                      variant="compact"
                      :options="caseFormSystemOptions"
                      :disabled="!caseForm.project.trim() || !caseFormSystemOptions.length"
                      placeholder="请选择系统名称"
                      empty-hint="请先选择项目名称"
                      aria-label="系统名称"
                    />
                  </label>
                  <label class="modal-label">
                    <span>模块名称</span>
                    <input
                      v-model="caseForm.moduleName"
                      class="modal-input"
                      type="text"
                      maxlength="128"
                      placeholder="请输入模块名称"
                    />
                  </label>
                </div>
                </div>
              </section>

              <section class="case-form-section">
                <h3 class="case-form-section__title">请求配置</h3>
                <div class="case-form-section__stack">
                  <div class="case-form-subfield">
                    <span class="case-form-subfield__label">请求头</span>
                    <p class="case-form-hint">同名请求头（忽略大小写）覆盖项目公共头；用例里的 Content-Type 会按该类型编码请求体。</p>
                    <KeyValueEditor
                      v-model="caseHeaderRows"
                      :show-title="false"
                      variant="panel"
                      key-column-label="参数名"
                      value-column-label="参数值"
                      add-label="添加参数"
                    />
                  </div>

                  <div class="case-form-subfield">
                    <div class="case-form-subfield__head">
                      <span class="case-form-subfield__label">
                        请求体
                        <abbr
                          v-if="caseForm.bodyType !== 'none'"
                          class="case-req"
                          title="必填"
                        >*</abbr>
                      </span>
                      <div class="case-form-method">
                        <span class="case-form-method__label">
                          请求方法
                          <abbr class="case-req" title="必填">*</abbr>
                        </span>
                        <InlinePicker
                          v-model="caseForm.method"
                          class="case-form-method__picker"
                          variant="compact"
                          :options="[...methodPickerOptions]"
                          placeholder="请选择"
                          aria-label="请求方法"
                        />
                      </div>
                    </div>
                    <div class="body-type-tabs" role="tablist" aria-label="请求体类型">
                      <button
                        v-for="opt in bodyTypeOptions"
                        :key="opt.value"
                        type="button"
                        class="body-type-tab"
                        :class="{ 'body-type-tab--active': caseForm.bodyType === opt.value }"
                        @click="caseForm.bodyType = opt.value as BodyType"
                      >
                        {{ opt.label }}
                      </button>
                    </div>

                    <label
                      v-if="caseForm.bodyType === 'json'"
                      class="modal-label case-form-body case-form-body--nested"
                    >
                      <div class="code-area-wrap">
                        <button
                          type="button"
                          class="code-area-format-btn"
                          @click="formatCaseFormJson('requestParams')"
                        >
                          格式化
                        </button>
                        <textarea
                          v-model="caseForm.requestParams"
                          class="modal-input modal-code-area modal-code-area--float-btn app-scrollbar"
                          spellcheck="false"
                          placeholder="请输入请求体"
                        />
                      </div>
                    </label>

                    <KeyValueEditor
                      v-else-if="caseForm.bodyType === 'form-urlencoded' || caseForm.bodyType === 'form-data'"
                      v-model="caseBodyKvRows"
                      :show-title="false"
                      variant="panel"
                      key-column-label="参数名"
                      value-column-label="参数值"
                      add-label="添加参数"
                    />

                    <label
                      v-else-if="caseForm.bodyType === 'text'"
                      class="modal-label case-form-body case-form-body--nested"
                    >
                      <textarea
                        v-model="caseForm.requestParams"
                        class="modal-input modal-code-area app-scrollbar"
                        spellcheck="false"
                        placeholder="请输入 Text 请求体"
                      />
                    </label>

                    <p v-else class="case-form-hint case-form-hint--nested">当前类型为 none，不发送请求体。</p>
                  </div>
                </div>
              </section>

              <section class="case-form-section">
                <h3 class="case-form-section__title">断言与数据</h3>
                <div class="case-form-section__grid case-form-section__grid--pair case-form-assert-row">
                  <label class="modal-label case-form-assert-main">
                    <span>响应断言 <abbr class="case-req" title="必填">*</abbr></span>
                    <div class="code-area-wrap code-area-wrap--grow">
                      <button
                        type="button"
                        class="code-area-format-btn"
                        @click="formatCaseFormJson('responseAssert')"
                      >
                        格式化
                      </button>
                      <textarea
                        v-model="caseForm.responseAssert"
                        class="modal-input modal-code-area modal-code-area--assert modal-code-area--float-btn app-scrollbar"
                        spellcheck="false"
                        placeholder="请输入响应断言"
                      />
                    </div>
                  </label>
                  <div class="case-form-side-stack">
                    <label class="modal-label">
                      <span>前置用例</span>
                      <textarea
                        v-model="caseForm.preCase"
                        class="modal-input modal-code-area modal-code-area--precase-compact app-scrollbar"
                        spellcheck="false"
                        placeholder="请输入前置用例"
                      />
                    </label>
                    <label class="modal-label modal-label--grow">
                      <span>数据提取</span>
                      <textarea
                        v-model="caseForm.extractData"
                        class="modal-input modal-code-area modal-code-area--extract-grow app-scrollbar"
                        spellcheck="false"
                        placeholder="请输入数据提取"
                      />
                    </label>
                  </div>
                </div>
              </section>

              <section class="case-form-section">
                <h3 class="case-form-section__title">扩展配置</h3>
                <div class="case-form-section__grid case-form-section__grid--pair">
                  <label class="modal-label">
                    <span>前置 SQL</span>
                    <textarea
                      v-model="caseForm.preSql"
                      class="modal-input modal-code-area modal-code-area--xs app-scrollbar"
                      spellcheck="false"
                      placeholder="示例：SELECT * FROM 库名.表名 WHERE id = 1"
                    />
                  </label>
                  <label class="modal-label">
                    <span>后置 SQL</span>
                    <textarea
                      v-model="caseForm.postSql"
                      class="modal-input modal-code-area modal-code-area--xs app-scrollbar"
                      spellcheck="false"
                      placeholder="示例：UPDATE 库名.表名 SET status = 1 WHERE id = 1"
                    />
                  </label>
                </div>
                <div class="case-form-section__grid case-form-section__grid--meta case-form-section__grid--meta--quad">
                  <label class="modal-label">
                    <span>是否跳过</span>
                    <InlinePicker
                      v-model="caseFormSkipped"
                      variant="compact"
                      :options="[...skippedPickerOptions]"
                      placeholder="请选择是否跳过"
                      aria-label="是否跳过"
                    />
                  </label>
                  <label class="modal-label">
                    <span>等待时长(s)</span>
                    <input
                      v-model.number="caseForm.waitSeconds"
                      class="modal-input"
                      type="number"
                      min="0"
                      placeholder="请输入等待时长"
                    />
                  </label>
                </div>
              </section>
            </div>

            <div class="case-modal-actions case-modal-actions--sticky">
              <button type="button" class="ghost-btn" @click="closeCaseModal">取消</button>
              <button type="button" class="query-btn" @click="saveCase">保存</button>
            </div>
          </div>
        </div>
      </section>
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
  border-color: var(--border-bubble-stream);
  box-shadow: var(--shadow-bubble-stream);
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
  padding: 14px 16px 12px;
  border-radius: 20px;
  border: 1px solid var(--border-composer-dock);
  background: var(--surface-composer-dock);
  box-shadow: var(--shadow-composer-dock);
  backdrop-filter: blur(12px);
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
