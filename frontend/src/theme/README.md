# 全站主题架构

## 原则

1. **颜色只定义在** `src/styles/tokens.css`（`:root` + `[data-theme=light]` 为浅色默认；`[data-theme=dark]` 为深色）。
2. **组件只用语义变量**：`var(--text-primary)`、`var(--surface-card)` 等，禁止在 `.vue` 里写死 `#hex` / `rgba`（渐变、阴影优先用已有 `--shadow-*`、`--surface-*`）。
3. **切换入口**：`ThemeToggle` + `useTheme()`；持久化键 `localStorage['aitestsite-theme']`；未写入时默认浅色（`DEFAULT_THEME = 'light'`）。
4. **首屏防闪**：`index.html` 内联脚本 + `main.ts` 中 `initTheme()`。

## 文件职责

| 文件 | 职责 |
|------|------|
| `constants.ts` | 存储键、默认主题 |
| `applyTheme.ts` | 读写 `data-theme`、localStorage |
| `toggleTheme.ts` | View Transitions 圆形扩散动画 |
| `composables/useTheme.ts` | Vue 侧响应式状态 |
| `styles/tokens.css` | 设计令牌（唯一色板源） |
| `styles/theme-transition.css` | 过渡动画 CSS |
| `styles/app.css` | 全局布局/组件类，引用 tokens |

## 新增页面/组件

- 布局色：用 `app.css` 已有类（`.home-page`、`.glass-panel`、`.app-header` 等）。
- 局部样式：映射到最接近的 token；缺 token 时**先加 token** 再引用。
- 批量迁移历史硬编码：`node scripts/migrate-theme-colors.mjs`（可选目录参数）。

## 扩展浅色

只需改 `tokens.css` 中 `[data-theme='light']` 块，无需改业务组件。
