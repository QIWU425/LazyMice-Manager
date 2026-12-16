<template>
  <section class="tail-remainder" aria-label="本窝数量核对">
    <div class="row">
      <label>剪尾后剩余未编号 <el-input-number v-model="remaining" :min="0" :precision="0" :value-on-clear="null"
        aria-label="剪尾后剩余未编号只数" size="small" /> 只</label>
      <el-button v-if="suggested>0 && suggested!==remaining" size="small" link type="primary"
        @click="remaining=suggested">按原记录保留 {{ suggested }} 只</el-button>
    </div>
    <div class="summary" aria-live="polite">
      <span>原记录未编号 {{ previous ?? '若干' }} 只</span>
      <strong>本次编号 {{ actual }} 只</strong>
      <span v-if="remaining!=null">核对后本窝共 {{ (tagged||0)+actual+remaining }} 只</span>
    </div>
    <p v-if="remaining==null" class="warning">请填写剩余只数，全部完成请填 0。</p>
    <p v-else>按实际鼠号建档。全部完成填 0，分批登记请填仍未编号的只数。<span v-if="tagged">此前已编号 {{ tagged }} 只，已计入总数。</span></p>
  </section>
</template>
<script setup>
import {computed} from 'vue'
const props=defineProps({previous:Number,actual:{type:Number,required:true},tagged:Number})
const remaining=defineModel({type:Number})
const suggested=computed(()=>Math.max(0,(props.previous||0)-props.actual))
</script>
<style scoped>
.tail-remainder{padding:12px 14px;border-radius:9px;border:1px solid #d9e7f8;background:#f6faff;color:#263d58;margin:12px 0 16px;font-size:13px}
.row,.row label,.summary{display:flex;align-items:center;flex-wrap:wrap;gap:8px}
.row label{font-weight:550}
.row :deep(.el-input-number){width:110px}
.summary{gap:4px 15px;margin:9px 0 4px}
.summary strong{color:#1f60c8}
p{margin:0;color:#60748b;font-size:12px;line-height:1.6}.warning{color:#b45309}
</style>
