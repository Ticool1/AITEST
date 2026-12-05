const raw = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.trim()

/**
 * 开发环境：始终走同源 `/api`，由 Vite 代理到 Django（见 vite.config.ts），避免
 * `.env` 里 VITE_API_BASE_URL=http://127.0.0.1:8000 导致浏览器直连、CORS 与
 *「控制面挂了就 Network Error」等问题。代理目标仍读 VITE_API_BASE_URL。
 *
 * 生产构建：必须配置 VITE_API_BASE_URL（无尾斜杠）。
 */
if (!import.meta.env.DEV && !raw) {
  throw new Error(
    '生产构建缺少环境变量 VITE_API_BASE_URL：请在项目根目录 .env 中配置，例如 VITE_API_BASE_URL=https://api.example.com',
  )
}

export const apiBaseURL = import.meta.env.DEV ? '' : (raw as string)
