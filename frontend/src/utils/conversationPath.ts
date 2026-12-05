export type ConversationRef = {
  id: number
  purpose?: string
}

export function conversationPath(item: ConversationRef) {
  const purpose = item.purpose || 'interface'
  if (purpose === 'interface') {
    return `/interface-auto?mode=conversation&cid=${item.id}`
  }
  return `/chat/${purpose}?cid=${item.id}`
}
