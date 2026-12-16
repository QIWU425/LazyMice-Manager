<template>
  <el-table :data="rows" size="small" border empty-text="无">
    <el-table-column prop="mouse_code" label="鼠号"><template #default="{row}"><b>{{ row.mouse_code }}</b></template></el-table-column>
    <el-table-column label="性别"><template #default="{row}"><span :class="['sex',row.gender]">{{ {M:'♂ 雄',F:'♀ 雌'}[row.gender]||'未知' }}</span></template></el-table-column>
    <el-table-column label="年龄"><template #default="{row}">{{ row.age_days==null?'—':`${row.age_days} 天（${row.age_weeks} 周）` }}</template></el-table-column>
    <el-table-column prop="dob" label="出生日期" />
    <el-table-column v-if="showCage" label="笼位"><template #default="{row}">{{ row.cage_code || '未入笼' }}</template></el-table-column>
    <el-table-column label="状态"><template #default="{row}">{{ row.status }}<span v-if="row.current_status" class="cur" :style="statusTagStyle(row.current_status)">{{ row.current_status }}</span></template></el-table-column>
    <el-table-column v-for="g in genes" :key="g" :label="g"><template #default="{row}"><span :class="{hl:g===highlight}">{{ row.genes[g] || '—' }}</span></template></el-table-column>
    <el-table-column prop="generation" label="代数" />
    <el-table-column prop="parents" label="亲本" show-overflow-tooltip />
  </el-table>
</template>
<script setup>
import {statusTagStyle} from '@/utils/mouseStatus'
defineProps({rows:{type:Array,default:()=>[]},genes:{type:Array,default:()=>[]},showCage:Boolean,highlight:{type:String,default:''}})
</script>
<style scoped>
.sex.M{color:#2563eb}.sex.F{color:#db2777}
.cur{display:inline-block;margin-left:4px;padding:0 5px;border:1px solid;border-radius:4px;font-size:11px;line-height:16px}
.hl{font-weight:700;color:#166534}
</style>
