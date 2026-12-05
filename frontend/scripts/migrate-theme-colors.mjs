/**
 * 将 Vue 组件 scoped 样式中的硬编码色值替换为 tokens.css 语义变量。
 * 用法: node scripts/migrate-theme-colors.mjs [glob...]
 */
import { readFileSync, writeFileSync, readdirSync, statSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { dirname, join } from 'node:path'

const root = join(dirname(fileURLToPath(import.meta.url)), '..')

function walkVue(dir, out = []) {
  for (const name of readdirSync(dir)) {
    const p = join(dir, name)
    const st = statSync(p)
    if (st.isDirectory()) walkVue(p, out)
    else if (name.endsWith('.vue')) out.push(p)
  }
  return out
}

const replacements = [
  // gradients / surfaces (longer first)
  [
    'linear-gradient(180deg, rgba(6, 24, 42, 0.35) 0%, rgba(4, 18, 34, 0.55) 100%)',
    'var(--surface-sidebar)',
  ],
  [
    'linear-gradient(180deg, rgba(15, 47, 74, 0.75) 0%, rgba(8, 28, 50, 0.82) 100%)',
    'var(--surface-composer)',
  ],
  [
    'linear-gradient(180deg, rgba(15, 47, 74, 0.72) 0%, rgba(8, 28, 50, 0.82) 100%)',
    'var(--surface-glass)',
  ],
  [
    'linear-gradient(180deg, rgba(58, 216, 255, 0.92) 0%, rgba(21, 160, 207, 0.92) 100%)',
    'var(--accent-btn)',
  ],
  [
    'linear-gradient(155deg, rgba(10, 48, 42, 0.88) 0%, rgba(6, 28, 32, 0.96) 100%)',
    'var(--surface-save-done)',
  ],
  [
    'linear-gradient(155deg, rgba(10, 42, 64, 0.92) 0%, rgba(6, 24, 40, 0.96) 100%)',
    'var(--surface-save-pending)',
  ],
  // text
  ['#eaf6ff', 'var(--text-primary)'],
  ['#e8fbff', 'var(--text-heading)'],
  ['#d9f6ff', 'var(--text-heading)'],
  ['#b1d9e8', 'var(--text-secondary)'],
  ['#b8ecff', 'var(--text-accent)'],
  ['#58dbff', 'var(--text-accent-strong)'],
  ['#7fdfff', 'var(--text-table-head)'],
  ['#8ce7ff', 'var(--text-cyan-soft)'],
  ['#04202f', 'var(--text-on-accent)'],
  ['#ffb7b7', 'var(--text-danger-soft)'],
  ['#ffd0d0', 'var(--text-danger-soft)'],
  ['#ff9a9a', 'var(--text-danger)'],
  ['#ff9e9e', 'var(--text-danger)'],
  ['rgba(177, 217, 232, 0.92)', 'var(--text-secondary)'],
  ['rgba(177, 217, 232, 0.7)', 'var(--text-muted)'],
  ['rgba(177, 217, 232, 0.72)', 'var(--text-muted)'],
  ['rgba(180, 236, 255, 0.42)', 'var(--text-placeholder)'],
  ['rgba(180, 236, 255, 0.38)', 'var(--text-placeholder)'],
  ['rgba(220, 245, 255, 0.92)', 'var(--text-chat)'],
  ['rgba(220, 245, 255, 0.9)', 'var(--text-chat)'],
  ['rgba(220, 245, 255, 0.88)', 'var(--text-chat)'],
  // borders
  ['rgba(94, 205, 255, 0.08)', 'var(--border-ghost)'],
  ['rgba(94, 205, 255, 0.12)', 'var(--border-subtle)'],
  ['rgba(94, 205, 255, 0.16)', 'var(--border-faint)'],
  ['rgba(94, 205, 255, 0.22)', 'var(--border-default)'],
  ['rgba(94, 205, 255, 0.24)', 'var(--border-default)'],
  ['rgba(94, 205, 255, 0.26)', 'var(--border-default)'],
  ['rgba(94, 205, 255, 0.28)', 'var(--border-default)'],
  ['rgba(94, 205, 255, 0.32)', 'var(--border-strong)'],
  ['rgba(94, 205, 255, 0.35)', 'var(--border-strong)'],
  ['rgba(94, 205, 255, 0.38)', 'var(--border-strong)'],
  ['rgba(94, 205, 255, 0.45)', 'var(--border-accent)'],
  ['rgba(88, 219, 255, 0.42)', 'var(--border-accent)'],
  ['rgba(88, 219, 255, 0.46)', 'var(--border-accent-hover)'],
  ['rgba(88, 219, 255, 0.55)', 'var(--border-accent-hover)'],
  ['rgba(88, 219, 255, 0.6)', 'var(--border-accent-hover)'],
  ['rgba(88, 219, 255, 0.65)', 'var(--border-accent-hover)'],
  ['rgba(88, 219, 255, 0.4)', 'var(--border-accent)'],
  ['rgba(239, 68, 68, 0.22)', 'var(--border-danger-soft)'],
  ['rgba(239, 68, 68, 0.34)', 'var(--border-danger-soft)'],
  ['rgba(239, 68, 68, 0.38)', 'var(--border-danger)'],
  ['rgba(239, 68, 68, 0.42)', 'var(--border-danger)'],
  ['rgba(239, 68, 68, 0.52)', 'var(--danger-hover-border)'],
  ['rgba(239, 68, 68, 0.58)', 'var(--danger-hover-border)'],
  // surfaces
  ['rgba(8, 34, 53, 0.64)', 'var(--surface-input)'],
  ['rgba(8, 34, 53, 0.55)', 'var(--surface-btn-icon)'],
  ['rgba(8, 34, 53, 0.5)', 'var(--surface-ghost)'],
  ['rgba(8, 34, 53, 0.45)', 'var(--surface-ghost)'],
  ['rgba(8, 34, 53, 0.4)', 'var(--surface-ghost)'],
  ['rgba(8, 34, 53, 0.95)', 'var(--surface-input-overlay)'],
  ['rgba(8, 28, 50, 0.52)', 'var(--surface-table-wrap)'],
  ['rgba(10, 42, 66, 0.96)', 'var(--surface-table-head)'],
  ['rgba(10, 42, 66, 0.98)', 'var(--surface-table-deep)'],
  ['rgba(29, 214, 255, 0.06)', 'var(--surface-hover)'],
  ['rgba(29, 214, 255, 0.1)', 'var(--surface-hover-strong)'],
  ['rgba(29, 214, 255, 0.12)', 'var(--surface-hover-strong)'],
  ['rgba(40, 12, 18, 0.35)', 'var(--surface-danger-subtle)'],
  ['rgba(70, 18, 24, 0.34)', 'var(--surface-danger-btn)'],
  ['rgba(239, 68, 68, 0.14)', 'var(--danger-hover-bg)'],
  ['rgba(239, 68, 68, 0.2)', 'var(--danger-solid-hover)'],
  ['rgba(8, 32, 54, 0.98)', 'var(--surface-sticky-footer)'],
  ['rgba(10, 42, 66, 0.95)', 'var(--surface-toast)'],
  ['rgba(6, 22, 40, 0.96)', 'var(--surface-checkbox)'],
  ['#34d4ff', 'var(--accent)'],
  ['#6ee8b0', 'var(--text-success)'],
  ['#fff', 'var(--text-bright)'],
  ['#ffffff', 'var(--text-bright)'],
  // shadows / misc
  ['0 14px 36px rgba(0, 0, 0, 0.35), inset 0 1px 0 rgba(255, 255, 255, 0.05)', 'var(--shadow-composer)'],
  ['0 24px 48px rgba(0, 0, 0, 0.45)', 'var(--shadow-modal)'],
  ['0 8px 24px rgba(0, 0, 0, 0.35)', 'var(--shadow-thumb)'],
  ['0 14px 36px rgba(0, 0, 0, 0.55)', 'var(--shadow-composer)'],
  ['rgba(1, 10, 20, 0.55)', 'var(--surface-modal-mask)'],
  ['linear-gradient(180deg, #3ad8ff 0%, #15a0cf 100%)', 'var(--accent-btn)'],
  ['linear-gradient(135deg, #2ee7ff, #1fa7ff)', 'var(--accent-btn)'],
  ['rgba(7, 28, 46, 0.78)', 'var(--surface-input-deep)'],
  ['rgba(8, 34, 53, 0.48)', 'var(--surface-ghost)'],
  ['rgba(8, 34, 53, 0.75)', 'var(--surface-input)'],
  ['rgba(8, 34, 53, 0.92)', 'var(--surface-input-overlay)'],
  ['rgba(6, 22, 40, 0.45)', 'var(--surface-ghost)'],
  ['rgba(6, 22, 40, 0.97)', 'var(--surface-input-overlay)'],
  ['rgba(94, 205, 255, 0.14)', 'var(--border-faint)'],
  ['rgba(94, 205, 255, 0.18)', 'var(--border-spinner)'],
  ['rgba(239, 68, 68, 0.16)', 'var(--danger-hover-bg)'],
  ['rgba(177, 217, 232, 0.88)', 'var(--text-secondary)'],
  ['rgba(177, 217, 232, 0.9)', 'var(--text-secondary)'],
  ['rgba(142, 202, 224, 0.9)', 'var(--text-label)'],
  ['rgba(142, 202, 224, 0.85)', 'var(--text-label)'],
  ['rgba(88, 219, 255, 0.28)', 'var(--border-default)'],
  ['rgba(88, 219, 255, 0.45)', 'var(--border-accent)'],
  ['rgba(88, 219, 255, 0.7)', 'var(--border-accent-hover)'],
  ['rgba(88, 219, 255, 0.92)', 'var(--text-accent-strong)'],
  ['#c9f1ff', 'var(--text-heading)'],
  ['#ffc9c9', 'var(--text-error-banner)'],
  ['rgba(90, 20, 28, 0.35)', 'var(--surface-error-banner)'],
  ['rgba(255, 138, 138, 0.35)', 'var(--border-error-banner)'],
  ['rgba(58, 216, 255, 0.95)', 'var(--accent-strong)'],
  ['text-shadow: 0 0 24px rgba(61, 212, 255, 0.35)', 'text-shadow: 0 0 24px var(--accent-glow)'],
  ['text-shadow: 0 0 20px rgba(29, 214, 255, 0.35)', 'text-shadow: 0 0 20px var(--accent-shadow)'],
  ['text-shadow: 0 0 18px rgba(61, 212, 255, 0.35)', 'text-shadow: 0 0 18px var(--accent-glow)'],
  // uiauto palette → semantic tokens
  ['#67e8ff', 'var(--text-accent-strong)'],
  ['#a8c3d6', 'var(--text-muted)'],
  ['#98b6c7', 'var(--text-muted)'],
  ['#d6edf8', 'var(--text-secondary)'],
  ['#e8faff', 'var(--text-primary)'],
  ['#bdefff', 'var(--text-accent)'],
  ['#67f7b0', 'var(--text-success)'],
  ['#ff9bae', 'var(--text-danger)'],
  ['#032436', 'var(--text-on-accent)'],
  ['rgba(103, 232, 255, 0.2)', 'var(--border-default)'],
  ['rgba(103, 232, 255, 0.22)', 'var(--border-default)'],
  ['rgba(103, 232, 255, 0.16)', 'var(--border-faint)'],
  ['rgba(103, 232, 255, 0.14)', 'var(--border-faint)'],
  ['rgba(103, 232, 255, 0.28)', 'var(--border-strong)'],
  ['rgba(103, 232, 255, 0.35)', 'var(--border-strong)'],
  ['rgba(2, 18, 32, 0.76)', 'var(--surface-input-deep)'],
  ['rgba(4, 24, 40, 0.98)', 'var(--surface-table-deep)'],
  ['rgba(3, 22, 38, 0.52)', 'var(--surface-table-wrap)'],
  ['rgba(3, 22, 38, 0.62)', 'var(--surface-table-wrap)'],
  ['rgba(3, 18, 32, 0.55)', 'var(--surface-ghost)'],
  ['rgba(8, 31, 49, 0.68)', 'var(--surface-input)'],
  ['rgba(0, 8, 16, 0.62)', 'var(--surface-modal-mask)'],
  ['rgba(103, 232, 255, 0.12)', 'var(--surface-hover-strong)'],
  ['rgba(103, 232, 255, 0.16)', 'var(--surface-hover-strong)'],
  ['rgba(46, 231, 255, 0.28)', 'var(--border-accent)'],
  ['rgba(46, 231, 255, 0.8)', 'var(--border-accent-hover)'],
  ['rgba(46, 231, 255, 0.18)', 'var(--focus-ring)'],
  ['rgba(255, 113, 138, 0.45)', 'var(--border-danger)'],
  ['rgba(80, 16, 32, 0.68)', 'var(--surface-danger-btn)'],
  // functional module — remaining dark-palette literals
  ['#e8f4ff', 'var(--text-primary)'],
  ['#c5d9ea', 'var(--text-secondary)'],
  ['#9ec5de', 'var(--text-muted)'],
  ['#7dd3fc', 'var(--link-color)'],
  ['#38bdf8', 'var(--link-hover)'],
  ['#93c5fd', 'var(--text-accent)'],
  ['#8fb4c8', 'var(--text-muted)'],
  ['#7a9aaa', 'var(--text-muted)'],
  ['#b8d4e8', 'var(--text-secondary)'],
  ['#a8f0ff', 'var(--text-accent)'],
  ['#d7f3ff', 'var(--text-primary)'],
  ['#c8e8f8', 'var(--text-secondary)'],
  ['#a8f0d8', 'var(--text-success)'],
  ['#6a8fa3', 'var(--text-muted)'],
  ['#a8c8d8', 'var(--text-muted)'],
  ['#4a6a7a', 'var(--text-muted)'],
  ['#fca5a5', 'var(--text-danger-soft)'],
  ['#fcd34d', 'var(--text-warning)'],
  ['#86efac', 'var(--text-success)'],
  ['rgba(8, 20, 36, 0.55)', 'var(--surface-code-block)'],
  ['rgba(12, 28, 48, 0.95)', 'var(--surface-table-head)'],
  ['rgba(103, 232, 255, 0.04)', 'var(--surface-hover)'],
  ['rgba(103, 232, 255, 0.06)', 'var(--surface-hover)'],
  ['rgba(103, 232, 255, 0.08)', 'var(--surface-hover)'],
  ['rgba(103, 232, 255, 0.1)', 'var(--surface-hover-strong)'],
  ['rgba(2, 18, 32, 0.45)', 'var(--surface-ghost)'],
  ['rgba(2, 18, 32, 0.5)', 'var(--surface-ghost)'],
  ['rgba(8, 22, 36, 0.92)', 'var(--surface-table-wrap)'],
  ['rgba(6, 18, 30, 0.55)', 'var(--surface-table-deep)'],
  ['rgba(6, 18, 30, 0.85)', 'var(--surface-sticky-footer)'],
  ['rgba(6, 16, 28, 0.35)', 'var(--surface-summary)'],
  ['rgba(3, 18, 32, 0.35)', 'var(--surface-ghost)'],
  ['rgba(3, 18, 32, 0.45)', 'var(--surface-ghost)'],
  ['rgba(3, 22, 38, 0.72)', 'var(--surface-table-deep)'],
  ['rgba(8, 31, 49, 0.55)', 'var(--surface-input)'],
  ['rgba(37, 99, 235, 0.18)', 'var(--surface-picker-active)'],
  ['rgba(37, 99, 235, 0.25)', 'var(--surface-picker-active)'],
  ['rgba(37, 99, 235, 0.35)', 'var(--surface-sidebar-active)'],
  ['rgba(103, 232, 255, 0.15)', 'var(--border-faint)'],
  ['rgba(103, 232, 255, 0.18)', 'var(--border-spinner)'],
  ['rgba(103, 232, 255, 0.25)', 'var(--border-default)'],
  ['rgba(59, 130, 246, 0.25)', 'var(--surface-picker-active)'],
  ['rgba(255, 255, 255, 0.75)', 'var(--text-secondary)'],
]

const dirs = process.argv.slice(2).length
  ? process.argv.slice(2).map((d) => join(root, d))
  : [join(root, 'src/views/interface'), join(root, 'src/views/uiauto')]

const files = dirs.flatMap((d) => walkVue(d))

let totalFiles = 0
let totalReplacements = 0

for (const file of files) {
    let content = readFileSync(file, 'utf8')
    let fileCount = 0
    for (const [from, to] of replacements) {
      const parts = content.split(from)
      if (parts.length > 1) {
        fileCount += parts.length - 1
        content = parts.join(to)
      }
    }
    if (fileCount > 0) {
      writeFileSync(file, content)
      totalFiles += 1
      totalReplacements += fileCount
      console.log(`${file.replace(root + '/', '')}: ${fileCount} replacements`)
    }
}

console.log(`Done. ${totalReplacements} replacements in ${totalFiles} files.`)
