<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'

export type InlinePickerOption = string | { value: string; label: string }

const props = withDefaults(
  defineProps<{
    modelValue: string
    options: InlinePickerOption[]
    placeholder?: string
    clearLabel?: string
    disabled?: boolean
    variant?: 'hero' | 'compact' | 'inline'
    placement?: 'bottom' | 'top'
    ariaLabel?: string
    open?: boolean
    emptyHint?: string
  }>(),
  {
    placeholder: '请选择',
    disabled: false,
    variant: 'hero',
    placement: 'bottom',
    ariaLabel: '',
    emptyHint: '',
  },
)

const emit = defineEmits<{
  'update:modelValue': [value: string]
  'update:open': [open: boolean]
  change: [value: string]
  open: []
}>()

const rootRef = ref<HTMLElement | null>(null)
const triggerRef = ref<HTMLButtonElement | null>(null)
const listRef = ref<HTMLElement | null>(null)
const menuOpen = ref(false)
const listPositionStyle = ref<Record<string, string>>({})

const isControlled = computed(() => props.open !== undefined)

watch(
  () => props.open,
  (v) => {
    if (!isControlled.value) return
    menuOpen.value = Boolean(v)
  },
  { immediate: true },
)

watch(menuOpen, (open) => {
  if (isControlled.value) emit('update:open', open)
  if (open) {
    emit('open')
    void nextTick(() => {
      updateListPosition()
      bindPositionListeners()
      requestAnimationFrame(() => {
        updateListPosition()
        requestAnimationFrame(updateListPosition)
      })
    })
  } else {
    unbindPositionListeners()
  }
})

const listGapPx = computed(() => {
  if (props.variant === 'inline') return 4
  return props.variant === 'compact' ? 4 : 6
})

const listMinWidthPx = computed(() => (props.variant === 'inline' ? 88 : 120))

const normalizedOptions = computed(() =>
  props.options.map((o) => (typeof o === 'string' ? { value: o, label: o } : o)),
)

const displayLabel = computed(() => {
  const v = props.modelValue.trim()
  if (v) {
    const hit = normalizedOptions.value.find((o) => o.value === v)
    return hit?.label ?? v
  }
  if (props.clearLabel) return props.clearLabel
  if (props.disabled && !normalizedOptions.value.length && props.emptyHint) return props.emptyHint
  return props.placeholder
})

const isPlaceholder = computed(() => !props.modelValue.trim())

const updateListPosition = () => {
  const useRoot = props.variant === 'inline'
  const anchor = (useRoot ? rootRef.value : null) ?? triggerRef.value ?? rootRef.value
  if (!anchor) return
  const rect = anchor.getBoundingClientRect()
  const listHeight = listRef.value?.offsetHeight ?? 0
  const gap = listGapPx.value
  const widthPx = useRoot ? rect.width : Math.max(rect.width, listMinWidthPx.value)
  const base = {
    position: 'fixed',
    left: `${rect.left}px`,
    width: `${widthPx}px`,
    zIndex: '10000',
  }
  if (props.placement === 'top') {
    listPositionStyle.value = {
      ...base,
      top: `${Math.max(8, rect.top - gap - listHeight)}px`,
    }
  } else {
    listPositionStyle.value = {
      ...base,
      top: `${rect.bottom + gap}px`,
    }
  }
}

const bindPositionListeners = () => {
  window.addEventListener('scroll', updateListPosition, true)
  window.addEventListener('resize', updateListPosition)
}

const unbindPositionListeners = () => {
  window.removeEventListener('scroll', updateListPosition, true)
  window.removeEventListener('resize', updateListPosition)
}

const toggle = () => {
  if (props.disabled) return
  menuOpen.value = !menuOpen.value
}

const pick = (value: string) => {
  emit('update:modelValue', value)
  emit('change', value)
  menuOpen.value = false
}

const containsTarget = (target: EventTarget | null) => {
  if (!(target instanceof Node)) return false
  return Boolean(rootRef.value?.contains(target) || listRef.value?.contains(target))
}

const onDocumentClick = (e: MouseEvent) => {
  if (!menuOpen.value) return
  if (containsTarget(e.target)) return
  menuOpen.value = false
}

watch(
  () => props.disabled,
  (d) => {
    if (d) menuOpen.value = false
  },
)

onMounted(() => document.addEventListener('click', onDocumentClick))
onBeforeUnmount(() => {
  document.removeEventListener('click', onDocumentClick)
  unbindPositionListeners()
})
</script>

<template>
  <div
    ref="rootRef"
    class="inline-picker"
    :class="[
      `inline-picker--${variant}`,
      `inline-picker--placement-${placement}`,
      { 'is-open': menuOpen, 'is-disabled': disabled },
    ]"
  >
    <button
      ref="triggerRef"
      type="button"
      class="inline-picker-trigger"
      :disabled="disabled"
      :aria-expanded="menuOpen"
      :aria-label="ariaLabel || undefined"
      aria-haspopup="listbox"
      @click.stop="toggle"
    >
      <span class="inline-picker-value" :class="{ 'is-placeholder': isPlaceholder }">{{ displayLabel }}</span>
      <span class="inline-picker-caret" aria-hidden="true">▾</span>
    </button>
    <Teleport to="body">
      <ul
        v-if="menuOpen"
        ref="listRef"
        class="inline-picker-list app-scrollbar"
        :class="`inline-picker-list--${variant}`"
        :style="listPositionStyle"
        role="listbox"
        @click.stop
      >
        <li v-if="clearLabel" role="presentation">
          <button
            type="button"
            class="inline-picker-option"
            role="option"
            :class="{ active: !modelValue.trim() }"
            :aria-selected="!modelValue.trim()"
            @click.stop="pick('')"
          >
            {{ clearLabel }}
          </button>
        </li>
        <li v-for="opt in normalizedOptions" :key="opt.value" role="presentation">
          <button
            type="button"
            class="inline-picker-option"
            role="option"
            :class="{ active: modelValue === opt.value }"
            :aria-selected="modelValue === opt.value"
            @click.stop="pick(opt.value)"
          >
            {{ opt.label }}
          </button>
        </li>
      </ul>
    </Teleport>
  </div>
</template>

<style scoped>
.inline-picker {
  position: relative;
  z-index: 1;
  width: 100%;
  box-sizing: border-box;
  border-radius: 12px;
  border: 1px solid var(--border-default);
  background: var(--surface-picker-field);
  transition:
    border-color 0.2s ease,
    box-shadow 0.2s ease;
}
.inline-picker--compact {
  border-radius: 10px;
  background: var(--surface-input);
  backdrop-filter: none;
}
.inline-picker.is-open {
  z-index: 40;
  border-color: var(--border-accent-hover);
  box-shadow: 0 0 0 3px var(--surface-hover-strong);
}
.inline-picker--compact.is-open {
  /* 筛选项行内不使用外扩阴影，避免展开/收起时撑高整行 */
  box-shadow: none;
}
.inline-picker--inline {
  display: inline-flex;
  width: auto;
  min-width: 60px;
  vertical-align: baseline;
  border-radius: 6px;
  border: 1px solid transparent;
  background: transparent;
  line-height: 1.45;
  transition:
    border-color 0.15s ease,
    background-color 0.15s ease;
}
.inline-picker--inline:hover:not(.is-disabled):not(.is-open) {
  border-color: var(--border-default);
  background: var(--surface-hover);
}
.inline-picker--inline.is-open {
  border-color: var(--border-default);
  background: var(--surface-ghost);
  box-shadow: none;
}
.inline-picker--inline .inline-picker-trigger {
  width: 100%;
  min-width: 60px;
  padding: 0 10px;
  gap: 6px;
  font-size: inherit;
  line-height: inherit;
  color: inherit;
  font-weight: inherit;
  justify-content: center;
}
.inline-picker--inline .inline-picker-value {
  flex: 0 1 auto;
  text-align: center;
  min-width: 1.25em;
}
.inline-picker--inline .inline-picker-caret {
  font-size: 11px;
  line-height: 1;
  opacity: 0.72;
}
.inline-picker--placement-top .inline-picker-caret {
  transform: rotate(180deg);
}
.inline-picker--placement-top.is-open .inline-picker-caret {
  transform: rotate(0deg);
}
.inline-picker.is-disabled {
  opacity: 0.55;
}
.inline-picker-trigger {
  width: 100%;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 14px 16px;
  border: none;
  background: transparent;
  color: var(--text-primary);
  font-size: 12px;
  text-align: left;
  cursor: pointer;
}
.inline-picker--compact .inline-picker-trigger {
  height: 100%;
  min-height: 0;
  padding: 0 12px;
  font-size: 12px;
  line-height: 20px;
}
.inline-picker.is-disabled .inline-picker-trigger {
  cursor: not-allowed;
}
.inline-picker-value {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.inline-picker-value.is-placeholder {
  color: var(--text-placeholder);
}
.inline-picker-caret {
  flex-shrink: 0;
  font-size: 12px;
  color: var(--text-label);
  transition: transform 0.2s ease;
}
.inline-picker.is-open:not(.inline-picker--placement-top) .inline-picker-caret {
  transform: rotate(180deg);
}
</style>

<style>
.inline-picker-list {
  margin: 0;
  padding: 6px;
  list-style: none;
  min-width: 120px;
  max-height: 200px;
  overflow-y: auto;
  border-radius: 12px;
  border: 1px solid var(--border-accent);
  background: var(--surface-dropdown);
  box-shadow: var(--shadow-dropdown);
  box-sizing: border-box;
  /* Teleport 到 body，在此显式挂上全站滚动条（与 .app-scrollbar / tokens.css 一致） */
  scrollbar-width: thin;
  scrollbar-color: var(--scrollbar-thumb) var(--scrollbar-track);
}
.inline-picker-list::-webkit-scrollbar {
  width: var(--scrollbar-size);
  height: var(--scrollbar-size);
}
.inline-picker-list::-webkit-scrollbar-track {
  background: var(--scrollbar-track);
}
.inline-picker-list::-webkit-scrollbar-thumb {
  background: var(--scrollbar-thumb);
  border: var(--scrollbar-thumb-border) solid transparent;
  background-clip: padding-box;
  border-radius: var(--scrollbar-thumb-radius);
}
.inline-picker-list::-webkit-scrollbar-thumb:hover {
  background: var(--scrollbar-thumb-hover);
  border: var(--scrollbar-thumb-border) solid transparent;
  background-clip: padding-box;
}
.inline-picker-list::-webkit-scrollbar-corner {
  background: var(--scrollbar-track);
}
.inline-picker-list--compact {
  border-radius: 10px;
}
.inline-picker-list--inline {
  border-radius: 8px;
  padding: 3px;
  min-width: 0;
  border: 1px solid var(--border-default);
  box-shadow: 0 4px 14px rgba(15, 23, 42, 0.1);
}
[data-theme='dark'] .inline-picker-list--inline {
  box-shadow: 0 6px 18px rgba(0, 0, 0, 0.28);
}
.inline-picker-list li {
  margin: 0;
}
.inline-picker-option {
  width: 100%;
  display: block;
  padding: 6px 10px;
  border: none;
  border-radius: 6px;
  background: transparent;
  color: var(--text-heading);
  font-size: 12px;
  text-align: left;
  cursor: pointer;
  transition: background 0.15s ease;
}
.inline-picker-list--compact .inline-picker-option {
  padding: 6px 10px;
  font-size: 12px;
}
.inline-picker-list--inline .inline-picker-option {
  padding: 5px 8px;
  font-size: 12px;
  text-align: left;
  border-radius: 5px;
}
.inline-picker-option:hover {
  background: var(--surface-hover-strong);
}
.inline-picker-option.active {
  color: var(--text-accent-strong);
  font-weight: 600;
}
.inline-picker-option.active:hover {
  background: var(--surface-hover-strong);
}
</style>
