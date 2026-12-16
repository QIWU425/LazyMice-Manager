<template>
  <div class="excel-flow-table" v-loading="loading">
    <div class="mouse-grid-scroll" tabindex="0" aria-label="小鼠档案，可横向滚动">
      <div v-for="(block, index) in blocks" :key="index" class="mouse-grid-block"
        :style="{ '--data-width': totalWidth+'px', '--estimated-height': (block.length*35)+'px' }">
        <table :aria-label="index ? '编号小鼠档案（续）' : '编号小鼠档案'">
          <colgroup>
            <col v-if="selectable" style="width:38px" />
            <col v-for="col in columns" :key="col.key" :style="col.key === flexKey ? null : { width: col.width+'px' }" />
            <col class="action-col" />
          </colgroup>
          <thead v-if="index === 0">
            <tr v-for="(level, index) in headers" :key="index">
              <th v-if="!index && selectable" class="pick" :rowspan="headers.length">
                <input type="checkbox" aria-label="选择本页可操作的小鼠" :disabled="!eligible.length"
                  :checked="!!eligible.length && selectedCount === eligible.length"
                  :indeterminate="selectedCount > 0 && selectedCount < eligible.length"
                  @change="selectPage($event.target.checked)" />
              </th>
              <th v-for="col in level" :key="col.key" :class="{ code: col.key === 'mouse_code' }"
                :rowspan="index || col.span ? 1 : headers.length" :colspan="col.span || 1" :scope="col.span ? 'colgroup' : 'col'">
                <template v-if="col.span">基因型</template>
                <template v-else>
                  <MouseValueFilter :column-key="col.key" :label="col.label" :selected="filters[col.key] || []"
                    :load-options="loadOptions" :sortable="col.key === 'mouse_code'"
                    :sort-dir="col.key === 'mouse_code' ? sortDir : ''"
                    @apply="emit('filter', col.key, $event)" @sort="emit('sort', $event)" />
                  <span class="resize" role="separator" aria-orientation="vertical" :aria-label="'调整'+col.label+'列宽'"
                    :aria-valuenow="col.width" :aria-valuemin="col.min" :aria-valuemax="1200" tabindex="0"
                    @pointerdown.prevent="startDrag($event,col)" @pointermove="drag" @pointerup="finishDrag"
                    @lostpointercapture="cancelDrag" @pointercancel="cancelDrag"
                    @keydown.left.stop.prevent="resize(col, col.width-10)" @keydown.right.stop.prevent="resize(col, col.width+10)" />
                </template>
              </th>
              <th v-if="!index" class="actions" :rowspan="headers.length"><slot name="controls" /></th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in block" :key="row.id">
              <td v-if="selectable" class="pick" :style="cellStyle({row,columnIndex:0})">
                <input type="checkbox" :aria-label="'选择 '+row.mouse_code" :disabled="!canBatch(row)"
                  :checked="selectedIds.has(row.id)" @change="selectOne(row, $event.target.checked)" />
              </td>
              <td v-for="(col, i) in columns" :key="col.key" :aria-label="index ? col.label : undefined" :class="{code:!i, gene:col.gene}"
                :style="row.marks?.length ? cellStyle({row,columnIndex:selectable ? i+1 : i}) : null">
                <slot name="cell" :row="row" :col="col" />
              </td>
              <td class="actions" :style="cellStyle({row,columnIndex:columns.length})"><slot name="actions" :row="row" /></td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
    <div v-if="!loading && !rows.length" class="empty">暂无数据</div>
    <div ref="guide" class="resize-guide" hidden></div>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import MouseValueFilter from './MouseValueFilter.vue'

const props = defineProps({
  rows: Array, columns: Array, selectable: Boolean, selection: Array,
  loading: Boolean, filters: Object, sortDir: String, loadOptions: Function,
  cellStyle: Function, canBatch: Function,
})
const emit = defineEmits(['filter', 'sort', 'resize', 'update:selection'])

// Keep the pinned cells and the gene groups in the same table. One flexible
// data column takes spare room without changing the widths of the fixed edges.
// Keep every row searchable/printable, but let the browser skip layout and paint
// for distant blocks. Equal column widths and even block sizes preserve alignment.
const blocks = computed(() => {
  if (props.rows.length <= 50) return [props.rows]
  const result = []
  for (let i = 0; i < props.rows.length; i += 24) result.push(props.rows.slice(i, i+24))
  return result
})
const flexKey = computed(() => props.columns.at(-1)?.key)
const totalWidth = computed(() => props.columns.reduce((n,c) => n+c.width, props.selectable ? 38 : 0))
const headers = computed(() => {
  const genes = props.columns.filter(c => c.gene)
  if (!genes.length) return [props.columns]
  const top = props.columns.filter(c => !c.gene)
  top.splice(props.columns.indexOf(genes[0]), 0, {key:'gene_results', span:genes.length})
  return [top, genes]
})

const eligible = computed(() => props.rows.filter(props.canBatch))
const selectedIds = computed(() => new Set(props.selection.map(row => row.id)))
const selectedCount = computed(() => eligible.value.filter(row => selectedIds.value.has(row.id)).length)
function selectOne(row, checked) {
  if (!props.canBatch(row)) return
  const next = props.selection.filter(r => r.id !== row.id)
  if (checked) next.push(row)
  emit('update:selection', next)
}
function selectPage(checked) {
  const ids = new Set(props.rows.map(r => r.id))
  const otherPages = props.selection.filter(r => !ids.has(r.id))
  emit('update:selection', checked ? otherPages.concat(eligible.value) : otherPages)
}
// Selection is keyed by ID across pages. Keep the original version for write checks.
const guide = ref(null)
let resizing
function resize(col, width) {
  emit('resize', col.key, Math.max(col.min, Math.min(1200, Math.round(width))))
}
function startDrag(e, col) {
  if (!e.isPrimary || e.button !== 0) return
  e.currentTarget.setPointerCapture(e.pointerId)
  const box = e.currentTarget.parentElement.getBoundingClientRect()
  resizing = { col, id:e.pointerId, start:e.clientX, width:box.width, edge:box.right - guide.value.parentElement.getBoundingClientRect().left }
  guide.value.hidden = false
  drag(e)
}
function drag(e) {
  if (resizing?.id !== e.pointerId) return
  const {edge, start, width, col} = resizing
  const dx = Math.max(col.min-width, Math.min(1200-width,e.clientX-start))
  guide.value.style.transform = 'translateX(' + (edge+dx) + 'px)'
}
function finishDrag(e) {
  if (resizing?.id !== e.pointerId) return
  const {col,start,width} = resizing
  if (e.clientX !== start) resize(col, width+e.clientX-start)
  cancelDrag()
}
function cancelDrag() {
  resizing = null
  guide.value.hidden = true
}
</script>

<style scoped>
.excel-flow-table { container-type:inline-size; position:relative; overflow:hidden; min-height:64px; }
.mouse-grid-block { width:calc(var(--data-width) + 94px); min-width:100%; }
.action-col { width:94px; }
@media screen {
  .mouse-grid-block:not(:first-child) {
    content-visibility:auto;
    contain-intrinsic-block-size:auto var(--estimated-height);
  }
}
.mouse-grid-scroll { overflow:auto; scrollbar-color:#94a3b8 #f1f5f9; }
.mouse-grid-scroll::-webkit-scrollbar { height:10px; }
table { width:100%; table-layout:fixed; min-width:100%; border-spacing:0; border-collapse:separate; font-size:13px; color:#475569; }
th,td { background:#fff; height:35px; padding:4px 8px; box-sizing:border-box; border-right:1px solid #e6ebf2; border-bottom:1px solid #e6ebf2; white-space:nowrap; line-height:26px; overflow:hidden; text-overflow:ellipsis; }
th { position:relative; color:#64748b; font-weight:600; background:#f5f7fa; user-select:none; }
tbody tr:nth-child(even) td { background:#fafbfd; }
tbody tr:hover td { background:#eff6ff; }
.actions { border-right:none; }
.pick, .gene { text-align:center; }
.pick input { width:14px; height:14px; margin:0; vertical-align:middle; cursor:pointer; accent-color:#2563eb; }
.pick input:disabled { cursor:default; opacity:.45; }
.empty { line-height:64px; text-align:center; color:#64748b; }
.resize { position:absolute; top:0; bottom:0; right:0; width:6px; cursor:col-resize; touch-action:none; }
.resize:is(:hover,:focus-visible) { background:#bfdbfe; }
.resize-guide { position:absolute; z-index:5; pointer-events:none; inset:0 auto 0 0; width:2px; background:#2563eb; }
@media(min-width:768px) {
  .pick,.code,.actions { position:sticky; z-index:2; }
  .pick,.code { left:0; }
  .pick + .code { left:38px; }
  .actions { right:0; box-shadow:-4px 0 8px -6px #64748b; border-left:1px solid #e2e8f0; }
}
@container (max-width: 560px) {
  .pick,.code,.actions { position:static; box-shadow:none; }
}
</style>
