<template>
  <section class="archive" v-loading="loading">
    <h3>状态记录</h3>
    <el-empty v-if="!data.statuses.length" description="暂无状态记录" :image-size="40" />
    <ol v-else class="timeline">
      <li v-for="s in data.statuses" :key="s.id">
        <span class="status-tag" :style="statusTagStyle(s.kind)">{{ s.kind }}</span>
        <span class="t-date">{{ s.on_date || '日期未记录' }}</span>
        <span class="t-meta">{{ s.source==='import' ? '表格导入' : s.author }}</span>
        <div v-if="s.note && s.source!=='import'" class="t-note">{{ s.note }}</div>
      </li>
    </ol>

    <h3>原始导入备注 <small>按表格来源整理，原文不改动</small></h3>
    <el-empty v-if="!sheetGroups.length && !legacy.length" description="没有表格备注" :image-size="40" />
    <article v-for="g in sheetGroups" :key="g.title" class="source-card" :class="{mating:g.mating}">
      <header>
        <span class="sheet-badge">{{ g.mating ? '繁殖笼记录' : '个体记录' }}</span>
        <strong>{{ g.title }}</strong>
        <span v-if="g.treatment" class="status-tag small" :style="statusTagStyle(g.treatment.kind)">{{ g.treatment.kind }}<template v-if="g.treatment.date"> · {{ g.treatment.date }}</template></span>
      </header>
      <dl v-if="g.remarks.length" class="remarks">
        <template v-for="r in g.remarks" :key="r.label+r.value"><dt>{{ r.label }}</dt><dd>{{ r.value }}</dd></template>
      </dl>
      <div v-if="g.litters.length" class="litters">
        <span class="litter-title">Litters</span>
        <span v-for="l in g.litters" :key="l.label+l.value" class="litter-chip"><b>{{ /^litter/i.test(l.label) ? l.label.replace(/litter\s*/i,'L') : '窝' }}</b>{{ l.value }}</span>
      </div>
      <p v-if="!g.remarks.length && !g.litters.length" class="lab-muted">此行没有备注或窝记录</p>
      <p v-for="(c,i) in g.comments" :key="i" class="comment">批注：{{ c }}</p>
    </article>

    <div v-if="data.differences.length" class="diff-box">
      <strong>表格之间不一致的字段（{{ data.differences.length }}）</strong>
      <p class="lab-muted">同一只小鼠在不同工作表中记录不同；日期仅写法不同（如 26.6.1 与 20260601）不算差异。</p>
      <div v-for="d in data.differences" :key="d.field" class="diff-row">
        <span class="diff-field">{{ d.field }}</span>
        <span v-for="v in d.values" :key="v.value" class="diff-value">{{ v.value }}<small>{{ v.sources.join('；') }}</small></span>
      </div>
    </div>

    <LazyDetails v-if="legacy.length || rawNotes" :key="mouseId" panel-style>
      <template #summary>完整原始导入文本（备查）</template>
      <pre v-for="(g,i) in legacy" :key="i" class="raw">{{ g.remarks[0]?.value }}</pre>
      <pre v-if="rawNotes && !legacy.length" class="raw">{{ rawNotes }}</pre>
    </LazyDetails>
  </section>
</template>
<script setup>
import {ref,computed,watch} from 'vue'
import LazyDetails from '@/components/LazyDetails.vue'
import {ElMessage} from 'element-plus'
import {qiwulabApi} from '@/api'
import {statusTagStyle} from '@/utils/mouseStatus'
const props=defineProps({mouseId:{type:Number,required:true},rawNotes:{type:String,default:''},refreshKey:{type:Number,default:0}})
const data=ref({statuses:[],groups:[],differences:[],notes:[]}),loading=ref(false)
const sheetGroups=computed(()=>data.value.groups.filter(g=>g.title!=='升级前导入记录'))
const legacy=computed(()=>data.value.groups.filter(g=>g.title==='升级前导入记录'))
async function load(){loading.value=true;try{data.value=await qiwulabApi.mouseArchive(props.mouseId)}catch{ElMessage.error('档案记录加载失败')}finally{loading.value=false}}
watch(()=>[props.mouseId,props.refreshKey],load,{immediate:true})
</script>
<style scoped>
.archive h3{margin:20px 0 8px;font-size:15px}
.archive h3 small{font-weight:400;font-size:12px;color:#94a3b8;margin-left:6px}
.status-tag{display:inline-block;padding:1px 8px;border-radius:6px;border:1px solid;font-size:12px;font-weight:600;line-height:20px}
.status-tag.small{font-size:11px;line-height:18px;margin-left:auto}
.timeline{list-style:none;margin:0;padding:0 0 0 14px;border-left:2px solid #e2e8f0}
.timeline li{position:relative;padding:5px 0 5px 10px;display:flex;flex-wrap:wrap;align-items:center;gap:8px;font-size:13px}
.timeline li::before{content:'';position:absolute;left:-20px;top:12px;width:10px;height:10px;border-radius:50%;background:#fff;border:2px solid #94a3b8}
.timeline li:first-child::before{border-color:#2563eb;background:#2563eb}
.t-date{font-variant-numeric:tabular-nums;color:#0f172a}
.t-meta{color:#94a3b8;font-size:12px}
.t-note{width:100%;color:#475569;font-size:12px}
.source-card{border:1px solid #e2e8f0;border-left:4px solid #2563eb;border-radius:8px;padding:10px 12px;margin:8px 0;background:#fff;font-size:13px}
.source-card.mating{border-left-color:#db2777}
.source-card header{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:6px}
.sheet-badge{font-size:11px;padding:1px 6px;border-radius:4px;background:#eff6ff;color:#1d4ed8}
.mating .sheet-badge{background:#fdf2f8;color:#be185d}
.remarks{display:grid;grid-template-columns:max-content 1fr;gap:4px 12px;margin:0}
.remarks dt{color:#64748b;font-size:12px}
.remarks dd{margin:0;white-space:pre-wrap;overflow-wrap:anywhere}
.litters{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin-top:8px}
.litter-title{font-size:12px;color:#be185d;font-weight:600}
.litter-chip{font-size:12px;padding:2px 8px;border-radius:999px;background:#fdf2f8;border:1px solid #fbcfe8;color:#831843}
.litter-chip b{margin-right:4px}
.comment{font-size:12px;color:#92400e;margin:6px 0 0}
.diff-box{margin-top:12px;padding:10px 12px;border-radius:8px;background:#fffbeb;border:1px solid #fde68a;font-size:13px}
.diff-row{display:flex;flex-wrap:wrap;gap:6px;align-items:baseline;margin-top:6px}
.diff-field{font-weight:600;min-width:90px}
.diff-value{background:#fff;border:1px solid #fde68a;border-radius:6px;padding:1px 8px}
.diff-value small{margin-left:6px;color:#94a3b8}
.raw{white-space:pre-wrap;overflow-wrap:anywhere;font-size:12px;max-height:360px;overflow:auto;background:#f8fafc;padding:10px;border-radius:6px}
</style>
