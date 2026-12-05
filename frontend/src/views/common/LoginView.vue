<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import http, { apiErrorMessage } from '../../api/http'
import ThemeToggle from '../../components/ThemeToggle.vue'
import { persistUserDisplay } from '../../utils/userDisplay'

const route = useRoute()
const router = useRouter()
const username = ref('admin')
const password = ref('')
const err = ref('')
const larkWaiting = ref(false)
let larkTimer = 0

const stopLarkWait = () => {
  larkWaiting.value = false
  if (larkTimer) {
    window.clearInterval(larkTimer)
    larkTimer = 0
  }
}

const resolveNextPath = () => {
  const raw = route.query.next
  const next = String(Array.isArray(raw) ? raw[0] : raw || '').trim()
  if (next.startsWith('/') && !next.startsWith('//')) return next
  const pending = sessionStorage.getItem('post_login_next') || ''
  if (pending.startsWith('/') && !pending.startsWith('//')) return pending
  return '/home'
}

const goAfterLogin = () => {
  const next = resolveNextPath()
  sessionStorage.removeItem('post_login_next')
  router.replace(next)
}

const finishLogin = (data: { access_token?: string; user?: { username?: string; avatar_url?: string } }) => {
  localStorage.setItem('token', data.access_token || '')
  persistUserDisplay({
    username: data?.user?.username || username.value.trim(),
    avatar_url: data?.user?.avatar_url || '',
  })
  goAfterLogin()
}

const larkLogin = async () => {
  err.value = ''
  stopLarkWait()
  const popup = window.open('', 'feishu-auth', 'width=520,height=760')
  try {
    const { data } = await http.post<{ pending_id: string; verification_url: string }>(
      '/api/v1/auth/lark/start',
    )
    if (popup) popup.location.href = data.verification_url
    else window.open(data.verification_url, '_blank', 'noopener')
    larkWaiting.value = true
    larkTimer = window.setInterval(async () => {
      try {
        const res = await http.post('/api/v1/auth/lark/poll', { pending_id: data.pending_id })
        if (res.status === 202 || res.data?.state === 'pending') return
        stopLarkWait()
        popup?.close()
        finishLogin(res.data)
      } catch (e: unknown) {
        stopLarkWait()
        popup?.close()
        err.value = apiErrorMessage(e, '飞书授权失败')
      }
    }, 2000)
  } catch (e: unknown) {
    popup?.close()
    stopLarkWait()
    err.value = apiErrorMessage(e, '飞书登录失败')
  }
}

const login = async () => {
  err.value = ''
  try {
    const { data } = await http.post('/api/v1/auth/admin-login', {
      username: username.value.trim(),
      password: password.value,
    })
    finishLogin(data)
  } catch (e: unknown) {
    err.value = apiErrorMessage(e, '登录失败')
  }
}

onBeforeUnmount(() => {
  stopLarkWait()
})

onMounted(() => {
  const raw = route.query.next
  const next = String(Array.isArray(raw) ? raw[0] : raw || '').trim()
  if (next.startsWith('/') && !next.startsWith('//')) {
    sessionStorage.setItem('post_login_next', next)
  }
})
</script>

<template>
  <div class="login-page">
    <div class="login-top-bar">
      <ThemeToggle />
    </div>
    <div class="login-card">
      <div class="login-brand">
        <span class="brand-mark">AITest</span><span class="brand-suffix">Site</span>
      </div>

      <p v-if="err" class="login-err" role="alert">{{ err }}</p>

      <div class="field-group">
        <label class="field-label" for="login-user">账号</label>
        <div class="input-shell">
          <span class="input-icon" aria-hidden="true">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
              <path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2" />
              <circle cx="12" cy="7" r="4" />
            </svg>
          </span>
          <input
            id="login-user"
            v-model="username"
            type="text"
            class="field-input"
            autocomplete="username"
            placeholder="请输入用户名"
          />
        </div>
      </div>

      <div class="field-group">
        <label class="field-label" for="login-pass">密码</label>
        <div class="input-shell">
          <span class="input-icon" aria-hidden="true">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
              <rect x="3" y="11" width="18" height="11" rx="2" ry="2" />
              <path d="M7 11V7a5 5 0 0 1 10 0v4" />
            </svg>
          </span>
          <input
            id="login-pass"
            v-model="password"
            type="password"
            class="field-input"
            autocomplete="current-password"
            placeholder="请输入密码"
            @keyup.enter="login"
          />
        </div>
      </div>

      <div class="login-actions">
        <button type="button" class="btn-primary" :disabled="larkWaiting" @click="login">登录</button>
        <button type="button" class="btn-secondary" :disabled="larkWaiting" @click="larkLogin">
          {{ larkWaiting ? '等待授权' : '飞书登录' }}
        </button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.login-page {
  min-height: 100vh;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: clamp(20px, 4vw, 48px);
  background: var(--gradient-login-page);
  position: relative;
}

.login-top-bar {
  position: absolute;
  top: 22px;
  right: 22px;
}

.login-card {
  width: 100%;
  max-width: 420px;
  padding: 40px 36px 36px;
  border-radius: 20px;
  background: var(--surface-login-card);
  border: 1px solid var(--border-accent);
  box-shadow: var(--shadow-login);
  backdrop-filter: blur(12px);
}

.login-brand {
  margin: 0 0 28px;
  font-size: 2rem;
  font-weight: 800;
  font-style: italic;
  letter-spacing: 0.02em;
  line-height: 1.15;
  text-align: center;
}
.brand-mark {
  color: var(--text-brand);
  text-shadow: 0 0 20px var(--accent-glow);
}
[data-theme='light'] .brand-mark {
  text-shadow: none;
}
.brand-suffix {
  color: var(--text-heading);
  margin-left: 2px;
}

.login-err {
  margin: 0 0 18px;
  padding: 11px 14px;
  border-radius: 10px;
  font-size: 14px;
  color: var(--text-error-banner);
  background: var(--surface-error-banner);
  border: 1px solid var(--border-error-banner);
}

.field-group {
  margin-bottom: 20px;
}
.field-group:last-of-type {
  margin-bottom: 26px;
}
.field-label {
  display: block;
  margin-bottom: 8px;
  font-size: 13px;
  font-weight: 600;
  color: var(--text-label);
  letter-spacing: 0.04em;
}

.input-shell {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 4px 4px 4px 14px;
  border-radius: 12px;
  border: 1px solid var(--border-default);
  background: var(--surface-login-input);
  transition:
    border-color 0.2s ease,
    box-shadow 0.2s ease;
}
.input-shell:focus-within {
  border-color: var(--border-accent-hover);
  box-shadow: var(--focus-ring-shadow);
}

.input-icon {
  flex-shrink: 0;
  width: 22px;
  height: 22px;
  color: var(--text-icon);
}
.input-icon svg {
  width: 22px;
  height: 22px;
  display: block;
}

.field-input {
  flex: 1;
  min-width: 0;
  margin: 0;
  padding: 12px 12px 12px 0;
  border: none;
  background: transparent;
  color: var(--text-primary);
  font-size: 16px;
  outline: none;
}
.field-input::placeholder {
  color: var(--text-placeholder);
}

.login-actions {
  display: flex;
  flex-direction: row;
  align-items: stretch;
  gap: 12px;
}

.btn-primary {
  flex: 1;
  min-width: 0;
  padding: 14px 20px;
  border: none;
  border-radius: 999px;
  font-size: 16px;
  font-weight: 800;
  letter-spacing: 0.12em;
  cursor: pointer;
  color: var(--text-on-accent);
  background: var(--accent-btn);
  box-shadow: var(--shadow-btn-primary);
  transition:
    transform 0.18s ease,
    box-shadow 0.18s ease,
    filter 0.18s ease;
}
.btn-primary:hover {
  transform: translateY(-2px);
  box-shadow: var(--shadow-btn-primary-hover);
  filter: none;
  background: var(--accent-btn-hover, var(--accent-strong));
}

.btn-secondary {
  flex: 0 0 auto;
  padding: 14px 16px;
  border-radius: 999px;
  font-size: 14px;
  font-weight: 700;
  cursor: pointer;
  color: var(--text-accent);
  background: var(--surface-ghost);
  border: 1px solid var(--border-accent);
}
.btn-secondary:disabled,
.btn-primary:disabled {
  cursor: progress;
  opacity: 0.7;
  transform: none;
}

</style>
