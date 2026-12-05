/**
 * 助手消息说明区清洗：不向用户展示字段规则、生成过程等技术铺垫。
 * 与 backend/apps/interface/assistant_reply_display.py 规则保持一致。
 */

const PROBE_INTRO_NOTES = [
  '已根据项目配置发起探针请求，并依据真实响应生成断言与响应结果摘要。',
  '已根据项目配置发起探针请求',
]

const TECH_LINE_RE =
  /responseAssert|responseSummary|requestParams|extractData|preCase|case-json|Header|Cookie|Bearer|字段规则|严格遵循|落库|OpenAPI|Swagger|Apifox|Postman|探针|平台注入|均为空\s*\{\}|内部约定|变量依赖|接口清单|不输出\s*case|未输出\s*case|无需输出|因为本轮|轻松闲聊|轻松互动|剥离|省略|典型请求|可执行|独立运行|无变量|按规范|合理默认|路径[、,]方法|各用例|根据您提供|根据你提供|文档.*生成|含路径|域名/i

const TECH_PREAMBLE_WHEN_HAS_CASES =
  /剥离|省略\s*Header|典型请求参数|可执行|独立运行|无变量依赖|变量依赖|按规范|合理默认|路径[、,]方法|各用例已|已为.{0,20}接口|生成.{0,12}用例|OpenAPI|Swagger|Apifox|根据您提供的|根据你提供的/i

const ALLOWED_BRIEF_INTRO =
  /^(好的[，,。\s]*)?(用例已)?(生成|更新)?[，,。\s]*(见下方|如下|如下方|见下)(用例|卡片)?[。．.!~～\s]*$/i

function stripMetaParens(text: string): string {
  return text
    .replace(/[（(][^）)]*不输出[^）)]*case-json[^）)]*[）)]/gi, '')
    .replace(/[（(][^）)]*case-json[^）)]*不输出[^）)]*[）)]/gi, '')
    .replace(/[（(][^）)]*本轮[^）)]*(?:闲聊|互动|寒暄)[^）)]*[）)]/gi, '')
}

function stripProbeIntroNote(intro: string): string {
  let text = intro
  for (const note of PROBE_INTRO_NOTES) {
    text = text.split(note).join('')
  }
  return text.replace(/\n{3,}/g, '\n\n').trim()
}

/** @param hasCases 是否附带 case-json 用例卡片 */
export function sanitizeAssistantIntro(intro: string, hasCases = false): string {
  let text = stripMetaParens(stripProbeIntroNote(intro.trim()))
  if (!text) return ''

  const lines = text.split('\n').filter((line) => {
    const t = line.trim()
    if (!t) return true
    return !TECH_LINE_RE.test(line)
  })
  text = lines.join('\n').replace(/\n{3,}/g, '\n\n').trim()
  if (!text) return ''

  if (!hasCases) return text

  if (TECH_PREAMBLE_WHEN_HAS_CASES.test(text)) return ''
  if (ALLOWED_BRIEF_INTRO.test(text)) return text
  if (text.includes('；') && TECH_LINE_RE.test(text)) return ''
  if (text.length > 48 && TECH_LINE_RE.test(text)) return ''
  return text
}

const CASE_JSON_BLOCK_RE = /```(?:case-json|json)\s*[\s\S]*?```/i

/** 流式/落库前：去掉 case-json 前的技术铺垫，保留代码块 */
export function scrubAssistantReplyText(content: string): string {
  const raw = (content || '').trim()
  if (!raw) return raw

  const blockMatch = CASE_JSON_BLOCK_RE.exec(raw)
  if (blockMatch?.index !== undefined) {
    const intro = raw.slice(0, blockMatch.index).trim()
    const tail = raw.slice(blockMatch.index).trim()
    const clean = sanitizeAssistantIntro(intro, true)
    return clean ? `${clean}\n\n${tail}` : tail
  }

  const start = raw.indexOf('{"cases"')
  if (start >= 0) {
    const intro = raw.slice(0, start).trim()
    const tail = raw.slice(start).trim()
    const clean = sanitizeAssistantIntro(intro, true)
    return clean ? `${clean}\n\n${tail}` : tail
  }

  return sanitizeAssistantIntro(raw, false)
}
