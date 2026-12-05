export const USERNAME_STORAGE_KEY = 'username'
export const AVATAR_URL_STORAGE_KEY = 'avatarUrl'

export type UserDisplayInfo = {
  username?: string
  name?: string
  avatar_url?: string
  is_admin?: boolean
  is_staff?: boolean
  is_superuser?: boolean
}

export const IS_ADMIN_STORAGE_KEY = 'isAdmin'

export function getStoredUsername(): string {
  return localStorage.getItem(USERNAME_STORAGE_KEY) || '未登录用户'
}

export function getStoredAvatarUrl(): string {
  return (localStorage.getItem(AVATAR_URL_STORAGE_KEY) || '').trim()
}

export function getStoredIsAdmin(): boolean {
  return localStorage.getItem(IS_ADMIN_STORAGE_KEY) === '1'
}

export function persistUserDisplay(user: UserDisplayInfo): void {
  const name = (user.name || user.username || '用户').trim()
  localStorage.setItem(USERNAME_STORAGE_KEY, name)
  const avatar = (user.avatar_url || '').trim()
  if (avatar) {
    localStorage.setItem(AVATAR_URL_STORAGE_KEY, avatar)
  } else {
    localStorage.removeItem(AVATAR_URL_STORAGE_KEY)
  }
  const isAdmin = !!(user.is_admin || user.is_staff || user.is_superuser)
  if (isAdmin) localStorage.setItem(IS_ADMIN_STORAGE_KEY, '1')
  else localStorage.removeItem(IS_ADMIN_STORAGE_KEY)
}

export function clearUserDisplay(): void {
  localStorage.removeItem(USERNAME_STORAGE_KEY)
  localStorage.removeItem(AVATAR_URL_STORAGE_KEY)
  localStorage.removeItem(IS_ADMIN_STORAGE_KEY)
}
