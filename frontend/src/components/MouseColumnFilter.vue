<template>
  <el-popover v-model:visible="open" trigger="click" placement="bottom-start" :width="300" :popper-style="{maxWidth:'calc(100vw - 24px)'}" @show="prepare">
    <template #reference><button type="button" class="column-filter-trigger" :class="{active}" :aria-label="`${label}列筛选`" :aria-expanded="open"><span>{{ label }}</span><span aria-hidden="true">{{ active?'●':'▾' }}</span></button></template>
    <form class="column-filter-form" @submit.prevent="apply">
      <b>{{ label }}筛选</b>
      <template v-if="kind==='keyword'">
        <label>搜索鼠号、曾用名、亲本或备注</label><el-input v-model="draft.keyword" clearable placeholder="输入关键词" aria-label="表头关键词" />
        <small>与顶部搜索共用同一条件。</small>
      </template>
      <template v-else-if="kind==='strain'"><label>品系</label><el-select :teleported="false" v-model="draft.strain" clearable filterable placeholder="全部品系" aria-label="表头品系"><el-option v-for="s in options.strains" :key="s" :label="s" :value="s" /></el-select></template>
      <template v-else-if="kind==='gender'"><label>性别</label><el-select :teleported="false" v-model="draft.gender" clearable placeholder="全部性别" aria-label="表头性别"><el-option label="雄鼠" value="M"/><el-option label="雌鼠" value="F"/><el-option label="未知" value="未知"/></el-select></template>
      <template v-else-if="kind==='cage_id'"><label>笼位</label><el-select :teleported="false" v-model="draft.cage_id" clearable filterable placeholder="全部笼位" aria-label="表头笼位"><el-option v-for="c in filteredCages" :key="c.id" :value="c.id" :label="`${c.room} · ${c.cage_code}`" /></el-select></template>
      <template v-else-if="kind==='responsible'"><label>负责人</label><el-select :teleported="false" v-model="draft.responsible" clearable filterable placeholder="全部负责人" aria-label="表头负责人"><el-option v-for="p in options.people" :key="p.username" :value="p.username" :label="p.name"/></el-select></template>
      <template v-else-if="kind==='lifecycle'"><label>去留</label><el-select :teleported="false" v-model="draft.lifecycle" aria-label="表头去留"><el-option label="存活鼠" value="alive"/><el-option label="带出与死亡" value="departed"/><el-option label="下落不明" value="missing"/><el-option label="全部档案" value="all"/></el-select></template>
      <template v-else-if="kind==='pending'"><el-checkbox v-model="draft.pending">只看待剪尾</el-checkbox><small>取消勾选后包含其他处理状态。</small></template>
      <template v-else-if="kind==='age'">
        <label>按日龄筛选（1 周＝7 天）</label>
        <el-select :teleported="false" v-model="preset" aria-label="表头日龄阶段" @change="setPreset"><el-option label="全部日龄" value="all"/><el-option label="新生 / 未断奶（<21天）" value="newborn"/><el-option label="21～55天" value="young"/><el-option label="成年（≥56天）" value="adult"/><el-option label="自定义范围" value="custom"/></el-select>
        <div class="age-range"><el-input-number v-model="draft.min_days" :min="0" :controls="false" placeholder="最小日龄" aria-label="表头最小日龄" @change="preset='custom'"/><span>—</span><el-input-number v-model="draft.max_days" :min="0" :controls="false" placeholder="最大日龄" aria-label="表头最大日龄" @change="preset='custom'"/></div>
        <small v-if="invalidAge" class="error">最小日龄不能大于最大日龄。</small>
      </template>
      <template v-else-if="kind==='mating'"><label>交配日期范围</label><el-date-picker :teleported="false" v-model="draft.mating_from" type="date" value-format="YYYY-MM-DD" placeholder="开始日期" aria-label="表头交配开始日期"/><el-date-picker :teleported="false" v-model="draft.mating_to" type="date" value-format="YYYY-MM-DD" placeholder="结束日期" aria-label="表头交配结束日期"/><small v-if="invalidDates" class="error">开始日期不能晚于结束日期。</small></template>
      <template v-else-if="kind==='litter'"><el-checkbox v-model="draft.has_litters">有 Litter 记录</el-checkbox><el-input v-model="draft.litter_keyword" clearable placeholder="窝次 / 日期关键词" aria-label="表头Litter关键词"/></template>
      <small>筛选全部匹配档案，不限当前页。</small>
      <div class="filter-actions"><el-button size="small" @click="clear">清除此项</el-button><el-button size="small" type="primary" native-type="submit" :disabled="invalidAge||invalidDates">应用筛选</el-button></div>
    </form>
  </el-popover>
</template>
<script setup>
import {computed,reactive,ref} from 'vue'
const props=defineProps({kind:String,label:String,filters:Object,options:Object,cages:Array})
const emit=defineEmits(['apply'])
const open=ref(false),draft=reactive({}),preset=ref('all')
const ranges={all:[null,null],newborn:[0,20],young:[21,55],adult:[56,null]}
const groups={keyword:['keyword'],strain:['strain'],gender:['gender'],cage_id:['cage_id'],responsible:['responsible'],lifecycle:['lifecycle'],pending:['pending'],age:['min_days','max_days'],mating:['mating_from','mating_to'],litter:['has_litters','litter_keyword']}
const empty={keyword:'',strain:'',gender:'',cage_id:null,responsible:'',lifecycle:'all',pending:false,min_days:null,max_days:null,mating_from:undefined,mating_to:undefined,has_litters:false,litter_keyword:''}
const active=computed(()=>(groups[props.kind]||[]).some(k=>props.filters[k]!==undefined&&props.filters[k]!==null&&props.filters[k]!==''&&props.filters[k]!==false&&(k!=='lifecycle'||props.filters[k]!=='all')))
const filteredCages=computed(()=>props.cages.filter(c=>!props.filters.strain||c.strain===props.filters.strain))
const invalidAge=computed(()=>props.kind==='age'&&draft.min_days!=null&&draft.max_days!=null&&draft.min_days>draft.max_days)
const invalidDates=computed(()=>props.kind==='mating'&&draft.mating_from&&draft.mating_to&&draft.mating_from>draft.mating_to)
function prepare(){Object.assign(draft,props.filters);preset.value=Object.keys(ranges).find(k=>ranges[k][0]===draft.min_days&&ranges[k][1]===draft.max_days)||'custom'}
function setPreset(){if(ranges[preset.value])[draft.min_days,draft.max_days]=ranges[preset.value]}
function apply(){if(invalidAge.value||invalidDates.value)return;emit('apply',{kind:props.kind,values:Object.fromEntries(groups[props.kind].map(k=>[k,draft[k]]))});open.value=false}
function clear(){for(const k of groups[props.kind])draft[k]=empty[k];apply()}
</script>
<style scoped>
.column-filter-trigger{display:flex;align-items:center;justify-content:space-between;gap:4px;width:100%;border:0;background:transparent;color:inherit;font:inherit;font-weight:600;cursor:pointer;padding:0;text-align:left;min-height:26px}.column-filter-trigger>span:first-child{overflow:hidden;text-overflow:ellipsis}.column-filter-trigger>span:last-child{flex-shrink:0;color:#64748b;font-size:11px}.column-filter-trigger:hover,.column-filter-trigger.active,.column-filter-trigger.active>span:last-child{color:#2563eb}.column-filter-trigger:focus-visible{outline:2px solid #2563eb;outline-offset:2px}.column-filter-form{display:flex;flex-direction:column;gap:10px}.column-filter-form small{font-size:12px;color:#64748b;line-height:1.5}.column-filter-form .error{color:#dc2626}.column-filter-form :deep(.el-select),.column-filter-form :deep(.el-date-editor){width:100%}.age-range{display:flex;align-items:center;gap:8px}.age-range .el-input-number{width:calc((100% - 28px)/2)}.filter-actions{display:flex;justify-content:space-between;gap:8px;margin-top:4px}
</style>
