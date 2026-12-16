<template>
  <article class="plan">
    <header>
      <strong>{{ plan.scheduled_on }} <small>{{ weekday }}</small></strong>
      <span class="plan-label">{{ plan.schedule_label }}</span>
      <span v-for="strain in plan.strains" :key="strain" class="strain">{{ strain }}</span>
      <span v-if="showOwner" class="lab-muted">负责人 {{ plan.owner }}</span>
      <span class="progress">{{ plan.progress.recorded }}/{{ plan.progress.total }} 项已登记<span v-if="skipped"> · {{ skipped }} 项未完成</span></span>
      <el-button v-if="!history&&plan.can_manage_plan" type="primary" plain size="small" @click="$emit('finish',plan)">此清单已完成</el-button>
    </header>
    <p v-if="history" class="execution-note">{{ plan.execution_closed?.by }} · {{ (plan.execution_closed?.at||'').slice(0,10) }} 确认完成<span v-if="unrecorded"> · {{ unrecorded }} 项无逐项登记</span></p>
    <p v-else-if="!plan.items.length" class="execution-note">所有项目均已登记，可以确认整份清单。</p>
    <section v-for="building in plan.buildings.filter(b=>b.items.length)" :key="building.id">
      <h4 class="building-heading">{{ building.label }}</h4>
      <template v-for="kind in workSections" :key="kind.kind">
        <div v-for="group in building.display_groups.filter(i=>workSection(i)===kind.kind)" :key="group.key" class="item"
          :class="{unfinished:(history&&group.result?.state!=='done')||group.result?.state==='not_done'}">
          <span class="kind-tag" :class="kind.kind">{{ kind.label }}</span>
          <div class="item-main">
            <div class="item-meta"><span>{{ group.location }}</span><b v-if="(history&&group.result?.state!=='done')||group.result?.state==='not_done'">未完成</b></div>
            <div class="item-action">{{ group.action }}<span v-if="group.action.includes('本笼清空')" class="clearance-badge">本笼清空</span></div>
            <div v-for="note in group.notes" :key="note" class="lab-muted">{{ note }}</div>
            <component :is="group.member_keys.length>1?'details':'div'" :open="group.member_keys.length>1&&history&&group.result?.state!=='done' ? true : undefined">
              <summary v-if="group.member_keys.length>1">逐项登记与记录（{{ group.member_keys.length }} 项）</summary>
              <div v-for="member in building.items.filter(i=>group.member_keys.includes(i.key))" :key="member.key" class="member">
                <span v-if="group.member_keys.length>1&&member.mouse_codes?.length">{{ member.mouse_codes.join('、') }}</span>
                <div v-if="member.result?.state==='done'" class="result done">
                  {{ member.result.on_date }} 由 {{ member.result.by }} 登记完成
                  <span v-for="line in member.result.summary" :key="line" class="summary">{{ line }}</span>
                </div>
                <div v-else-if="member.result?.note" class="result unfinished-note">{{ member.result.note }}</div>
                <div v-if="!history&&canRecord&&!member.result" class="item-buttons">
                  <el-button size="small" type="success" @click="$emit('record',plan,member,'done')">已完成</el-button>
                  <el-button size="small" @click="$emit('record',plan,member,'not_done')">未完成</el-button>
                </div>
              </div>
            </component>
          </div>
        </div>
      </template>
    </section>
  </article>
</template>

<script setup>
import {computed} from 'vue'
import {workSections,workSection} from '@/utils/workSections'

const props=defineProps({plan:{type:Object,required:true},history:Boolean,showOwner:Boolean,canRecord:Boolean})
defineEmits(['record','finish'])
const weekday=computed(()=> '周'+'日一二三四五六'[new Date(props.plan.scheduled_on+'T00:00:00Z').getUTCDay()])
const skipped=computed(()=>props.plan.progress.recorded-props.plan.progress.done)
const unrecorded=computed(()=>props.plan.progress.total-props.plan.progress.recorded)
</script>

<style scoped>
.plan{border:1px solid #e2e8f0;border-radius:10px;margin-bottom:10px;overflow:hidden}
header{display:flex;flex-wrap:wrap;align-items:center;gap:8px;padding:8px 12px;background:#f8fafc;border-bottom:1px solid #e2e8f0}
header small,.item-meta{font-size:12px;color:#475569}.plan-label,.strain{font-size:12px;color:#1d4ed8}
.strain{border-radius:999px;padding:0 7px;background:#eff6ff}
.progress{margin-left:auto;color:#475569;font-size:12px;font-weight:600}
.execution-note{font-size:13px;color:#475569;margin:8px 12px}
.building-heading{margin:10px 12px 4px;font-size:13px;color:#1e3a8a}
.item{display:flex;align-items:flex-start;gap:10px;padding:8px 12px;border-bottom:1px solid #f1f5f9;border-left:3px solid transparent}
.item.unfinished{background:#fff7ed;border-left-color:#ea580c}.item-meta b,.unfinished-note{color:#9a3412}
.item-meta{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.kind-tag{font-size:11px;padding:1px 6px;border-radius:4px;color:#fff;background:#475569;white-space:nowrap}
.kind-tag.takeout{background:#ffedd5;color:#9a3412}.kind-tag.cull{background:#b91c1c}.kind-tag.tail{background:#1d4ed8}.kind-tag.split{background:#6d28d9}.kind-tag.feedback{background:#0f766e}
.item-main{flex:1;min-width:0;overflow-wrap:anywhere}.item-action{color:#0f172a;font-size:13px}
.clearance-badge{display:inline-block;margin-left:6px;font-size:11px;font-weight:700;padding:1px 7px;border-radius:999px;background:#fef3c7;color:#b45309;border:1px solid #f59e0b;vertical-align:1px}
summary{cursor:pointer;color:#1e40af;font-size:12px;margin:4px 0}
.member{display:flex;align-items:center;flex-wrap:wrap;gap:5px;margin-top:3px}
.result{font-size:12px;white-space:pre-wrap}.result.done{color:#166534}.summary{display:block;color:#475569}
.item-buttons{display:flex;gap:5px;flex-wrap:wrap}.item-buttons .el-button+.el-button{margin-left:0}
</style>
