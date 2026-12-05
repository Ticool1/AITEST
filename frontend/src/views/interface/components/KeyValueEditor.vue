<script setup lang="ts">
import { computed, watch } from 'vue'
import type { KeyValueRow } from '../utils/keyValuePairs'
import { newKvRow } from '../utils/keyValuePairs'

const props = withDefaults(
  defineProps<{
    modelValue: KeyValueRow[]
    title?: string
    keyPlaceholder?: string
    valuePlaceholder?: string
    keyColumnLabel?: string
    valueColumnLabel?: string
    addLabel?: string
    disabled?: boolean
    /** 是否显示组件内标题（false 时由外层 field 标题展示） */
    showTitle?: boolean
    /** panel：带边框的紧凑面板，适合请求头/表单键值对 */
    variant?: 'default' | 'panel'
    emptyHint?: string
    /** panel 模式下至少保留的行数 */
    minRows?: number
  }>(),
  {
    title: '请求头',
    keyPlaceholder: '请输入参数名',
    valuePlaceholder: '请输入参数值',
    keyColumnLabel: '参数名',
    valueColumnLabel: '参数值',
    addLabel: '添加一行',
    disabled: false,
    showTitle: true,
    variant: 'panel',
    emptyHint: '暂无数据',
    minRows: 1,
  },
)

const emit = defineEmits<{
  'update:modelValue': [rows: KeyValueRow[]]
}>()

const rows = computed({
  get: () => props.modelValue,
  set: (v) => emit('update:modelValue', v),
})

const effectiveMinRows = computed(() => (props.variant === 'panel' ? Math.max(1, props.minRows) : 0))

watch(
  () => props.modelValue,
  (val) => {
    const min = effectiveMinRows.value
    if (min > 0 && val.length < min) {
      const padding = Array.from({ length: min - val.length }, () => newKvRow())
      emit('update:modelValue', [...val, ...padding])
    }
  },
  { immediate: true, deep: true },
)

const addRow = () => {
  rows.value = [...rows.value, newKvRow()]
}

const addRowAfter = (id: string) => {
  const idx = rows.value.findIndex((r) => r.id === id)
  if (idx === -1) {
    addRow()
    return
  }
  const next = [...rows.value]
  next.splice(idx + 1, 0, newKvRow())
  rows.value = next
}

const removeRow = (id: string) => {
  if (rows.value.length <= effectiveMinRows.value) return
  rows.value = rows.value.filter((r) => r.id !== id)
}

const canRemoveRow = (rowCount: number) => rowCount > effectiveMinRows.value

const updateRow = (id: string, field: 'key' | 'value', value: string) => {
  rows.value = rows.value.map((r) => (r.id === id ? { ...r, [field]: value } : r))
}
</script>

<template>
  <div class="kv-editor" :class="`kv-editor--${variant}`">
    <div v-if="showTitle && title" class="kv-editor__head">
      <span class="kv-editor__title">{{ title }}</span>
    </div>

    <div v-if="variant === 'panel'" class="kv-panel">
      <div class="kv-table">
        <div class="kv-table__head" role="row">
          <span class="kv-table__th" role="columnheader">{{ keyColumnLabel }}</span>
          <span class="kv-table__th" role="columnheader">{{ valueColumnLabel }}</span>
          <span class="kv-table__th kv-table__th--actions" role="columnheader" aria-hidden="true" />
        </div>

        <div class="kv-table__body">
          <div class="kv-table__rows app-scrollbar">
            <div v-for="row in rows" :key="row.id" class="kv-table__row" role="row">
              <input
                :value="row.key"
                class="kv-table__input"
                type="text"
                :placeholder="keyPlaceholder"
                :disabled="disabled"
                @input="updateRow(row.id, 'key', ($event.target as HTMLInputElement).value)"
              />
              <input
                :value="row.value"
                class="kv-table__input"
                type="text"
                :placeholder="valuePlaceholder"
                :disabled="disabled"
                @input="updateRow(row.id, 'value', ($event.target as HTMLInputElement).value)"
              />
              <div class="kv-table__actions">
                <button
                  type="button"
                  class="kv-table__action kv-table__action--add"
                  aria-label="添加一行"
                  :disabled="disabled"
                  @click="addRowAfter(row.id)"
                >
                  +
                </button>
                <button
                  type="button"
                  class="kv-table__action kv-table__action--remove"
                  aria-label="删除行"
                  :disabled="disabled || !canRemoveRow(rows.length)"
                  @click="removeRow(row.id)"
                >
                  −
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>

    <template v-else>
      <button
        v-if="!rows.length"
        type="button"
        class="kv-editor__add-full"
        :disabled="disabled"
        @click="addRow"
      >
        + {{ addLabel }}
      </button>
      <div v-else class="kv-editor__rows">
        <div v-for="row in rows" :key="row.id" class="kv-editor__row">
          <input
            :value="row.key"
            class="kv-editor__input"
            type="text"
            :placeholder="keyPlaceholder"
            :disabled="disabled"
            @input="updateRow(row.id, 'key', ($event.target as HTMLInputElement).value)"
          />
          <input
            :value="row.value"
            class="kv-editor__input"
            type="text"
            :placeholder="valuePlaceholder"
            :disabled="disabled"
            @input="updateRow(row.id, 'value', ($event.target as HTMLInputElement).value)"
          />
          <div class="kv-editor__actions">
            <button
              type="button"
              class="kv-editor__action kv-editor__action--add"
              aria-label="添加一行"
              :disabled="disabled"
              @click="addRowAfter(row.id)"
            >
              +
            </button>
            <button
              type="button"
              class="kv-editor__action kv-editor__action--remove"
              aria-label="删除行"
              :disabled="disabled || !canRemoveRow(rows.length)"
              @click="removeRow(row.id)"
            >
              −
            </button>
          </div>
        </div>
      </div>
    </template>
  </div>
</template>

<style scoped>
.kv-editor {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.kv-editor--panel {
  gap: 0;
}
.kv-editor__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.kv-editor__title {
  font-size: 13px;
  font-weight: 600;
  color: var(--text-chat);
}

.kv-panel {
  border: 1px solid var(--border-default);
  border-radius: 10px;
  background: color-mix(in srgb, var(--surface-input, transparent) 40%, transparent);
  overflow: hidden;
}

.kv-table__head,
.kv-table__row {
  display: grid;
  grid-template-columns: minmax(0, 34%) minmax(0, 1fr) 48px;
  align-items: center;
  column-gap: 8px;
}
.kv-table__head {
  padding: 6px 10px;
  min-height: 32px;
  box-sizing: border-box;
  border-bottom: 1px solid var(--border-default);
  background: color-mix(in srgb, var(--surface-elevated, transparent) 30%, transparent);
}
.kv-table__th {
  font-size: 12px;
  font-weight: 500;
  color: var(--text-muted);
  line-height: 20px;
}
.kv-table__th--actions {
  visibility: hidden;
}
.kv-table__rows {
  max-height: min(32vh, 220px);
  overflow-y: auto;
}
.kv-table__row {
  padding: 0 10px;
  min-height: 32px;
  box-sizing: border-box;
  border-bottom: 1px solid var(--border-faint, color-mix(in srgb, var(--border-default) 55%, transparent));
}
.kv-table__row:last-child {
  border-bottom: none;
}
.kv-table__input {
  width: 100%;
  box-sizing: border-box;
  height: 28px;
  min-height: 28px;
  padding: 0 4px;
  border: none;
  border-radius: 4px;
  background: transparent;
  color: var(--text-chat);
  font-size: 13px;
  line-height: 28px;
}
.kv-table__input::placeholder {
  color: var(--text-muted);
  opacity: 0.75;
}
.kv-table__input:focus {
  outline: none;
}
.kv-table__input:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}
.kv-table__actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 2px;
  height: 28px;
}
.kv-table__action {
  width: 22px;
  height: 22px;
  border: 1px solid transparent;
  border-radius: 4px;
  background: transparent;
  color: var(--text-muted);
  font-size: 14px;
  line-height: 1;
  cursor: pointer;
  padding: 0;
}
.kv-table__action--add:hover:not(:disabled) {
  color: var(--text-chat);
  border-color: var(--border-default);
  background: color-mix(in srgb, var(--surface-elevated, transparent) 40%, transparent);
}
.kv-table__action--remove:hover:not(:disabled) {
  color: var(--text-danger);
  border-color: color-mix(in srgb, var(--text-danger) 35%, transparent);
  background: color-mix(in srgb, var(--text-danger) 10%, transparent);
}
.kv-table__action:disabled {
  opacity: 0.35;
  cursor: not-allowed;
}

.kv-editor__add-full {
  display: block;
  width: 100%;
  box-sizing: border-box;
  border: 1px dashed var(--border-default);
  border-radius: 10px;
  background: transparent;
  color: var(--text-muted);
  font-size: 13px;
  padding: 10px 12px;
  cursor: pointer;
  text-align: center;
}
.kv-editor__add-full:hover:not(:disabled) {
  color: var(--text-chat);
  border-color: var(--border-strong);
}
.kv-editor__rows {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.kv-editor__row {
  display: grid;
  grid-template-columns: minmax(0, 34%) minmax(0, 1fr) auto;
  gap: 8px;
  align-items: center;
}
.kv-editor__input {
  width: 100%;
  box-sizing: border-box;
  min-height: 34px;
  padding: 6px 10px;
  border-radius: 8px;
  border: 1px solid var(--border-default);
  background: var(--surface-input, transparent);
  color: var(--text-chat);
  font-size: 13px;
}
.kv-editor__actions {
  display: flex;
  align-items: center;
  gap: 2px;
}
.kv-editor__action {
  width: 30px;
  height: 30px;
  border: 1px solid var(--border-default);
  border-radius: 6px;
  background: transparent;
  color: var(--text-muted);
  font-size: 16px;
  line-height: 1;
  cursor: pointer;
  padding: 0;
}
.kv-editor__action--add:hover:not(:disabled) {
  color: var(--text-chat);
  border-color: var(--border-strong);
}
.kv-editor__action--remove:hover:not(:disabled) {
  color: var(--text-danger);
  border-color: color-mix(in srgb, var(--text-danger) 40%, var(--border-default));
  background: color-mix(in srgb, var(--text-danger) 10%, transparent);
}
.kv-editor__action:disabled {
  opacity: 0.35;
  cursor: not-allowed;
}
</style>
