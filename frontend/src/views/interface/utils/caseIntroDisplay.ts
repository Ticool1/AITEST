import { sanitizeAssistantIntro } from './assistantIntroSanitize'

const BRIEF_PLACEHOLDER_RE =
  /^(好的[，,。\s]*)?(用例已)?(生成|更新)?[，,。\s]*(见下方|如下|如下方|见下)(用例|卡片)?[。．.!~～\s]*$/i

/** 单条用例时去掉「逐条 / N 条」等多条话术，保留模型说的业务内容 */
function adaptIntroForSingleCase(intro: string): string {
  let text = intro
    .replace(/[，,~～\s]*逐条在下面[，,~～!！?？\s]*/g, '，在下方卡片里，')
    .replace(/[，,~～\s]*都拆在下面(?:啦|了)?[，,~～!！?？\s]*/g, '，在下方卡片里，')
    .replace(/下面逐条展开/g, '详情见下方卡片')
    .replace(/逐条看[、,]?\s*逐条存/g, '保存即可')
    .replace(/逐条看[、,]?\s*逐条保存/g, '保存即可')
    .replace(/每条都可以单独保存/g, '点保存即可')
    .replace(/一共\s*\d+\s*条(?:用例)?[，,：:\s]*/g, '')
    .replace(/帮你整理了\s*\d+\s*条(?:用例)?[，,：:\s]*/g, '')
    .replace(/[，,]{2,}/g, '，')
    .replace(/^[，,、\s]+|[，,、\s]+$/g, '')
    .trim()
  if (/逐条|都拆在|每条都|一共\s*\d+\s*条/.test(text)) {
    return '已按你的要求改好啦，详情在下方卡片里；满意就点保存，还要微调直接跟我说～'
  }
  return text || '已按你的要求改好啦，详情在下方卡片里；满意就点保存，还要微调直接跟我说～'
}

/** 用例卡片前的说明：模型文案过短或占位时补一句友好提示 */
export function buildCaseIntroDisplay(intro: string, caseCount: number): string {
  const n = Math.max(1, caseCount)
  const cleaned = sanitizeAssistantIntro(intro?.trim() || '', true)
  if (cleaned && !BRIEF_PLACEHOLDER_RE.test(cleaned) && cleaned.length > 14) {
    return n === 1 ? adaptIntroForSingleCase(cleaned) : cleaned
  }

  if (n === 1) {
    return '这条用例已经帮你改好啦，请求和探针结果都在卡片里；满意就点保存，还要微调直接跟我说～'
  }
  if (n <= 3) {
    return `帮你整理了 ${n} 条用例，下面逐条展开；每条都可以单独保存，想加边界场景或改断言随时喊我～`
  }
  return `一共 ${n} 条用例，都拆在下面啦；逐条看、逐条存就行，想加场景或改断言随时喊我～`
}
