<script setup lang="ts">
import { computed, ref } from 'vue'
import { FIELD_LABELS, buildParamTableRows, filterSupportedParams } from '../data/paramCatalog'

const keyword = ref('')

const tableRows = computed(() => buildParamTableRows(filterSupportedParams(keyword.value)))
const isEmpty = computed(() => tableRows.value.length === 0)
</script>

<template>
  <section class="param-pane">
    <header class="param-pane__head">
      <div class="param-pane__toolbar">
        <p class="param-pane__lead">
          请求参数、请求头、extract、responseAssert 中可写的公共占位符与断言取值。
        </p>
        <label class="param-pane__search">
          <span class="sr-only">模糊查询</span>
          <input
            v-model="keyword"
            class="param-pane__search-input"
            type="search"
            placeholder="模糊查询占位符、分类、说明…"
            autocomplete="off"
          />
        </label>
      </div>
    </header>

    <div class="param-sheet" :class="{ 'param-sheet--empty': isEmpty }">
      <div v-if="!isEmpty" class="param-table-scroll-x">
        <div class="param-table-head">
          <table class="param-table">
            <colgroup>
              <col class="col-cat" />
              <col class="col-syntax" />
              <col class="col-field" />
              <col class="col-flag" />
              <col class="col-flag" />
              <col class="col-detail" />
            </colgroup>
            <thead>
              <tr>
                <th class="col-cat">分类</th>
                <th class="col-syntax">占位符</th>
                <th class="col-field">用于</th>
                <th class="col-flag" title="对话生成用例时的探针">探针</th>
                <th class="col-flag" title="批量调试与回归执行">调试</th>
                <th class="col-detail">说明 · 示例</th>
              </tr>
            </thead>
          </table>
        </div>
        <div class="param-table-body">
          <table class="param-table">
            <colgroup>
              <col class="col-cat" />
              <col class="col-syntax" />
              <col class="col-field" />
              <col class="col-flag" />
              <col class="col-flag" />
              <col class="col-detail" />
            </colgroup>
            <tbody>
              <tr v-for="row in tableRows" :key="row.id">
                <td v-if="row.showCategory" class="col-cat" :rowspan="row.categoryRowspan">
                  {{ row.category }}
                </td>
                <td class="col-syntax"><code>{{ row.syntax }}</code></td>
                <td class="col-field">
                  <span v-for="f in row.fields" :key="f" class="param-field">{{ FIELD_LABELS[f] }}</span>
                </td>
                <td class="col-flag">
                  <span class="param-yes" :class="{ 'param-yes--no': !row.runtime.probe }">
                    {{ row.runtime.probe ? '✓' : '—' }}
                  </span>
                </td>
                <td class="col-flag">
                  <span class="param-yes" :class="{ 'param-yes--no': !row.runtime.debug }">
                    {{ row.runtime.debug ? '✓' : '—' }}
                  </span>
                </td>
                <td class="col-detail">
                  <span class="param-usage">{{ row.usage }}</span>
                  <code class="param-example">{{ row.example }}</code>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
      <p v-else class="param-empty">未找到匹配的占位符，请换个关键词试试。</p>
    </div>
  </section>
</template>

<style scoped>
.param-pane {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-height: 0;
  max-width: 100%;
  padding: 0 4px;
}
.param-pane__head {
  flex-shrink: 0;
  margin-bottom: 12px;
}
.param-pane__toolbar {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
}
.param-pane__lead {
  flex: 1;
  min-width: 0;
  margin: 0;
  font-size: 13px;
  line-height: 1.45;
  color: var(--text-muted);
}
.param-pane__search {
  flex: 0 0 auto;
  width: min(280px, 42vw);
  min-width: 160px;
}
.param-pane__search-input {
  box-sizing: border-box;
  width: 100%;
  height: 36px;
  margin: 0;
  padding: 0 12px;
  border-radius: 10px;
  border: 1px solid var(--border-default);
  background: var(--surface-input);
  color: var(--text-primary);
  font-size: 14px;
  line-height: 1.25;
  outline: none;
}
.param-pane__search-input::placeholder {
  color: var(--text-placeholder);
}
.param-pane__search-input:focus {
  border-color: var(--border-strong);
}

.param-sheet {
  flex: 1;
  min-height: 0;
  background: var(--surface-composer);
  border: 1px solid var(--border-strong);
  border-radius: 12px;
  box-shadow: var(--shadow-composer);
  overflow: hidden;
  display: flex;
  flex-direction: column;
  --param-table-cell-bg: #0a2236;
}
[data-theme='light'] .param-sheet {
  --param-table-cell-bg: var(--surface-table-wrap);
}
.param-sheet--empty {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: min(320px, 40vh);
}
.param-table-scroll-x {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow-x: auto;
  overflow-y: hidden;
}
.param-table-head {
  flex-shrink: 0;
  background: var(--surface-table-head);
  box-shadow: inset 0 -1px 0 var(--border-default);
}
.param-table-body {
  flex: 1;
  min-height: 0;
  overflow-x: hidden;
  overflow-y: auto;
  overscroll-behavior: contain;
  background: var(--param-table-cell-bg);
  scrollbar-width: none;
  -ms-overflow-style: none;
}
.param-table-body::-webkit-scrollbar {
  display: none;
  width: 0;
  height: 0;
}

.param-empty {
  margin: 0;
  padding: 24px 16px;
  font-size: 14px;
  color: var(--text-muted);
  text-align: center;
}

.param-table {
  width: 100%;
  table-layout: fixed;
  border-collapse: separate;
  border-spacing: 0;
  font-size: 13px;
  --param-col-cat: 12%;
  --param-col-syntax: 22%;
  --param-col-field: 11%;
  --param-col-flag: 6%;
  --param-col-detail: 43%;
}
.param-table col.col-cat {
  width: var(--param-col-cat);
}
.param-table col.col-syntax {
  width: var(--param-col-syntax);
}
.param-table col.col-field {
  width: var(--param-col-field);
}
.param-table col.col-flag {
  width: var(--param-col-flag);
}
.param-table col.col-detail {
  width: var(--param-col-detail);
}
.param-table th,
.param-table td {
  padding: 10px 12px;
  vertical-align: middle;
  border-bottom: 1px solid var(--border-default);
}
.param-table thead th {
  font-size: 12px;
  font-weight: 700;
  color: var(--text-table-head, var(--text-muted));
  background: var(--surface-table-head);
  white-space: nowrap;
  text-align: center;
}
.param-table tbody td {
  background: var(--param-table-cell-bg);
}
.param-table tbody tr:last-child td {
  border-bottom: none;
}
/* 前五列：表头与数据均水平居中（须高于 .param-table td 的默认规则） */
.param-table :is(th, td).col-cat,
.param-table :is(th, td).col-syntax,
.param-table :is(th, td).col-field,
.param-table :is(th, td).col-flag {
  text-align: center;
}
.param-table :is(th, td).col-detail {
  text-align: left;
}
.param-table :is(th, td).col-cat {
  width: var(--param-col-cat);
  white-space: nowrap;
  font-weight: 600;
  color: var(--text-secondary);
}
.param-table :is(th, td).col-syntax {
  width: var(--param-col-syntax);
}
.param-table :is(th, td).col-field {
  width: var(--param-col-field);
}
.param-table :is(th, td).col-flag {
  width: var(--param-col-flag);
  padding-left: 6px;
  padding-right: 6px;
}
.param-table :is(th, td).col-detail {
  width: var(--param-col-detail);
}
.col-syntax code {
  font-family: ui-monospace, Menlo, Consolas, monospace;
  font-size: 12px;
  color: var(--text-accent-strong);
}

.param-field {
  display: block;
  font-size: 12px;
  color: var(--text-secondary);
  line-height: 1.4;
  text-align: center;
}
.param-yes {
  display: inline-block;
  width: 1em;
  font-family: ui-monospace, Menlo, Consolas, monospace;
  font-size: 14px;
  font-weight: 700;
  line-height: 1;
  text-align: center;
  color: var(--text-success, #3dd68c);
}
.param-yes--no {
  color: var(--text-muted);
  font-weight: 400;
}
.param-usage {
  display: block;
  color: var(--text-secondary);
  line-height: 1.45;
  margin-bottom: 4px;
  max-width: 100%;
}
.param-example {
  display: block;
  font-family: ui-monospace, Menlo, Consolas, monospace;
  font-size: 11px;
  color: var(--text-hint-tip);
  word-break: break-word;
  line-height: 1.4;
  max-width: 100%;
}

.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: -1px;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
  white-space: nowrap;
  border: 0;
}

@media (max-width: 900px) {
  .param-pane__toolbar {
    flex-direction: column;
    align-items: stretch;
  }
  .param-pane__search {
    width: 100%;
    min-width: 0;
  }
  .param-sheet {
    overflow: hidden;
  }
  .param-table-scroll-x {
    overflow-x: auto;
  }
  .param-table {
    min-width: 860px;
    --param-col-cat: 100px;
    --param-col-syntax: 168px;
    --param-col-field: 92px;
    --param-col-flag: 52px;
    --param-col-detail: auto;
  }
}
</style>
