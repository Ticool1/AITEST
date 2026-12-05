/** 公共参数化目录（供参数管理页展示） */

export type ParamApplyField = 'requestParams' | 'requestHeaders' | 'extractData' | 'assert'

export type ParamRuntime = 'probe' | 'debug'

export type SupportedParam = {
  id: string
  category: string
  syntax: string
  usage: string
  example: string
  fields: ParamApplyField[]
  runtime: Record<ParamRuntime, boolean>
}

export const SUPPORTED_PARAMS: SupportedParam[] = [
  {
    id: 'date-today',
    category: '日期',
    syntax: '${today}',
    usage: '当天，格式 yyyy-MM-dd',
    example: '"endDate": "${today}"',
    fields: ['requestParams'],
    runtime: { probe: true, debug: true },
  },
  {
    id: 'date-today-offset',
    category: '日期',
    syntax: '${today±Nd}',
    usage: '相对今天偏移 N 天，如 ${today-14d}、${today+3d}；亦支持 ±Nw（周）、±Nm（月，按 30 天）',
    example: '"startDate": "${today-14d}"',
    fields: ['requestParams'],
    runtime: { probe: true, debug: true },
  },
  {
    id: 'date-custom',
    category: '日期',
    syntax: '${date:...|format}',
    usage: '自定义日期表达式与输出格式，如 ${date:today-1d|%Y%m%d}',
    example: '"bizDate": "${date:today|%Y%m%d}"',
    fields: ['requestParams'],
    runtime: { probe: true, debug: true },
  },
  {
    id: 'datetime-now',
    category: '日期时间',
    syntax: '${now}',
    usage: '当前时间，默认 yyyy-MM-dd HH:mm:ss',
    example: '"createTime": "${now}"',
    fields: ['requestParams'],
    runtime: { probe: true, debug: true },
  },
  {
    id: 'datetime-now-format',
    category: '日期时间',
    syntax: '${now|format}',
    usage: '自定义时间格式，如 ${now|%Y%m%d%H%M%S}',
    example: '"ts": "${now|%Y%m%d%H%M%S}"',
    fields: ['requestParams'],
    runtime: { probe: true, debug: true },
  },
  {
    id: 'ts-ms',
    category: '时间戳',
    syntax: '${timestamp} / ${ts}',
    usage: '13 位毫秒时间戳，适合 requestId、createTime、防重单号',
    example: '"requestId": "${timestamp}"',
    fields: ['requestParams'],
    runtime: { probe: true, debug: true },
  },
  {
    id: 'ts-sec',
    category: '时间戳',
    syntax: '${timestamp_s}',
    usage: '10 位秒级 Unix 时间戳（旧接口）',
    example: '"time": "${timestamp_s}"',
    fields: ['requestParams'],
    runtime: { probe: true, debug: true },
  },
  {
    id: 'random-digits',
    category: '随机 / 唯一',
    syntax: '${random:N}',
    usage: 'N 位随机数字（首位非 0），如验证码后缀、订单尾号',
    example: '"code": "${random:6}"',
    fields: ['requestParams'],
    runtime: { probe: true, debug: true },
  },
  {
    id: 'random-alnum',
    category: '随机 / 唯一',
    syntax: '${randomStr:N}',
    usage: 'N 位大写字母+数字，碰撞概率低于纯数字',
    example: '"refNo": "${randomStr:10}"',
    fields: ['requestParams'],
    runtime: { probe: true, debug: true },
  },
  {
    id: 'uuid',
    category: '随机 / 唯一',
    syntax: '${uuid}',
    usage: '标准 UUID（含连字符），适合幂等键、traceId',
    example: '"idempotencyKey": "${uuid}"',
    fields: ['requestParams'],
    runtime: { probe: true, debug: true },
  },
  {
    id: 'uuid-nodash',
    category: '随机 / 唯一',
    syntax: '${uuid_nodash}',
    usage: '32 位十六进制 UUID（无连字符）',
    example: '"traceId": "${uuid_nodash}"',
    fields: ['requestParams'],
    runtime: { probe: true, debug: true },
  },
  {
    id: 'combo-prefix',
    category: '随机 / 唯一',
    syntax: '固定前缀 + 占位符',
    usage: '业务单号用前缀拼接随机段，勿为 RDR/ETHOCA/CDRN 等单独内置函数',
    example: '"orderNo": "RDR${random:8}" 或 "ETHOCA${randomStr:10}"',
    fields: ['requestParams'],
    runtime: { probe: true, debug: true },
  },
  {
    id: 'token-header',
    category: '鉴权',
    syntax: '{{变量名}} / ${变量名}（含 {{token}}、{{cookie}}）',
    usage: '请求头取值；变量名与登录 extract 的 key 一致，由执行引擎解析',
    example: '"Authorization": "Bearer {{access_token}}" 或 "Cookie": "{{cookie}}"',
    fields: ['requestHeaders'],
    runtime: { probe: true, debug: true },
  },
  {
    id: 'extract-var',
    category: '用例链',
    syntax: '${变量名}',
    usage: '引用前置用例 extract 出的变量',
    example: '"id": "${firstId}"',
    fields: ['requestParams'],
    runtime: { probe: false, debug: true },
  },
  {
    id: 'extract-rule',
    category: '用例链',
    syntax: '名: 路径',
    usage: '写在 extractData，多条用 ; 分隔',
    example: 'token: data.token; firstId: data.list[0].id',
    fields: ['extractData'],
    runtime: { probe: false, debug: true },
  },
  {
    id: 'precase',
    category: '用例链',
    syntax: 'preCase',
    usage: '前置用例库 ID，多个逗号分隔',
    example: '"preCase": "12,15"',
    fields: ['requestParams'],
    runtime: { probe: false, debug: true },
  },
  {
    id: 'assert-not-null',
    category: '断言取值',
    syntax: 'not_null',
    usage: '字段存在且不为 null',
    example: '"userId": "not_null"',
    fields: ['assert'],
    runtime: { probe: true, debug: true },
  },
  {
    id: 'assert-not-empty',
    category: '断言取值',
    syntax: 'not_empty',
    usage: '字符串非空，或数组/对象有内容',
    example: '"data": "not_empty"',
    fields: ['assert'],
    runtime: { probe: true, debug: true },
  },
  {
    id: 'assert-empty',
    category: '断言取值',
    syntax: 'empty',
    usage: '为空字符串或空集合',
    example: '"list": "empty"',
    fields: ['assert'],
    runtime: { probe: false, debug: true },
  },
  {
    id: 'assert-contains',
    category: '断言取值',
    syntax: 'contains',
    usage: '响应原文包含指定子串（键名固定为 contains）',
    example: '{ "contains": "success" }',
    fields: ['assert'],
    runtime: { probe: false, debug: true },
  },
]

export const FIELD_LABELS: Record<ParamApplyField, string> = {
  requestParams: '请求参数',
  requestHeaders: '请求头',
  extractData: '数据提取',
  assert: '响应断言',
}

export type ParamTableRow = SupportedParam & {
  showCategory: boolean
  categoryRowspan: number
}

export function buildParamTableRows(source: SupportedParam[] = SUPPORTED_PARAMS): ParamTableRow[] {
  const rows: ParamTableRow[] = []
  let i = 0
  while (i < source.length) {
    const category = source[i].category
    let j = i
    while (j < source.length && source[j].category === category) j++
    const span = j - i
    for (let k = i; k < j; k++) {
      rows.push({
        ...source[k],
        showCategory: k === i,
        categoryRowspan: span,
      })
    }
    i = j
  }
  return rows
}

/** 子序列模糊匹配：支持空格分词，每词可整词包含或按字符顺序匹配 */
export function fuzzyMatchParam(row: SupportedParam, keyword: string): boolean {
  const q = keyword.trim().toLowerCase()
  if (!q) return true
  const hay = [
    row.category,
    row.syntax,
    row.usage,
    row.example,
    row.id,
    ...row.fields.map((f) => FIELD_LABELS[f]),
    row.runtime.probe ? '探针' : '',
    row.runtime.debug ? '调试' : '',
  ]
    .join(' ')
    .toLowerCase()

  const tokens = q.split(/\s+/).filter(Boolean)
  return tokens.every((token) => {
    if (hay.includes(token)) return true
    let i = 0
    for (const c of token) {
      const idx = hay.indexOf(c, i)
      if (idx === -1) return false
      i = idx + 1
    }
    return true
  })
}

export function filterSupportedParams(keyword: string): SupportedParam[] {
  return SUPPORTED_PARAMS.filter((row) => fuzzyMatchParam(row, keyword))
}
