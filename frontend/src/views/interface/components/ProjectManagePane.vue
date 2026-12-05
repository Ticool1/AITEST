<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import http from '../../../api/http'
import InlinePicker from './InlinePicker.vue'
import KeyValueEditor from './KeyValueEditor.vue'
import { newKvRow, parseHeadersJson, serializeHeadersRows, type KeyValueRow } from '../utils/keyValuePairs'
import { clearUserDisplay } from '../../../utils/userDisplay'

const router = useRouter()

const emit = defineEmits<{
  scopeRenamed: []
}>()

/** 与 InterfaceAutoView 的 getErrorMessage 对齐：DRF 常用 detail，业务错误常用 message */
function apiErrMsg(e: unknown, fallback: string): string {
  const err = e as {
    message?: string
    response?: { status?: number; data?: { message?: string; detail?: unknown } | string }
  }
  const res = err.response
  if (res?.status === 401) {
    localStorage.removeItem('token')
    clearUserDisplay()
    setTimeout(() => router.push('/login'), 300)
    return '登录已失效或未登录，即将跳转到登录页'
  }
  if (!res) {
    if (err.message?.includes('Network Error')) return '网络错误：请确认后端已启动且 .env 中 VITE_API_BASE_URL 正确'
    return err.message || fallback
  }
  const raw = res.data
  if (typeof raw === 'string' && raw.trim()) {
    const t = raw.trim()
    if (t.includes('<!DOCTYPE') || t.toLowerCase().includes('<html')) {
      if (res.status === 404) return '接口不存在 (404)：请确认后端已部署含「项目管理」接口的版本。'
      return '服务器返回了网页而非 JSON，请检查 VITE_API_BASE_URL 是否指向 Django 后端。'
    }
    return t.slice(0, 400)
  }
  const data = raw && typeof raw === 'object' ? (raw as { message?: string; detail?: unknown }) : {}
  const d = data.detail
  if (typeof d === 'string' && d.trim()) return d
  if (Array.isArray(d)) {
    const s = d
      .map((x) => (typeof x === 'string' ? x : x && typeof x === 'object' && 'message' in x ? String((x as { message: unknown }).message) : JSON.stringify(x)))
      .join('; ')
    if (s) return s
  }
  return data.message || fallback
}

export type InterfaceProjectRow = {
  id: number
  name: string
  system_name: string
  status: string
  status_display: string
  domain: string
  auth_type: string
  auth_config: string
  auth_step_count?: number
  token_login_url: string
  token_login_method: string
  token_login_params: string
  token_extract_jsonpath: string
  request_headers: string
  db_config: Record<string, unknown>
  db_configured?: boolean
  case_count: number
  functional_case_count?: number
  perf_script_count?: number
  updated_by_username: string
  updated_at: string
}

type LoginStepForm = {
  name: string
  url: string
  method: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'
  body_type: 'none' | 'json' | 'form-urlencoded' | 'form-data' | 'text'
  params: string
  extract_json: string
}

const loading = ref(true)
const saving = ref(false)
const items = ref<InterfaceProjectRow[]>([])
const keyword = ref('')
const statusFilter = ref('')
const projHeadScrollRef = ref<HTMLElement | null>(null)
const projBodyScrollRef = ref<HTMLElement | null>(null)

const onProjTableBodyScroll = () => {
  const head = projHeadScrollRef.value
  const body = projBodyScrollRef.value
  if (head && body) head.scrollLeft = body.scrollLeft
}

type ToastKind = 'success' | 'error' | 'neutral'

const toastText = ref('')
const toastKind = ref<ToastKind>('neutral')
let toastTimer: ReturnType<typeof setTimeout> | null = null
const showToast = (text: string, kind: ToastKind = 'neutral') => {
  toastText.value = text
  toastKind.value = kind
  if (toastTimer) clearTimeout(toastTimer)
  toastTimer = setTimeout(() => {
    toastText.value = ''
    toastTimer = null
  }, 2000)
}

const statusFilterOptions = [
  { value: '', label: '全部状态' },
  { value: 'active', label: '启用' },
  { value: 'inactive', label: '停用' },
] as const
const statusFilterPickerOptions = statusFilterOptions.map((o) => ({ value: o.value, label: o.label }))

const showModal = ref(false)
const modalMode = ref<'create' | 'edit'>('create')
const editingId = ref<number | null>(null)
/** 编辑弹窗打开时的项目/系统名，用于判断是否需要触发全站范围同步刷新 */
const editScopeSnapshot = ref<{ name: string; system_name: string } | null>(null)
const form = ref({
  name: '',
  system_name: '',
  status: 'active' as 'active' | 'inactive',
  domain: '',
})

const showTokenModal = ref(false)
const showHeadersModal = ref(false)
const showDbModal = ref(false)
const subSaving = ref(false)
const subProjectId = ref<number | null>(null)
const tokenForm = ref({
  auth_type: 'json_token' as 'none' | 'json_token' | 'wms_sso',
  auth_config: '',
  token_login_url: '',
  token_login_method: 'POST' as 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE',
  token_login_params: '',
  token_extract_jsonpath: '',
})
const headersForm = ref({ request_headers: '' })
const projectHeaderRows = ref<KeyValueRow[]>([])
/** 打开弹窗时数据库是否已有已保存的请求头（未保存前不可「查看实际请求头」） */
const headersSavedOnServer = ref(false)
const headersPreviewLoading = ref(false)
const headersPreviewError = ref('')
const headersPreviewJson = ref('')

const headersPreviewEnabled = computed(() => headersSavedOnServer.value && !headersPreviewLoading.value)

const dbForm = ref({
  name: '',
  host: '',
  port: '3306',
  user: '',
  password: '',
})
const dbHasSavedPassword = ref(false)
const dbTesting = ref(false)

const showDeleteModal = ref(false)
const deleteTarget = ref<InterfaceProjectRow | null>(null)
const deleteSubmitting = ref(false)

const AUTH_TYPES = [
  { value: 'json_token', label: 'JSON Token' },
  { value: 'wms_sso', label: 'WMS SSO（验证码，走执行引擎）' },
  { value: 'none', label: '无自动鉴权' },
] as const

const authTypePickerOptions = AUTH_TYPES.map((t) => ({ value: t.value, label: t.label }))

const normalizeAuthType = (raw: string): (typeof tokenForm.value)['auth_type'] => {
  const t = (raw || '').trim().toLowerCase()
  if (t === 'auto' || !t) return 'json_token'
  if (t === 'none' || t === 'json_token' || t === 'wms_sso') return t
  return 'json_token'
}

const TOKEN_METHODS = ['GET', 'POST', 'PUT', 'PATCH', 'DELETE'] as const
const BODY_TYPES = [
  { value: 'json', label: 'JSON' },
  { value: 'none', label: 'none（无 body）' },
  { value: 'form-urlencoded', label: 'form-urlencoded' },
  { value: 'text', label: 'text' },
] as const
const bodyTypePickerOptions = BODY_TYPES.map((t) => ({ value: t.value, label: t.label }))

const MAX_LOGIN_STEPS = 5

const multiStepEnabled = ref(false)
const loginSteps = ref<LoginStepForm[]>([])
const outputTokenVar = ref('token')

const newLoginStep = (): LoginStepForm => ({
  name: '',
  url: '',
  method: 'POST',
  body_type: 'json',
  params: '',
  extract_json: '',
})

const parseExtractJson = (raw: unknown): string => {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return ''
  try {
    return JSON.stringify(raw, null, 2)
  } catch {
    return ''
  }
}

const loadLoginFlowFromRow = (row: InterfaceProjectRow) => {
  outputTokenVar.value = 'token'
  multiStepEnabled.value = false
  loginSteps.value = []

  let flowSteps: LoginStepForm[] | null = null
  try {
    const cfg = row.auth_config?.trim() ? JSON.parse(row.auth_config) : {}
    const flow = cfg?.login_flow
    if (flow && Array.isArray(flow.steps) && flow.steps.length > 0) {
      outputTokenVar.value = String(flow.output?.token || 'token').trim() || 'token'
      flowSteps = flow.steps.map((s: Record<string, unknown>, i: number) => ({
        name: String(s.name || `步骤${i + 1}`),
        url: String(s.url || ''),
        method: normMethod(String(s.method || 'POST')),
        body_type: (String(s.body_type || s.bodyType || 'json').toLowerCase() as LoginStepForm['body_type']) || 'json',
        params:
          s.params && typeof s.params === 'object'
            ? JSON.stringify(s.params, null, 2)
            : String(s.params || ''),
        extract_json: parseExtractJson(s.extract),
      }))
      loginSteps.value = flowSteps
      const s0 = flowSteps[0]
      tokenForm.value.token_login_url = s0.url
      tokenForm.value.token_login_method = s0.method
      tokenForm.value.token_login_params = s0.method === 'GET' ? '' : s0.params
      if (flowSteps.length > 1 || (row.auth_step_count ?? 0) > 1) {
        multiStepEnabled.value = true
      }
      return
    }
  } catch {
    /* 忽略解析错误，回退 legacy */
  }

  const method = normMethod(row.token_login_method)
  loginSteps.value = [
    {
      name: '登录',
      url: row.token_login_url || '',
      method,
      body_type: method === 'GET' ? 'none' : 'json',
      params: method === 'GET' ? '' : row.token_login_params || '',
      extract_json: row.token_extract_jsonpath
        ? JSON.stringify({ token: row.token_extract_jsonpath.replace(/^\$\.?/, '') }, null, 2)
        : '',
    },
  ]
}

const addLoginStep = () => {
  if (loginSteps.value.length >= MAX_LOGIN_STEPS) {
    showToast(`登录步骤最多 ${MAX_LOGIN_STEPS} 步`)
    return
  }
  loginSteps.value.push(newLoginStep())
}

const removeLoginStep = (index: number) => {
  if (loginSteps.value.length <= 1) {
    showToast('至少保留 1 个步骤')
    return
  }
  loginSteps.value.splice(index, 1)
}

const moveLoginStep = (index: number, delta: number) => {
  const next = index + delta
  if (next < 0 || next >= loginSteps.value.length) return
  const arr = [...loginSteps.value]
  const tmp = arr[index]
  arr[index] = arr[next]
  arr[next] = tmp
  loginSteps.value = arr
}

const buildLoginStepsPayload = (): Record<string, unknown>[] => {
  return loginSteps.value.map((step, i) => {
    let params: unknown = {}
    const paramsText = step.params.trim()
    if (paramsText) {
      params = JSON.parse(paramsText)
    }
    let extract: Record<string, string> = {}
    const extractText = step.extract_json.trim()
    if (extractText) {
      const parsed = JSON.parse(extractText)
      if (typeof parsed !== 'object' || parsed === null || Array.isArray(parsed)) {
        throw new Error(`步骤 ${i + 1} extract 须为 JSON 对象`)
      }
      extract = Object.fromEntries(
        Object.entries(parsed).map(([k, v]) => [k, String(v ?? '').replace(/^\$\.?/, '')]),
      )
    }
    const bodyType = step.method === 'GET' ? 'none' : step.body_type
    return {
      name: step.name.trim() || `步骤${i + 1}`,
      url: step.url.trim(),
      method: step.method,
      body_type: bodyType,
      params,
      extract,
    }
  })
}

const syncSingleStepToLoginStep = () => {
  if (loginSteps.value.length === 0) loginSteps.value = [newLoginStep()]
  const step = loginSteps.value[0]
  step.url = tokenForm.value.token_login_url
  step.method = tokenForm.value.token_login_method
  step.body_type = step.method === 'GET' ? 'none' : 'json'
  step.params = step.method === 'GET' ? '' : tokenForm.value.token_login_params
}

const authStepLabel = (row: InterfaceProjectRow) => {
  const n = row.auth_step_count ?? (row.token_login_url ? 1 : 0)
  if (n > 1) return `${n} 步`
  return ''
}

const headersJsonPlaceholder =
  '示例：\n{\n  "authorization": "Bearer {{access_token}}",\n  "merchant-id": "Mxxx"\n}\n占位符支持登录 extract 中的变量名（如 {{access_token}}、{{code}}），也兼容 {{token}} / {{cookie}}。未配置 Content-Type 时，探针与批量调试会默认使用 application/json。Bearer 与占位符之间建议留空格。'

const wmsAuthPlaceholder = `示例：
{
  "username": "登录用户名",
  "password": "\${env:WMS_TEST_PASSWORD}",
  "employee_code": "员工标识（登录页第三栏，通常≠用户名）",
  "sso_base_url": "https://wms-test.haoqianyi.com"
}
employee_code 必填且须与浏览器登录页「员工标识」一致。也可用 cookie_override 粘贴浏览器 Cookie 跳过自动登录。`

const normMethod = (m: string): (typeof TOKEN_METHODS)[number] => {
  const u = (m || 'POST').toUpperCase()
  return (TOKEN_METHODS as readonly string[]).includes(u) ? (u as (typeof TOKEN_METHODS)[number]) : 'POST'
}

const tokenUrlPlaceholder = computed(() =>
  tokenForm.value.token_login_method === 'GET'
    ? '请输入完整 URL（Query 等参数请直接写在地址中）'
    : '请输入登录接口完整 URL',
)

const pickTokenMethod = (m: (typeof TOKEN_METHODS)[number]) => {
  tokenForm.value.token_login_method = m
  if (m === 'GET') tokenForm.value.token_login_params = ''
}

const pickStepMethod = (step: LoginStepForm, m: LoginStepForm['method']) => {
  step.method = m
  if (m === 'GET') {
    step.body_type = 'none'
    step.params = ''
  }
}

const load = async () => {
  loading.value = true
  try {
    const params: Record<string, string> = {}
    if (keyword.value.trim()) params.q = keyword.value.trim()
    if (statusFilter.value) params.status = statusFilter.value
    const { data } = await http.get('/api/v1/interface-auto/projects', { params })
    items.value = data.items || []
  } catch (e: unknown) {
    showToast(apiErrMsg(e, '加载项目失败'), 'error')
  } finally {
    loading.value = false
  }
}

const openCreate = () => {
  modalMode.value = 'create'
  editingId.value = null
  editScopeSnapshot.value = null
  form.value = { name: '', system_name: '', status: 'active', domain: '' }
  showModal.value = true
  void nextTick(() => document.getElementById('proj-modal-name')?.focus())
}

const openEdit = (row: InterfaceProjectRow) => {
  modalMode.value = 'edit'
  editingId.value = row.id
  editScopeSnapshot.value = {
    name: row.name,
    system_name: row.system_name || '',
  }
  form.value = {
    name: row.name,
    system_name: row.system_name || '',
    status: row.status as 'active' | 'inactive',
    domain: row.domain,
  }
  showModal.value = true
  void nextTick(() => document.getElementById('proj-modal-name')?.focus())
}

const closeModal = () => {
  showModal.value = false
  editScopeSnapshot.value = null
}

const openTokenModal = (row: InterfaceProjectRow) => {
  subProjectId.value = row.id
  const method = normMethod(row.token_login_method)
  tokenForm.value = {
    auth_type: normalizeAuthType(row.auth_type),
    auth_config: row.auth_config || '',
    token_login_url: row.token_login_url || '',
    token_login_method: method,
    token_login_params: method === 'GET' ? '' : row.token_login_params || '',
    token_extract_jsonpath: row.token_extract_jsonpath || '',
  }
  loadLoginFlowFromRow(row)
  showTokenModal.value = true
}

const closeTokenModal = () => {
  showTokenModal.value = false
  subProjectId.value = null
}

const openHeadersModal = (row: InterfaceProjectRow) => {
  subProjectId.value = row.id
  headersForm.value = { request_headers: row.request_headers || '' }
  const rows = parseHeadersJson(headersForm.value.request_headers)
  projectHeaderRows.value = rows.length ? rows : [newKvRow()]
  headersSavedOnServer.value = Boolean((row.request_headers || '').trim())
  headersPreviewError.value = ''
  headersPreviewJson.value = ''
  showHeadersModal.value = true
}

const closeHeadersModal = () => {
  showHeadersModal.value = false
  subProjectId.value = null
  headersPreviewError.value = ''
  headersPreviewJson.value = ''
}

const openDbModal = (row: InterfaceProjectRow) => {
  subProjectId.value = row.id
  const cfg = row.db_config && typeof row.db_config === 'object' ? row.db_config : {}
  dbHasSavedPassword.value = Boolean(cfg.has_saved_password)
  dbForm.value = {
    name: String(cfg.name || ''),
    host: String(cfg.host || ''),
    port: String(cfg.port ?? 3306),
    user: String(cfg.user || ''),
    password: '',
  }
  showDbModal.value = true
}

const closeDbModal = () => {
  showDbModal.value = false
  subProjectId.value = null
  dbTesting.value = false
}

const validateDbForm = () => {
  if (!dbForm.value.name.trim()) {
    showToast('请填写连接名称')
    return false
  }
  if (!dbForm.value.host.trim()) {
    showToast('请填写主机')
    return false
  }
  if (!dbForm.value.user.trim()) {
    showToast('请填写用户名')
    return false
  }
  if (!dbForm.value.password.trim() && !dbHasSavedPassword.value) {
    showToast('请填写密码')
    return false
  }
  return true
}

const buildDbConfigPayload = () => ({
  name: dbForm.value.name.trim(),
  host: dbForm.value.host.trim(),
  port: Number(dbForm.value.port || 3306),
  user: dbForm.value.user.trim(),
  password: dbForm.value.password,
})

const testDbConnection = async () => {
  if (subProjectId.value == null || dbTesting.value) return
  if (!validateDbForm()) return
  dbTesting.value = true
  try {
    const { data } = await http.post(
      `/api/v1/interface-auto/projects/${subProjectId.value}/db-config/test`,
      { db_config: buildDbConfigPayload() },
    )
    showToast(String(data?.message || '连接成功'), 'success')
  } catch (e: unknown) {
    showToast(apiErrMsg(e, '测试连接失败'), 'error')
  } finally {
    dbTesting.value = false
  }
}

const saveDbConfig = async () => {
  if (subProjectId.value == null || subSaving.value) return
  if (!validateDbForm()) return
  subSaving.value = true
  try {
    await http.put(`/api/v1/interface-auto/projects/${subProjectId.value}/db-config`, {
      db_config: buildDbConfigPayload(),
    })
    closeDbModal()
    await load()
    showToast('数据库配置已保存', 'success')
  } catch (e: unknown) {
    showToast(apiErrMsg(e, '保存数据库配置失败'), 'error')
  } finally {
    subSaving.value = false
  }
}

const previewResolvedHeaders = async () => {
  if (subProjectId.value == null || !headersSavedOnServer.value || headersPreviewLoading.value) return
  headersPreviewLoading.value = true
  headersPreviewError.value = ''
  headersPreviewJson.value = ''
  try {
    const { data } = await http.post(
      `/api/v1/interface-auto/projects/${subProjectId.value}/resolved-request-headers`,
    )
    const headers = data?.headers && typeof data.headers === 'object' ? data.headers : {}
    headersPreviewJson.value = JSON.stringify(headers, null, 2)
  } catch (e: unknown) {
    headersPreviewError.value = apiErrMsg(e, '获取实际请求头失败')
    showToast(headersPreviewError.value, 'error')
  } finally {
    headersPreviewLoading.value = false
  }
}

const saveTokenConfig = async () => {
  if (subProjectId.value == null || subSaving.value) return
  const authType = tokenForm.value.auth_type
  if (authType === 'json_token') {
    if (!multiStepEnabled.value) {
      const url = tokenForm.value.token_login_url.trim()
      if (!url) {
        showToast('JSON Token 需填写完整 URL')
        return
      }
      syncSingleStepToLoginStep()
      const extractText = loginSteps.value[0]?.extract_json.trim() || ''
      if (!extractText) {
        showToast('请填写 extract（JSON）配置')
        return
      }
      try {
        const parsed = JSON.parse(extractText)
        if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
          showToast('extract 须为 JSON 对象')
          return
        }
        const tokenVar = outputTokenVar.value.trim() || 'token'
        if (!(tokenVar in parsed)) {
          showToast(`extract 须包含最终 Token 变量「${tokenVar}」`)
          return
        }
      } catch {
        showToast('extract 不是合法 JSON')
        return
      }
    } else {
      for (let i = 0; i < loginSteps.value.length; i++) {
        const s = loginSteps.value[i]
        if (!s.url.trim()) {
          showToast(`步骤 ${i + 1} 缺少 URL`)
          return
        }
        if (!s.extract_json.trim()) {
          showToast(`步骤 ${i + 1} 缺少 extract 配置`)
          return
        }
      }
    }
  }
  if (authType === 'wms_sso') {
    const cfg = tokenForm.value.auth_config.trim()
    if (!cfg) {
      showToast('WMS SSO 需填写 auth_config JSON')
      return
    }
    try {
      const parsed = JSON.parse(cfg)
      if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
        showToast('auth_config 须为 JSON 对象')
        return
      }
    } catch {
      showToast('auth_config 不是合法 JSON')
      return
    }
  }
  subSaving.value = true
  try {
    const paramsBody =
      tokenForm.value.token_login_method === 'GET' ? '' : tokenForm.value.token_login_params.trim()
    let loginStepsPayload: Record<string, unknown>[] | undefined
    if (authType === 'json_token') {
      try {
        loginStepsPayload = buildLoginStepsPayload()
      } catch (e: unknown) {
        showToast(e instanceof Error ? e.message : '登录步骤 JSON 格式错误')
        return
      }
    }
    await http.put(`/api/v1/interface-auto/projects/${subProjectId.value}/auth-config`, {
      auth_type: authType,
      auth_config: tokenForm.value.auth_config.trim(),
      token_login_url: tokenForm.value.token_login_url.trim(),
      token_login_method: tokenForm.value.token_login_method,
      token_login_params: paramsBody,
      token_extract_jsonpath: tokenForm.value.token_extract_jsonpath.trim(),
      multi_step: multiStepEnabled.value,
      login_steps: loginStepsPayload,
      output_token: outputTokenVar.value.trim() || 'token',
      share_session: true,
    })
    closeTokenModal()
    await load()
    showToast('鉴权配置已保存', 'success')
  } catch (e: unknown) {
    showToast(apiErrMsg(e, '保存鉴权配置失败'), 'error')
  } finally {
    subSaving.value = false
  }
}

const saveHeadersConfig = async () => {
  if (subProjectId.value == null || subSaving.value) return
  const raw = serializeHeadersRows(projectHeaderRows.value)
  subSaving.value = true
  try {
    await http.put(`/api/v1/interface-auto/projects/${subProjectId.value}/request-headers`, {
      request_headers: raw,
    })
    headersSavedOnServer.value = true
    closeHeadersModal()
    await load()
  } catch (e: unknown) {
    showToast(apiErrMsg(e, '保存请求头失败'), 'error')
  } finally {
    subSaving.value = false
  }
}

const save = async () => {
  const name = form.value.name.trim()
  const system_name = form.value.system_name.trim()
  const domain = form.value.domain.trim()
  if (!name) {
    showToast('请填写项目名称')
    return
  }
  if (!system_name) {
    showToast('请填写系统名称')
    return
  }
  if (!domain) {
    showToast('请填写域名')
    return
  }
  if (saving.value) return
  saving.value = true
  try {
    const body = {
      name,
      system_name,
      status: form.value.status,
      domain,
    }
    if (modalMode.value === 'create') {
      await http.post('/api/v1/interface-auto/projects/create', body)
    } else if (editingId.value != null) {
      const { data } = await http.put(`/api/v1/interface-auto/projects/${editingId.value}`, body)
      const renamed = data?.scope_renamed as { conversations?: number; cases?: number } | undefined
      const snapshot = editScopeSnapshot.value
      const scopeChanged = Boolean(
        snapshot &&
          (name !== snapshot.name.trim() || system_name !== snapshot.system_name.trim()),
      )
      if (scopeChanged) {
        const c = renamed?.conversations ?? 0
        const k = renamed?.cases ?? 0
        if (c || k) {
          showToast(`已同步更新：${c} 条对话、${k} 条用例`, 'success')
        } else {
          showToast(
            '项目/系统名称已更新；未匹配到需同步的对话或用例（请确认用例上的项目/系统与该项目一致）',
            'neutral',
          )
        }
        emit('scopeRenamed')
      }
    }
    showModal.value = false
    await load()
  } catch (e: unknown) {
    showToast(apiErrMsg(e, '保存失败'), 'error')
  } finally {
    saving.value = false
  }
}

const openDeleteConfirm = (row: InterfaceProjectRow) => {
  deleteTarget.value = row
  showDeleteModal.value = true
}

const resetDeleteModal = () => {
  showDeleteModal.value = false
  deleteTarget.value = null
}

const closeDeleteConfirm = () => {
  if (deleteSubmitting.value) return
  resetDeleteModal()
}

const submitDelete = async () => {
  const row = deleteTarget.value
  if (!row || deleteSubmitting.value) return
  deleteSubmitting.value = true
  try {
    await http.delete(`/api/v1/interface-auto/projects/${row.id}/delete`)
    resetDeleteModal()
    await load()
    showToast('项目已删除', 'success')
  } catch (e: unknown) {
    showToast(apiErrMsg(e, '删除失败'), 'error')
  } finally {
    deleteSubmitting.value = false
  }
}

const remove = (row: InterfaceProjectRow) => {
  openDeleteConfirm(row)
}

const onStatusFilterChange = () => {
  load()
}

const hasProjFilters = computed(() => Boolean(keyword.value.trim() || statusFilter.value))

const projEmptyKind = computed<'no-data' | 'no-match' | null>(() => {
  if (loading.value) return null
  if (items.value.length) return null
  if (hasProjFilters.value) return 'no-match'
  return 'no-data'
})

const resetProjSearch = () => {
  keyword.value = ''
  statusFilter.value = ''
  load()
}

const fmtTime = (iso: string) => {
  if (!iso) return '-'
  try {
    const d = new Date(iso)
    return Number.isNaN(d.getTime()) ? iso : d.toLocaleString('zh-CN', { hour12: false })
  } catch {
    return iso
  }
}

const showDash = (v: string) => (v && String(v).trim() ? String(v) : '-')

onMounted(() => {
  load()
})

onBeforeUnmount(() => {
  if (toastTimer) clearTimeout(toastTimer)
})
</script>

<template>
  <div class="manage-search">
    <div class="manage-search__filters">
      <input
        v-model="keyword"
        class="manage-input manage-filter-input manage-filter-input--keyword"
        type="text"
        placeholder="项目名称 / 系统名称 / 域名"
        @keyup.enter="load"
      />
      <div class="manage-filter-picker manage-filter-input--status">
        <InlinePicker
          v-model="statusFilter"
          variant="compact"
          :options="statusFilterPickerOptions"
          placeholder="全部状态"
          aria-label="项目状态"
          @change="onStatusFilterChange"
        />
      </div>
      <div class="manage-search__inline-actions">
        <button type="button" class="ghost-btn manage-search__tool-btn" @click="keyword = ''; statusFilter = ''; load()">重置</button>
        <button type="button" class="query-btn manage-search__tool-btn" @click="load">查询</button>
      </div>
    </div>
    <div class="manage-search__aside">
      <button type="button" class="add-btn manage-search__tool-btn" @click="openCreate">新增项目</button>
    </div>
  </div>

    <div class="proj-table-wrap" :class="{ 'is-loading': loading, 'is-empty': projEmptyKind }">
      <div v-if="loading" class="proj-loading-overlay" role="status" aria-live="polite">
        <span class="proj-loading-ring" aria-hidden="true" />
        <span class="proj-loading-text">正在加载项目…</span>
      </div>
      <div ref="projHeadScrollRef" class="proj-table-head-track">
        <table class="proj-table proj-table--head" aria-hidden="true">
          <colgroup>
            <col class="proj-col-name" />
            <col class="proj-col-system" />
            <col class="proj-col-count" />
            <col class="proj-col-count" />
            <col class="proj-col-count" />
            <col class="proj-col-status" />
            <col class="proj-col-domain" />
            <col class="proj-col-auth" />
            <col class="proj-col-headers" />
            <col class="proj-col-db" />
            <col class="proj-col-operator" />
            <col class="proj-col-time" />
            <col class="proj-col-op" />
          </colgroup>
          <thead>
            <tr>
              <th>项目名称</th>
              <th>系统名称</th>
              <th>功能用例数</th>
              <th>接口用例数</th>
              <th>性能脚本数</th>
              <th>状态</th>
              <th>域名</th>
              <th>鉴权配置</th>
              <th>请求头配置</th>
              <th>数据库配置</th>
              <th>操作人</th>
              <th>操作时间</th>
              <th class="proj-op">操作</th>
            </tr>
          </thead>
        </table>
      </div>
      <div
        ref="projBodyScrollRef"
        class="proj-table-scroll app-scrollbar"
        :class="{ 'is-empty': projEmptyKind }"
        @scroll="onProjTableBodyScroll"
      >
        <table class="proj-table proj-table--body">
          <colgroup>
            <col class="proj-col-name" />
            <col class="proj-col-system" />
            <col class="proj-col-count" />
            <col class="proj-col-count" />
            <col class="proj-col-count" />
            <col class="proj-col-status" />
            <col class="proj-col-domain" />
            <col class="proj-col-auth" />
            <col class="proj-col-headers" />
            <col class="proj-col-db" />
            <col class="proj-col-operator" />
            <col class="proj-col-time" />
            <col class="proj-col-op" />
          </colgroup>
          <tbody>
            <tr v-if="projEmptyKind" class="proj-skip-row-hover proj-empty-row">
              <td colspan="13" class="proj-empty-cell">
                <div class="proj-empty-state">
                  <div class="proj-empty-icon-wrap" aria-hidden="true">
                    <svg
                      v-if="projEmptyKind === 'no-match'"
                      class="proj-empty-icon"
                      viewBox="0 0 64 64"
                      fill="none"
                      xmlns="http://www.w3.org/2000/svg"
                    >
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
                    <svg
                      v-else
                      class="proj-empty-icon"
                      viewBox="0 0 64 64"
                      fill="none"
                      xmlns="http://www.w3.org/2000/svg"
                    >
                      <path
                        d="M12 22h40v28H12V22z"
                        stroke="currentColor"
                        stroke-width="2.2"
                        stroke-linejoin="round"
                        opacity="0.9"
                      />
                      <path d="M12 30h40" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" opacity="0.45" />
                      <path
                        d="M22 16v-3a2 2 0 012-2h16a2 2 0 012 2v3"
                        stroke="currentColor"
                        stroke-width="2.2"
                        stroke-linecap="round"
                        stroke-linejoin="round"
                        opacity="0.85"
                      />
                      <circle cx="24" cy="40" r="3" fill="currentColor" opacity="0.35" />
                      <path d="M32 40h12" stroke="currentColor" stroke-width="2" stroke-linecap="round" opacity="0.4" />
                    </svg>
                  </div>
                  <h3 class="proj-empty-title">
                    {{ projEmptyKind === 'no-match' ? '未找到匹配的项目' : '还没有项目' }}
                  </h3>
                  <p class="proj-empty-desc">
                    <template v-if="projEmptyKind === 'no-match'">
                      当前筛选条件下没有结果，可调整<strong class="proj-empty-strong">项目名称</strong>、
                      <strong class="proj-empty-strong">系统名称</strong>、<strong class="proj-empty-strong">域名</strong>
                      或<strong class="proj-empty-strong">状态</strong> 等条件后重试。
                    </template>
                    <template v-else>
                      为接口环境建立独立项目，先填写<strong class="proj-empty-strong">项目名称</strong>、
                      <strong class="proj-empty-strong">系统名称</strong>与<strong class="proj-empty-strong">域名</strong>；保存后可在列表中维护
                      <strong class="proj-empty-strong">Token 配置</strong>与<strong class="proj-empty-strong">请求头配置</strong>可在列表中随时点击「查看」维护。
                    </template>
                  </p>
                  <button
                    v-if="projEmptyKind === 'no-data'"
                    type="button"
                    class="proj-btn primary proj-empty-cta"
                    @click="openCreate"
                  >
                    创建第一个项目
                  </button>
                  <button
                    v-else
                    type="button"
                    class="ghost-btn proj-empty-cta"
                    @click="resetProjSearch"
                  >
                    重置筛选
                  </button>
                </div>
              </td>
            </tr>
            <tr v-for="row in items" :key="row.id">
              <td :title="row.name">{{ showDash(row.name) }}</td>
              <td :title="row.system_name">{{ showDash(row.system_name) }}</td>
              <td class="proj-case-count">{{ row.functional_case_count ?? 0 }}</td>
              <td class="proj-case-count">{{ row.case_count ?? 0 }}</td>
              <td class="proj-case-count">{{ row.perf_script_count ?? 0 }}</td>
              <td>{{ row.status_display }}</td>
              <td :title="row.domain" class="proj-domain-cell">{{ showDash(row.domain) }}</td>
              <td class="proj-link-cell">
                <button type="button" class="cell-link" @click="openTokenModal(row)">
                  查看<span v-if="authStepLabel(row)" class="proj-auth-steps-badge">{{ authStepLabel(row) }}</span>
                </button>
              </td>
              <td class="proj-link-cell">
                <button type="button" class="cell-link" @click="openHeadersModal(row)">查看</button>
              </td>
              <td class="proj-link-cell">
                <button type="button" class="cell-link" @click="openDbModal(row)">查看</button>
              </td>
              <td>{{ showDash(row.updated_by_username) }}</td>
              <td>{{ fmtTime(row.updated_at) }}</td>
              <td class="proj-op">
                <button type="button" class="cell-btn" @click="openEdit(row)">编辑</button>
                <button type="button" class="cell-btn danger" @click="remove(row)">删除</button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <div v-if="showModal" class="proj-mask">
      <div class="proj-modal">
        <div class="proj-modal-head">
          <span>{{ modalMode === 'create' ? '新增项目' : '编辑项目' }}</span>
          <button type="button" class="proj-close" aria-label="关闭" @click="closeModal">×</button>
        </div>
        <form id="proj-modal-form" class="proj-form" @submit.prevent="save">
          <label class="proj-field">
            <span class="proj-field-label">项目名称 <abbr class="proj-req" title="必填">*</abbr></span>
            <input
              id="proj-modal-name"
              v-model="form.name"
              class="proj-input full"
              type="text"
              autocomplete="off"
              placeholder="请输入项目名称"
            />
          </label>
          <label class="proj-field">
            <span class="proj-field-label">系统名称 <abbr class="proj-req" title="必填">*</abbr></span>
            <input v-model="form.system_name" class="proj-input full" type="text" placeholder="请输入系统名称" />
          </label>
          <label class="proj-field">
            <span class="proj-field-label">状态</span>
            <div class="proj-seg" role="group" aria-label="项目状态">
              <button
                type="button"
                class="proj-seg-btn"
                :class="{ on: form.status === 'active' }"
                @click="form.status = 'active'"
              >
                启用
              </button>
              <button
                type="button"
                class="proj-seg-btn"
                :class="{ on: form.status === 'inactive' }"
                @click="form.status = 'inactive'"
              >
                停用
              </button>
            </div>
          </label>
          <label class="proj-field">
            <span class="proj-field-label">域名 <abbr class="proj-req" title="必填">*</abbr></span>
            <input v-model="form.domain" class="proj-input full" type="text" placeholder="请输入域名" />
          </label>
          <p class="proj-modal-hint">保存后可在列表「Token 配置」「请求头配置」列点击「查看」维护。</p>
        </form>
        <div class="proj-modal-actions">
          <button type="button" class="proj-btn ghost" @click="closeModal">取消</button>
          <button type="submit" class="proj-btn primary" form="proj-modal-form" :disabled="saving">
            {{ saving ? '保存中…' : '保存' }}
          </button>
        </div>
      </div>
    </div>

    <div v-if="showTokenModal" class="proj-mask proj-mask--sub">
      <div class="proj-modal proj-modal--wide" role="dialog" aria-modal="true" aria-labelledby="token-modal-title" @click.stop>
        <div class="proj-modal-head">
          <div class="proj-modal-head-start">
            <span id="token-modal-title">鉴权配置</span>
            <label v-if="tokenForm.auth_type === 'json_token'" class="proj-head-check">
              <input v-model="multiStepEnabled" type="checkbox" />
              <span>多步登录</span>
            </label>
          </div>
          <button type="button" class="proj-close" aria-label="关闭" @click="closeTokenModal">×</button>
        </div>
        <form class="proj-form proj-form--modal" @submit.prevent="saveTokenConfig">
          <div class="proj-modal-body">
          <label class="proj-field full">
            <span class="proj-field-label">鉴权类型 <abbr class="proj-req" title="必填">*</abbr></span>
            <div class="proj-auth-type-picker">
              <InlinePicker
                v-model="tokenForm.auth_type"
                variant="compact"
                :options="authTypePickerOptions"
                placeholder="JSON Token"
                aria-label="鉴权类型"
              />
            </div>
          </label>
          <p v-if="tokenForm.auth_type === 'wms_sso'" class="proj-modal-hint">
            WMS SSO 由执行引擎自动登录。请求头请配置 <code v-pre>{{cookie}}</code>。
            <strong>employee_code 是登录页「员工标识」，通常与 username 不同。</strong>
          </p>
          <label v-if="tokenForm.auth_type === 'wms_sso'" class="proj-field full">
            <span class="proj-field-label">WMS 登录配置（JSON） <abbr class="proj-req" title="必填">*</abbr></span>
            <textarea
              v-model="tokenForm.auth_config"
              class="proj-textarea app-scrollbar"
              rows="8"
              :placeholder="wmsAuthPlaceholder"
            />
          </label>
          <template v-if="tokenForm.auth_type === 'json_token'">
          <template v-if="!multiStepEnabled">
          <label class="proj-field">
            <span class="proj-field-label">完整 URL <abbr class="proj-req" title="必填">*</abbr></span>
            <input
              v-model="tokenForm.token_login_url"
              class="proj-input full"
              type="text"
              :placeholder="tokenUrlPlaceholder"
            />
          </label>
          <label class="proj-field">
            <span class="proj-field-label">请求方法 <abbr class="proj-req" title="必填">*</abbr></span>
            <div class="proj-method-row" role="group" aria-label="请求方法">
              <button
                v-for="m in TOKEN_METHODS"
                :key="m"
                type="button"
                class="proj-method-btn"
                :class="{ on: tokenForm.token_login_method === m }"
                @click="pickTokenMethod(m)"
              >
                {{ m }}
              </button>
            </div>
          </label>
          <label v-if="tokenForm.token_login_method !== 'GET'" class="proj-field full">
            <span class="proj-field-label">请求参数（JSON）</span>
            <textarea
              v-model="tokenForm.token_login_params"
              class="proj-textarea app-scrollbar"
              rows="5"
              placeholder="请输入请求体或参数的 JSON；GET 请将参数写在完整 URL 中"
            />
          </label>
          <label class="proj-field">
            <span class="proj-field-label">最终 Token 变量名</span>
            <input v-model="outputTokenVar" class="proj-input full" type="text" placeholder="token" />
          </label>
          <label v-if="loginSteps[0]" class="proj-field full">
            <span class="proj-field-label">extract（JSON） <abbr class="proj-req" title="必填">*</abbr></span>
            <textarea
              v-model="loginSteps[0].extract_json"
              class="proj-textarea app-scrollbar"
              rows="3"
              placeholder='{"token": "data.token"}'
            />
          </label>
          </template>

          <template v-else>
            <label class="proj-field">
              <span class="proj-field-label">最终 Token 变量名</span>
              <input v-model="outputTokenVar" class="proj-input full" type="text" placeholder="token" />
            </label>
            <div v-for="(step, idx) in loginSteps" :key="idx" class="proj-login-step-card">
              <div class="proj-login-step-head">
                <strong>步骤 {{ idx + 1 }}</strong>
                <div class="proj-login-step-actions">
                  <button type="button" class="proj-btn ghost sm" :disabled="idx === 0" @click="moveLoginStep(idx, -1)">↑</button>
                  <button type="button" class="proj-btn ghost sm" :disabled="idx >= loginSteps.length - 1" @click="moveLoginStep(idx, 1)">↓</button>
                  <button type="button" class="proj-btn ghost sm danger" @click="removeLoginStep(idx)">删除</button>
                </div>
              </div>
              <label class="proj-field">
                <span class="proj-field-label">步骤名称</span>
                <input v-model="step.name" class="proj-input full" type="text" :placeholder="`步骤${idx + 1}`" />
              </label>
              <label class="proj-field full">
                <span class="proj-field-label">URL <abbr class="proj-req" title="必填">*</abbr></span>
                <input v-model="step.url" class="proj-input full" type="text" placeholder="完整 URL 或 /api/..." />
              </label>
              <div class="proj-step-method-row">
                <label class="proj-field proj-field--method">
                  <span class="proj-field-label">方法</span>
                  <div class="proj-method-row proj-method-row--inline" role="group">
                    <button
                      v-for="m in TOKEN_METHODS"
                      :key="m"
                      type="button"
                      class="proj-method-btn"
                      :class="{ on: step.method === m }"
                      @click="pickStepMethod(step, m)"
                    >
                      {{ m }}
                    </button>
                  </div>
                </label>
                <label v-if="step.method !== 'GET'" class="proj-field proj-field--body-type">
                  <span class="proj-field-label">body_type</span>
                  <div class="proj-body-type-picker">
                    <InlinePicker
                      v-model="step.body_type"
                      variant="compact"
                      :options="bodyTypePickerOptions"
                      placeholder="JSON"
                      aria-label="body_type"
                    />
                  </div>
                </label>
              </div>
              <label v-if="step.method !== 'GET' && step.body_type !== 'none'" class="proj-field full">
                <span class="proj-field-label">请求参数（JSON）</span>
                <textarea v-model="step.params" class="proj-textarea app-scrollbar" rows="4" placeholder='{"username":"admin"}' />
              </label>
              <label class="proj-field full">
                <span class="proj-field-label">extract（JSON） <abbr class="proj-req" title="必填">*</abbr></span>
                <textarea
                  v-model="step.extract_json"
                  class="proj-textarea app-scrollbar"
                  rows="3"
                  placeholder='{"token": "data.token", "code": "data.code"}'
                />
              </label>
            </div>
            <button type="button" class="proj-btn ghost" :disabled="loginSteps.length >= MAX_LOGIN_STEPS" @click="addLoginStep">
              + 添加步骤（{{ loginSteps.length }}/{{ MAX_LOGIN_STEPS }}）
            </button>
          </template>
          </template>
          </div>
          <div class="proj-modal-actions">
            <button type="button" class="proj-btn ghost" @click="closeTokenModal">取消</button>
            <button type="submit" class="proj-btn primary" :disabled="subSaving">{{ subSaving ? '保存中…' : '保存' }}</button>
          </div>
        </form>
      </div>
    </div>

    <div v-if="showHeadersModal" class="proj-mask proj-mask--sub">
      <div class="proj-modal proj-modal--wide" role="dialog" aria-modal="true" aria-labelledby="headers-modal-title" @click.stop>
        <div class="proj-modal-head">
          <span id="headers-modal-title">请求头配置</span>
          <button type="button" class="proj-close" aria-label="关闭" @click="closeHeadersModal">×</button>
        </div>
        <form class="proj-form proj-form--modal" @submit.prevent="saveHeadersConfig">
          <div class="proj-modal-body">
          <div class="proj-field full">
            <span class="proj-field-label">公共请求头</span>
            <KeyValueEditor
              v-model="projectHeaderRows"
              :show-title="false"
              variant="panel"
              key-column-label="参数名"
              value-column-label="参数值"
              add-label="添加参数"
            />
          </div>
          <label v-if="headersPreviewJson" class="proj-field full">
            <span class="proj-field-label">实际请求头（已解析）</span>
            <textarea
              :value="headersPreviewJson"
              class="proj-textarea proj-textarea--readonly app-scrollbar"
              rows="10"
              readonly
              spellcheck="false"
            />
          </label>
          </div>
          <div class="proj-modal-actions proj-modal-actions--headers">
            <button
              type="button"
              class="proj-btn ghost"
              :disabled="!headersPreviewEnabled"
              :title="headersSavedOnServer ? '强制刷新鉴权并展示已保存配置解析后的请求头' : '请先保存请求头配置'"
              @click="previewResolvedHeaders"
            >
              {{ headersPreviewLoading ? '获取中…' : '查看实际请求头' }}
            </button>
            <div class="proj-modal-actions__end">
              <button type="button" class="proj-btn ghost" @click="closeHeadersModal">取消</button>
              <button type="submit" class="proj-btn primary" :disabled="subSaving">{{ subSaving ? '保存中…' : '保存' }}</button>
            </div>
          </div>
        </form>
      </div>
    </div>

    <div v-if="showDbModal" class="proj-mask proj-mask--sub">
      <div class="proj-modal" role="dialog" aria-modal="true" aria-labelledby="db-modal-title" @click.stop>
        <div class="proj-modal-head">
          <span id="db-modal-title">数据库配置</span>
          <button type="button" class="proj-close" aria-label="关闭" @click="closeDbModal">×</button>
        </div>
        <form class="proj-form" @submit.prevent="saveDbConfig">
          <label class="proj-field full">
            <span class="proj-field-label">连接名称 <abbr class="proj-req" title="必填">*</abbr></span>
            <input v-model="dbForm.name" class="proj-input full" type="text" placeholder="请输入连接名称" />
          </label>
          <label class="proj-field full">
            <span class="proj-field-label">主机 <abbr class="proj-req" title="必填">*</abbr></span>
            <input v-model="dbForm.host" class="proj-input full" type="text" placeholder="x.x.x.x" autocomplete="off" />
          </label>
          <label class="proj-field">
            <span class="proj-field-label">端口 <abbr class="proj-req" title="必填">*</abbr></span>
            <input v-model="dbForm.port" class="proj-input full" type="text" inputmode="numeric" placeholder="3306" />
          </label>
          <label class="proj-field full">
            <span class="proj-field-label">用户名 <abbr class="proj-req" title="必填">*</abbr></span>
            <input v-model="dbForm.user" class="proj-input full" type="text" placeholder="root" autocomplete="off" />
          </label>
          <label class="proj-field full">
            <span class="proj-field-label">密码 <abbr class="proj-req" title="必填">*</abbr></span>
            <input
              v-model="dbForm.password"
              class="proj-input full"
              type="password"
              :placeholder="dbHasSavedPassword ? '已保存，留空则不修改' : '请输入密码'"
              autocomplete="new-password"
            />
          </label>
          <div class="proj-modal-actions proj-modal-actions--headers">
            <button type="button" class="proj-btn ghost" :disabled="dbTesting" @click="testDbConnection">
              {{ dbTesting ? '测试中…' : '测试连接' }}
            </button>
            <div class="proj-modal-actions__end">
              <button type="button" class="proj-btn ghost" @click="closeDbModal">取消</button>
              <button type="submit" class="proj-btn primary" :disabled="subSaving">{{ subSaving ? '保存中…' : '保存' }}</button>
            </div>
          </div>
        </form>
      </div>
    </div>

    <div v-if="showDeleteModal" class="proj-mask proj-mask--sub" @click.self="closeDeleteConfirm">
      <div class="proj-modal proj-delete-modal" role="dialog" aria-modal="true" aria-labelledby="proj-delete-modal-title" @click.stop>
        <div class="proj-modal-head">
          <span id="proj-delete-modal-title">删除项目确认</span>
          <button type="button" class="proj-close" aria-label="关闭" :disabled="deleteSubmitting" @click="closeDeleteConfirm">×</button>
        </div>
        <p class="proj-delete-modal__warn">即将删除以下项目，删除后不可恢复。</p>
        <ul v-if="deleteTarget" class="proj-delete-modal__list">
          <li>
            <code>{{ deleteTarget.id }}</code>
            <span>{{ deleteTarget.name }} · {{ deleteTarget.system_name }}</span>
          </li>
        </ul>
        <div class="proj-modal-actions">
          <button type="button" class="proj-btn ghost" :disabled="deleteSubmitting" @click="closeDeleteConfirm">取消</button>
          <button type="button" class="proj-btn danger" :disabled="deleteSubmitting" @click="submitDelete">
            {{ deleteSubmitting ? '删除中…' : '确认删除' }}
          </button>
        </div>
      </div>
    </div>

    <Teleport to="body">
      <div v-if="toastText" class="proj-toast" :class="`proj-toast--${toastKind}`" role="status">{{ toastText }}</div>
    </Teleport>
</template>

<style scoped>
/* 与 ChatPanel 用例管理 manage-search 布局一致 */
.manage-search {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  min-width: 0;
  flex-wrap: nowrap;
  flex-shrink: 0;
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
.manage-search__aside {
  display: flex;
  align-items: center;
  gap: 10px;
  flex: 0 0 auto;
  flex-shrink: 0;
  min-width: 0;
}
.manage-search__tool-btn {
  flex: 0 0 auto;
}
.manage-search__filters .manage-input,
.manage-search__filters .manage-filter-picker :deep(.inline-picker) {
  height: 34px;
  min-height: 34px;
  max-height: 34px;
  box-sizing: border-box;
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
.manage-search__filters .manage-input {
  padding: 0 12px;
  line-height: 32px;
  font-size: 14px;
}
.manage-input::placeholder {
  color: var(--text-placeholder);
}
.manage-filter-input {
  flex-shrink: 0;
}
.manage-filter-input--keyword {
  width: min(280px, 100%);
  flex: 0 1 280px;
}
.manage-filter-picker.manage-filter-input--status {
  width: 132px;
  flex: 0 0 132px;
  height: 34px;
}
.manage-filter-picker {
  flex-shrink: 0;
  position: relative;
  z-index: 2;
}
.manage-search__filters .manage-filter-picker :deep(.inline-picker) {
  height: 100%;
}
.manage-search__filters .manage-filter-picker :deep(.inline-picker-trigger) {
  height: 100%;
  min-height: 0;
  box-sizing: border-box;
}
.manage-search__filters .manage-filter-picker :deep(.inline-picker-value.is-placeholder) {
  color: var(--text-placeholder);
  font-weight: 400;
}
.manage-search__filters .manage-filter-picker :deep(.inline-picker-value:not(.is-placeholder)) {
  color: var(--text-primary);
  font-weight: 400;
}
.manage-search__filters .manage-filter-picker :deep(.inline-picker-caret) {
  color: var(--text-label);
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
.add-btn {
  border-radius: 10px;
  border: 1px solid var(--border-strong);
  background: var(--surface-ghost);
  color: var(--text-accent);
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
.add-btn:hover {
  background: var(--surface-hover-strong);
  border-color: var(--border-accent-hover);
}
.proj-input {
  box-sizing: border-box;
  height: var(--proj-control-h, 36px);
  padding: 0 12px;
  border-radius: 10px;
  border: 1px solid var(--border-default);
  background: var(--surface-input);
  color: var(--text-primary);
  font-size: 14px;
  line-height: 1.25;
}
.proj-input.full {
  width: 100%;
  height: auto;
  min-height: var(--proj-control-h, 36px);
  padding: 9px 12px;
}
.proj-auth-type-picker {
  width: 100%;
  height: var(--proj-control-h, 36px);
}
.proj-auth-type-picker :deep(.inline-picker) {
  height: 100%;
  width: 100%;
}
.proj-auth-type-picker :deep(.inline-picker-trigger) {
  height: 100%;
  min-height: 0;
  box-sizing: border-box;
}
.proj-body-type-picker {
  width: 100%;
  height: var(--proj-control-h, 36px);
}
.proj-body-type-picker :deep(.inline-picker) {
  height: 100%;
  width: 100%;
}
.proj-body-type-picker :deep(.inline-picker-trigger) {
  height: 100%;
  min-height: 0;
  box-sizing: border-box;
}
.proj-seg {
  display: flex;
  width: 100%;
  padding: 3px;
  border-radius: 10px;
  border: 1px solid var(--border-default);
  background: var(--surface-login-input);
  gap: 4px;
}
.proj-seg-btn {
  flex: 1;
  height: 32px;
  border: none;
  border-radius: 8px;
  background: transparent;
  color: var(--text-secondary);
  font: inherit;
  font-size: 14px;
  font-weight: 600;
  cursor: pointer;
}
.proj-seg-btn.on {
  background: var(--surface-hover-strong);
  color: var(--text-heading);
  box-shadow: inset 0 1px 0 var(--border-subtle);
}
.proj-btn {
  box-sizing: border-box;
  height: var(--proj-control-h, 36px);
  min-width: 72px;
  padding: 0 16px;
  border-radius: 10px;
  font-size: 14px;
  font-weight: 600;
  line-height: 1;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  white-space: nowrap;
  border: 1px solid var(--border-default);
}
.proj-btn.ghost {
  background: var(--surface-ghost);
  color: var(--text-accent);
}
.proj-btn.primary {
  border-color: var(--border-strong);
  background: var(--accent-btn);
  color: var(--text-on-accent);
  font-weight: 700;
}
.proj-btn.danger {
  border-color: var(--border-danger-soft);
  background: var(--surface-danger-subtle);
  color: var(--text-danger);
}
.proj-btn.danger:hover:not(:disabled) {
  border-color: var(--danger-hover-border, var(--border-danger-soft));
  background: color-mix(in srgb, var(--text-danger) 14%, transparent);
}
.proj-btn:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}
.proj-table-wrap {
  position: relative;
  flex: 1;
  min-height: 0;
  overflow: hidden;
  display: flex;
  flex-direction: column;
  border-radius: 12px;
  border: 1px solid var(--border-default);
  background: var(--surface-table-wrap);
  --proj-table-cell-bg: #0a2236;
  --proj-table-cell-hover-bg: #0f3048;
  --proj-table-head-bg: #0c2a42;
}
[data-theme='light'] .proj-table-wrap {
  --proj-table-cell-bg: var(--surface-table-wrap);
  --proj-table-cell-hover-bg: var(--surface-table-row-hover);
  --proj-table-head-bg: var(--surface-table-head);
}
.proj-table-wrap.is-empty .proj-table-scroll.is-empty {
  min-height: min(420px, 48vh);
}
.proj-table-head-track {
  flex-shrink: 0;
  overflow: hidden;
  background-color: var(--proj-table-head-bg);
  /* 与数据区纵向滚动条等宽，避免表头与列错位 */
  padding-right: var(--scrollbar-size);
  box-sizing: border-box;
  box-shadow: inset 0 -1px 0 var(--border-faint);
}
.proj-table--head th {
  position: static;
  box-shadow: none;
}
.proj-table-scroll {
  flex: 1;
  min-height: 0;
  overflow: auto;
  overscroll-behavior-y: contain;
  background: var(--proj-table-cell-bg);
}
.proj-table-scroll.app-scrollbar {
  scrollbar-gutter: auto;
}
.proj-loading-overlay {
  position: absolute;
  inset: 0;
  z-index: 5;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 14px;
  background: var(--overlay-table-loading);
  color: var(--text-secondary);
  font-size: 14px;
  pointer-events: none;
}
.proj-table {
  width: 100%;
  min-width: 1526px;
  border-collapse: separate;
  border-spacing: 0;
  table-layout: fixed;
}
/* 项目名称 / 系统名称：内容长度中等，给固定可见宽度 + 省略号 */
.proj-col-name {
  width: 112px;
  min-width: 96px;
  max-width: 132px;
}
.proj-col-system {
  width: 104px;
  min-width: 88px;
  max-width: 120px;
}
/* 功能用例数 / 接口用例数 / 性能脚本数 */
.proj-col-count {
  width: 108px;
  min-width: 108px;
  max-width: 108px;
}
/* 状态：启用 / 停用 */
.proj-col-status {
  width: 72px;
  min-width: 72px;
  max-width: 72px;
}
/* 域名：主弹性列，优先占用剩余宽度 */
.proj-col-domain {
  width: auto;
  min-width: 280px;
}
.proj-domain-cell {
  text-align: left;
  font-family: ui-monospace, Menlo, Consolas, monospace;
  font-size: 12px;
}
/* 鉴权 / 请求头：单元格仅「查看」 */
.proj-col-auth {
  width: 88px;
  min-width: 88px;
  max-width: 88px;
}
.proj-col-headers {
  width: 104px;
  min-width: 104px;
  max-width: 104px;
}
.proj-col-db {
  width: 104px;
  min-width: 104px;
  max-width: 104px;
}
/* 操作人 */
.proj-col-operator {
  width: 88px;
  min-width: 80px;
  max-width: 108px;
}
/* 操作时间：YYYY/M/D HH:mm:ss */
.proj-col-time {
  width: 156px;
  min-width: 156px;
  max-width: 156px;
}
.proj-col-op {
  width: 140px;
  min-width: 140px;
  max-width: 140px;
}
.proj-table th,
.proj-table td {
  padding: 10px 12px;
  border-bottom: 1px solid var(--border-faint);
  color: var(--text-chat);
  font-size: 13px;
  text-align: center;
  vertical-align: middle;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.proj-table th {
  background-color: var(--proj-table-head-bg);
  color: var(--text-table-head);
  font-weight: 700;
}
.proj-table--body td {
  background: var(--proj-table-cell-bg);
}
.proj-table tbody tr:hover td {
  background: var(--proj-table-cell-hover-bg);
}
.proj-table tbody tr.proj-skip-row-hover:hover td {
  background: transparent;
}
.proj-op {
  width: 140px;
  min-width: 140px;
  max-width: 140px;
}
.proj-empty-cell {
  padding: clamp(56px, 14vh, 140px) 12px clamp(40px, 8vh, 72px) !important;
  vertical-align: top !important;
  white-space: normal !important;
  border-bottom: none !important;
}
.proj-empty-row .proj-empty-cell {
  min-height: min(420px, 48vh);
}
.proj-loading-ring {
  width: 36px;
  height: 36px;
  border-radius: 50%;
  border: 2px solid var(--border-spinner);
  border-top-color: var(--accent-strong);
  animation: proj-spin 0.85s linear infinite;
}
.proj-loading-text {
  letter-spacing: 0.02em;
}
@keyframes proj-spin {
  to {
    transform: rotate(360deg);
  }
}
.proj-empty-state {
  position: relative;
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  max-width: 440px;
  margin: 0 auto;
  padding: 20px 28px 36px;
  min-height: 0;
  justify-content: flex-start;
  box-sizing: border-box;
}
.proj-empty-state::before {
  content: '';
  position: absolute;
  left: 50%;
  top: 32%;
  width: 220px;
  height: 220px;
  transform: translate(-50%, -50%);
  border-radius: 50%;
  background: var(--overlay-glow-cyan);
  pointer-events: none;
  animation: proj-empty-glow 3.2s ease-in-out infinite;
}
@keyframes proj-empty-glow {
  0%,
  100% {
    opacity: 0.55;
    transform: translate(-50%, -50%) scale(1);
  }
  50% {
    opacity: 1;
    transform: translate(-50%, -50%) scale(1.06);
  }
}
.proj-empty-icon-wrap {
  position: relative;
  z-index: 1;
  width: 72px;
  height: 72px;
  display: flex;
  align-items: center;
  justify-content: center;
  margin-bottom: 18px;
  border-radius: 18px;
  background: var(--surface-panel);
  border: 1px solid var(--border-default);
  box-shadow: var(--shadow-thumb);
}
.proj-empty-icon {
  width: 40px;
  height: 40px;
  color: var(--text-table-head);
  filter: drop-shadow(0 0 10px var(--accent-glow));
}
[data-theme='light'] .proj-empty-icon {
  filter: none;
}
.proj-empty-title {
  position: relative;
  z-index: 1;
  margin: 0 0 10px;
  font-size: 18px;
  font-weight: 800;
  color: var(--text-heading);
  letter-spacing: 0.04em;
}
.proj-empty-desc {
  position: relative;
  z-index: 1;
  margin: 0 0 22px;
  font-size: 13px;
  line-height: 1.7;
  color: var(--text-hint-tip);
  max-width: 400px;
}
.proj-empty-strong {
  color: var(--text-accent-strong);
  font-weight: 700;
}
.proj-empty-cta {
  position: relative;
  z-index: 1;
  min-width: 168px;
  height: 38px;
}
.cell-btn {
  margin: 0 4px;
  padding: 4px 10px;
  border-radius: 8px;
  border: 1px solid var(--border-default);
  background: var(--surface-ghost);
  color: var(--text-cyan-soft);
  font-size: 12px;
  cursor: pointer;
}
.cell-btn.danger {
  color: var(--text-danger);
  border-color: var(--border-danger-soft);
}
.proj-link-cell {
  white-space: normal !important;
  line-height: 1.45;
}
.proj-case-count {
  font-variant-numeric: tabular-nums;
  text-align: center;
}
.proj-modal-hint {
  margin: 0;
  font-size: 12px;
  line-height: 1.55;
  color: var(--text-muted);
}
.proj-modal-hint--err {
  color: var(--danger, #e55);
}
.proj-check-row {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  color: var(--text-secondary);
  cursor: pointer;
}
.proj-auth-steps-badge {
  margin-left: 4px;
  font-size: 11px;
  color: var(--text-muted);
}
.proj-login-step-card {
  display: flex;
  flex-direction: column;
  gap: var(--proj-form-gap, 14px);
  margin: 0;
  padding: 14px;
  border: 1px solid var(--border-default);
  border-radius: 10px;
  background: var(--surface-ghost);
}
.proj-login-step-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 0;
}
.proj-login-step-actions {
  display: flex;
  gap: 4px;
}
.proj-field-row {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
}
.proj-step-method-row {
  display: flex;
  align-items: flex-end;
  gap: 12px;
  flex-wrap: nowrap;
  margin: 0;
}
.proj-field--method {
  flex: 1;
  min-width: 0;
}
.proj-field--body-type {
  flex: 0 0 136px;
  width: 136px;
}
.proj-method-row--inline {
  flex-wrap: nowrap;
}
.proj-method-row--inline .proj-method-btn {
  min-width: 46px;
  padding: 0 7px;
  flex-shrink: 0;
}
.proj-btn.sm {
  min-height: 28px;
  padding: 0 8px;
  font-size: 12px;
}
.proj-mask--sub {
  z-index: 45;
}
.proj-modal--wide {
  width: min(880px, 100%);
  max-height: min(90vh, 900px);
  display: flex;
  flex-direction: column;
  overflow: hidden;
  --proj-form-gap: 14px;
  --proj-field-inner-gap: 6px;
}
.proj-form--modal {
  flex: 1;
  min-height: 0;
  gap: 0;
}
.proj-modal-body {
  flex: 1;
  min-height: 0;
  overflow-x: hidden;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: var(--proj-form-gap, 14px);
  scrollbar-width: none;
  -ms-overflow-style: none;
}
.proj-modal-body::-webkit-scrollbar {
  display: none;
}
.proj-modal--wide .proj-modal-head {
  flex-shrink: 0;
}
.proj-modal--wide .proj-modal-actions {
  flex-shrink: 0;
  margin-top: 0;
  padding-top: 14px;
  border-top: 1px solid var(--border-faint);
}
.proj-method-row {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.proj-method-btn {
  min-width: 52px;
  height: 30px;
  padding: 0 10px;
  border-radius: 8px;
  border: 1px solid var(--border-default);
  background: var(--surface-ghost);
  color: var(--text-accent);
  font: inherit;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}
.proj-method-btn.on {
  background: var(--surface-hover-strong);
  color: var(--text-heading);
}
.proj-mask {
  position: fixed;
  inset: 0;
  /* 须高于 MainLayout .shell-sidebar(50) */
  z-index: 200;
  background: var(--surface-modal-mask);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 20px;
}
.proj-modal {
  width: min(520px, 100%);
  max-height: 90vh;
  overflow: auto;
  border-radius: 14px;
  border: 1px solid var(--border-strong);
  background: linear-gradient(180deg, var(--surface-table-head) 0%, var(--surface-sticky-footer) 100%);
  padding: 16px;
  --proj-form-gap: 14px;
  --proj-field-inner-gap: 6px;
}
.proj-modal-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 12px;
  color: var(--text-heading);
  font-size: 18px;
  font-weight: 700;
}
.proj-modal-head-start {
  display: flex;
  align-items: center;
  gap: 16px;
  min-width: 0;
}
.proj-head-check {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
  white-space: nowrap;
  font-size: 13px;
  font-weight: 500;
  color: var(--text-secondary);
  cursor: pointer;
  user-select: none;
}
.proj-head-check span {
  white-space: nowrap;
}
.proj-head-check input {
  margin: 0;
  cursor: pointer;
}
.proj-close {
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
.proj-form {
  display: flex;
  flex-direction: column;
  gap: var(--proj-form-gap, 14px);
}
.proj-field {
  display: flex;
  flex-direction: column;
  gap: var(--proj-field-inner-gap, 6px);
}
.proj-field-label {
  font-size: 12px;
  color: var(--text-secondary);
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px;
}
.proj-req {
  color: var(--text-danger);
  font-weight: 800;
  text-decoration: none;
  cursor: help;
}
.proj-field.full {
  width: 100%;
}
.proj-textarea {
  width: 100%;
  box-sizing: border-box;
  padding: 9px 11px;
  border-radius: 10px;
  border: 1px solid var(--border-default);
  background: var(--surface-input-deep);
  color: var(--text-primary);
  font-size: 13px;
  resize: vertical;
  min-height: 88px;
}
.proj-modal-actions {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  margin-top: 14px;
}
.proj-modal-actions--headers {
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
}
.proj-modal-actions__end {
  display: flex;
  gap: 10px;
  margin-left: auto;
}
.proj-textarea--readonly {
  font-family: ui-monospace, Menlo, Consolas, monospace;
  font-size: 12px;
  line-height: 1.45;
  color: var(--text-secondary);
  cursor: default;
}
.proj-delete-modal {
  width: min(480px, 100%);
}
.proj-delete-modal__warn {
  margin: 0 0 12px;
  font-size: 14px;
  line-height: 1.55;
  color: var(--text-chat);
}
.proj-delete-modal__list {
  margin: 0 0 4px;
  padding: 8px 10px;
  list-style: none;
  border-radius: 10px;
  border: 1px solid var(--border-danger-soft);
  background: var(--surface-danger-subtle);
}
.proj-delete-modal__list li {
  display: flex;
  align-items: baseline;
  gap: 10px;
  padding: 4px;
  font-size: 13px;
  color: var(--text-chat);
}
.proj-delete-modal__list code {
  flex-shrink: 0;
  font-size: 12px;
  color: var(--text-accent-strong);
}
.proj-delete-modal__list span {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>

<style>
/* Teleport 到 body，需非 scoped */
.proj-toast {
  position: fixed;
  left: 50%;
  top: calc(var(--app-header-height) + 14px);
  transform: translateX(-50%);
  z-index: 10050;
  max-width: min(520px, calc(100vw - 32px));
  padding: 10px 16px;
  border-radius: 10px;
  border: 1px solid var(--border-accent);
  background: var(--surface-dropdown);
  color: var(--text-heading);
  font-size: 13px;
  line-height: 1.45;
  text-align: center;
  box-shadow: var(--shadow-modal);
  pointer-events: none;
}
.proj-toast--success {
  border-color: var(--border-success-banner);
  background: var(--surface-success-banner);
  color: var(--text-success-banner);
}
.proj-toast--error {
  border-color: var(--border-error-banner);
  background: var(--surface-error-banner);
  color: var(--text-error-banner);
}
</style>
