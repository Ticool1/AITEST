export type InterfaceConversation = {
  id: number
  title: string
  purpose?: string
  /** 侧边栏展示用项目名称（列表 API 返回） */
  projectName?: string
  project_name?: string
  updated_at: string
  /** 平台管理员（is_superuser）列表会返回所属用户展示名 */
  owner?: string
}

export type InterfaceMessageStatus = 'thinking' | 'streaming' | 'enriching' | 'done'

/** 助手流式：cases=隐藏 JSON 仅展示阶段与卡片；text=普通对话逐字输出 */
export type InterfaceMessageStreamMode = 'text' | 'cases'

import type { UserMessageDisplay } from './utils/buildImportFileMessage'

export type InterfaceMessage = {
  id: number
  role: 'user' | 'assistant'
  content: string
  created_at: string
  /** 助手消息：思考中 → 流式输出 → 完成 */
  status?: InterfaceMessageStatus
  streamMode?: InterfaceMessageStreamMode
  /** 用例生成/探针阶段提示（如「正在分析并生成用例…」） */
  streamStatusLabel?: string
  /** 用户消息：结构化展示（文字 + 导入附件卡片） */
  userDisplay?: UserMessageDisplay
}

export type InterfaceMode = 'create' | 'manage' | 'project' | 'params' | 'conversation'

/** 用例管理行（与后端 InterfaceTestCase 对齐） */
export type InterfaceTestCaseRow = {
  id: number
  project: string
  module: string
  moduleName: string
  debugStatus: 'pending' | 'passed' | 'failed'
  title: string
  url: string
  method: string
  bodyType: 'none' | 'json' | 'form-urlencoded' | 'form-data' | 'text'
  requestParams: string
  caseRequestHeaders: string
  responseAssert: string
  extractData: string
  preCase: string
  preSql: string
  postSql: string
  skipped: boolean
  waitSeconds: number
  conversationId?: number | null
  updatedBy?: string
  updatedAt?: string
}
