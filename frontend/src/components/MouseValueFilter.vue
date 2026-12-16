<template>
  <el-popover v-model:visible="open" trigger="click" placement="bottom-start" :width="320" :popper-style="{maxWidth:'calc(100vw - 24px)'}">
    <template #reference>
      <button type="button" class="value-filter-trigger" :class="{active:selected.length || !!sortDir}" :aria-label="`${label}列筛选`" :aria-expanded="open">
        <span>{{ label }}<span v-if="sortDir" class="sort-indicator">{{ sortDir === 'asc' ? ' ↑' : ' ↓' }}</span></span><span aria-hidden="true">{{ selected.length ? '●' : '▾' }}</span>
      </button>
    </template>
    <form class="value-filter" @submit.prevent="apply">
      <div class="vf-head">
        <strong>{{ label }}筛选</strong>
        <div v-if="sortable" class="vf-sort-group" role="group" :aria-label="`${label}排序`">
          <button type="button" class="vf-sort-btn" :class="{active: sortDir==='asc'}" @click="pickSort('asc')" title="按鼠号从小到大升序排列">↑ 升序</button>
          <button type="button" class="vf-sort-btn" :class="{active: sortDir==='desc'}" @click="pickSort('desc')" title="按鼠号从大到小降序排列">↓ 降序</button>
        </div>
      </div>
      <el-input v-model="search" clearable maxlength="500" placeholder="搜索本列值" aria-label="搜索本列值" @input="searchChanged" @keydown.enter.prevent />
      <div class="value-choices" :aria-busy="loading" :aria-label="`${label}可选值`">
        <label v-for="entry in options" :key="JSON.stringify(entry.value)" class="value-choice" :title="entry.label">
          <input type="checkbox" :checked="draft.includes(entry.value)" @change="toggle(entry.value,$event.target.checked)" />
          <span>{{ entry.label }}</span><small aria-hidden="true">{{ entry.count }}</small>
        </label>
        <small v-if="loading" role="status">正在加载筛选值…</small>
        <small v-else-if="error" role="alert">{{ error }}</small>
        <small v-else-if="!options.length" role="status">没有匹配的值</small>
        <el-button v-if="nextOffset!==null" text type="primary" :disabled="loading" @click="fetchOptions(nextOffset)">继续加载</el-button>
      </div>
      <small v-if="draft.length">已选 {{ draft.length }} 项</small>
      <div class="value-filter-actions">
        <el-button size="small" @click="clear">清除此列</el-button>
        <el-button size="small" type="primary" native-type="submit">应用筛选</el-button>
      </div>
    </form>
  </el-popover>
</template>

<script setup>
import { nextTick, onBeforeUnmount, ref, watch } from 'vue'

const props = defineProps({label:{type:String,required:true},columnKey:{type:String,required:true},
  selected:{type:Array,required:true},loadOptions:{type:Function,required:true},
  sortable:{type:Boolean,default:false},sortDir:{type:String,default:''}})
const emit = defineEmits(['apply', 'sort'])
const open = ref(false), search = ref(''), draft = ref([]), options = ref([])
const nextOffset = ref(null), loading = ref(false), error = ref('')
let request = 0, timer

async function fetchOptions(offset=0) {
  const current = ++request
  loading.value = true
  error.value = ''
  try {
    const data = await props.loadOptions(props.columnKey,search.value,offset)
    if (request !== current) return
    const entries = offset ? options.value : data.selected_options
    const unique = new Map(entries.map(entry=>[entry.value,entry]))
    for (const entry of data.options) unique.set(entry.value,entry)
    options.value = [...unique.values()]
    nextOffset.value = data.next_offset
  } catch {
    if (request === current) error.value = '筛选值加载失败，可重新打开本列重试。'
  } finally {
    if (request === current) loading.value = false
  }
}

function cancelRequest() { clearTimeout(timer); request++ }
function searchChanged() {
  cancelRequest()
  options.value = []
  nextOffset.value = null
  error.value = ''
  loading.value = true
  timer = setTimeout(()=>fetchOptions(),180)
}

watch(open, value=>{
  cancelRequest()
  if (!value) return
  search.value = ''
  draft.value = [...props.selected]
  options.value = []
  nextOffset.value = null
  fetchOptions()
})
onBeforeUnmount(cancelRequest)

function toggle(value, checked) {
  draft.value = checked ? [...draft.value,value] : draft.value.filter(picked=>picked!==value)
}
function pickSort(dir) {
  emit('sort', props.sortDir === dir ? '' : dir)
  nextTick(() => fetchOptions(0))
}
function apply() { emit('apply',draft.value); open.value = false }
function clear() { draft.value = []; apply() }
</script>

<style scoped>
.value-filter-trigger{display:flex;align-items:center;justify-content:space-between;gap:4px;width:100%;min-height:26px;padding:0;border:0;background:transparent;color:inherit;font:inherit;font-weight:600;cursor:pointer;text-align:left}
.value-filter-trigger span:first-child{overflow:hidden;text-overflow:ellipsis}
.value-filter-trigger span:last-child{color:#64748b;font-size:11px;flex-shrink:0}
.value-filter-trigger:hover,.value-filter-trigger.active,.value-filter-trigger.active span:last-child{color:#2563eb}
.value-filter-trigger:focus-visible{outline:2px solid #2563eb;outline-offset:2px}
.value-filter{display:flex;flex-direction:column;gap:8px}
.vf-head{display:flex;align-items:center;justify-content:space-between;gap:8px}
.vf-sort-group{display:inline-flex;align-items:center;gap:4px}
.vf-sort-btn{height:24px;padding:0 8px;border-radius:6px;border:1px solid #cbd5e1;background:#f8fafc;color:#334155;font:inherit;font-size:12px;font-weight:600;cursor:pointer;white-space:nowrap}
.vf-sort-btn:hover{border-color:#2563eb;color:#1d4ed8;background:#eff6ff}
.vf-sort-btn.active{border-color:#2563eb;background:#2563eb;color:#ffffff}
.sort-indicator{color:#2563eb;font-weight:700}
.value-choices{max-height:260px;overflow:auto;min-height:30px}
.value-choice{display:flex;align-items:center;gap:8px;padding:5px 3px;cursor:pointer}
.value-choice:hover{background:#eff6ff}
.value-choice input{margin:0;accent-color:#2563eb;flex-shrink:0}
.value-choice span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;flex:1}
.value-filter small{font-size:12px;color:#64748b}
.value-filter-actions{display:flex;justify-content:space-between;gap:8px;margin-top:4px}
</style>
