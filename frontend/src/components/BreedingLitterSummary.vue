<template>
  <div class="litter-summary-panel">
    <template v-if="!available">
      <el-alert title="亲本窝次信息尚未加载：前后端版本未同步" type="warning" :closable="false" description="请重启对应的 MS 后端服务并刷新页面。当前接口缺少配对信息，不能据此判断为 0 窝。" />
      <p v-for="(l,i) in pendingLitters" :key="i" class="muted">当前整窝登记：{{ l.birth_date }} 出生 · {{ l.count??'若干' }}只（亲本配对信息待加载）</p>
    </template>
    <template v-else>
    <div class="current-heading"><b>当前未分笼 Litter · {{ currentLitters.length }} 窝</b><small class="muted">包括未编号、已剪尾待鉴定及已鉴定但仍未分笼的幼鼠</small></div>
    <p v-if="!currentLitters.length" class="muted">暂无登记为仍在本繁育笼的幼鼠。已分笼的个体不列入当前窝次。</p>
    <div v-for="l in currentLitters" :key="l.key" class="current-litter">
      <b>{{ l.label || '窝次未登记' }} · {{ l.birth_date || '出生日期待补' }}</b>
      <div><span v-if="l.unnumbered_count===null || l.unnumbered_count>0">未编号 {{ l.unnumbered_count??'若干' }} 只；</span><span v-if="l.numbered_count">已编号仍在笼 {{ l.numbered_count }} 只；</span><strong v-if="l.sampled_pending_count" class="pending-result">已剪尾待鉴定 {{ l.sampled_pending_count }} 只</strong></div>
      <div v-if="l.mouse_codes.length" class="muted">鼠号：{{ l.mouse_codes.join('、') }}</div>
      <div v-if="l.parentage_pending" class="location-warning">亲本配对待确认，当前整窝／个体记录已保留；不会按笼号自动归给新亲本。</div>
      <div v-else class="muted">配对 #{{ l.cycle_id }}：{{ l.parents.map(p=>`${roles[p.role]||'亲本'} ${p.mouse_code}`).join('；') }}</div>
      <div v-if="l.recorded_parents" class="muted">本窝原登记亲本：{{ l.recorded_parents }}</div>
      <div v-if="l.notes" class="phase-note">{{ l.notes }}</div>
    </div>
    <LazyDetails class="history-panel">
    <template #summary>查看亲本配对与历史窝次</template>
    <div class="summary-heading"><b>亲本关联历史 · {{ count }} 窝</b><small>按亲本和配对阶段归属；含已分笼的历史登记</small><el-button v-if="hiddenCount" link size="small" @click="showHidden=!showHidden">{{ showHidden?'收起':'展开' }}已隐藏配对（{{ hiddenCount }}）</el-button></div>
    <p v-if="!cycles.length" class="muted">这些亲本尚无可展示的配对窝次记录。已标记整窝死亡／丢失的记录不在此处展示。</p>
    <LazyDetails v-for="cycle in shown" :key="cycle.id" :initial-open="!!cycle.expanded" class="pairing-stage">
      <template #summary><b>配对 #{{ cycle.id }}</b><span>{{ cycle.mating_date || '日期未登记' }}</span><span>{{ cycle.litters.length }} 窝</span><em>{{ cycle.matches_current_parents?'与当前亲本一致':'该亲本的其他配对阶段' }}</em></template>
      <div class="phase-toolbar"><span v-if="cycle.closed_on" class="muted">阶段结束／更换日期：{{ cycle.closed_on }}</span><el-button link size="small" @click="$emit('visibility',cycle,!cycle.hidden)">{{ cycle.hidden?'恢复显示':'隐藏此配对阶段' }}</el-button></div>
      <div class="pairing-parents"><div v-for="(p,index) in cycle.parents" :key="p.mouse_id??index">{{ roles[p.role]||'亲本' }} {{ p.mouse_code }}<span v-if="p.removed_on" class="departed"> · 已移出：{{ p.removed_on }} · {{ p.removal_note||'去向未记录' }}</span><span v-else-if="p.current_cage_id!==cageId" class="muted"> · 当前档案：{{ p.current_cage_code||p.current_status||'位置待确认' }}（位置与本笼不同，需核对分笼记录）</span><span v-if="p.removed_on&&p.current_cage_id===cageId&&p.current_status!=='死亡'" class="location-warning">（档案位置仍为本笼，请核对分笼记录）</span></div><span v-if="!cycle.parents.length">亲本待确认</span></div>
      <p v-if="!cycle.matches_current_parents" class="muted">关联当前存活亲本：{{ cycle.linked_parent_codes.join('、') }}。原窝次仍属于上方登记的亲本组合。</p>
      <p v-if="cycle.notes" class="muted phase-note">{{ cycle.notes }}</p>
      <div v-if="cycle.litters.length" class="litter-table-wrap"><table class="litter-table">
        <thead><tr><th>窝次</th><th>出生日期</th><th>出生／登记数</th><th>性别记录</th><th>记录状态</th><th>备注</th></tr></thead>
        <tbody><tr v-for="l in cycle.litters" :key="l.id"><td><b>{{ l.label || '未编窝次' }}</b></td><td>{{ l.birth_date || '未登记' }}</td><td>{{ l.total_count??'若干' }}只</td><td>{{ l.male_count!=null||l.female_count!=null?`${l.male_count??'?'}M / ${l.female_count??'?'}F`:'未记录' }}</td><td>{{ states[l.state]||l.state }}</td><td class="litter-note">{{ l.notes||'—' }}</td></tr></tbody>
      </table></div>
      <p v-else class="muted">本阶段尚无可展示的窝次。</p>
    </LazyDetails>
    <small v-if="count" class="muted">数量为各窝的出生或登记数，不代表当前存活数量；历史记录不会自动改归新亲本。</small>
    </LazyDetails>
    </template>
  </div>
</template>
<script setup>
import {computed,ref} from 'vue'
import LazyDetails from '@/components/LazyDetails.vue'
const props=defineProps({cycles:{type:Array,default:()=>[]},cageId:Number,available:{type:Boolean,default:true},pendingLitters:{type:Array,default:()=>[]},currentLitters:{type:Array,default:()=>[]}})
defineEmits(['visibility'])
const showHidden=ref(false),hiddenCount=computed(()=>props.cycles.filter(c=>c.hidden).length)
const shown=computed(()=>props.cycles.filter(c=>showHidden.value||!c.hidden))
const count=computed(()=>shown.value.reduce((n,c)=>n+c.litters.length,0))
const roles={father:'父本',mother:'母本',unknown:'亲本'},states={current:'当前未编号',historical:'历史窝次',resolved:'已编号／处理'}
</script>
<style scoped>
.litter-summary-panel{margin-top:12px;padding:12px;background:#fff8fb;border:1px solid #f4cddd;border-radius:8px}.summary-heading{display:flex;flex-wrap:wrap;gap:6px 16px;margin-bottom:8px}.summary-heading small,.muted{font-size:12px;color:#64748b}.pairing-stage{border-top:1px solid #f0dce4;padding:8px 0}.pairing-stage>:deep(summary){line-height:1.8}.pairing-stage>:deep(summary)>*{margin-right:12px}.pairing-stage em{font-style:normal;font-size:12px;color:#9d174d}.pairing-parents{margin:6px 0;font-size:13px;font-weight:600;overflow-wrap:anywhere}.phase-note{white-space:pre-wrap}.litter-table-wrap{overflow:auto}.litter-table{border-collapse:collapse;width:100%;min-width:600px;background:white;font-size:12px}.litter-table th,.litter-table td{border:1px solid #e2e8f0;padding:7px 9px;text-align:left;vertical-align:top;white-space:nowrap}.litter-table th{background:#f8fafc;color:#64748b}.litter-table .litter-note{min-width:150px;max-width:280px;white-space:pre-wrap;overflow-wrap:anywhere}
.phase-toolbar{display:flex;justify-content:space-between;gap:8px;align-items:center;margin:4px 0}.departed{color:#9f1239;font-weight:500}.location-warning{color:#b45309;font-size:12px}
.current-heading{display:flex;gap:8px 16px;flex-wrap:wrap}.current-litter{background:white;border:1px solid #eed9e2;border-radius:6px;padding:10px;margin:8px 0;line-height:1.8;overflow-wrap:anywhere}.pending-result{color:#b45309}.history-panel{margin-top:12px}.history-panel>:deep(summary){color:#64748b;font-size:13px;margin-bottom:8px}
</style>
