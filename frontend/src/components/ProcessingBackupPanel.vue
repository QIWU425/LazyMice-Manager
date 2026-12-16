<template>
  <section class="processing-backup">
    <header>
      <h3>处理后 Excel 备份</h3>
      <div class="controls">
        <el-date-picker v-model="day" value-format="YYYY-MM-DD" type="date" :clearable="false" aria-label="备份计划日期" />
        <el-button :loading="loading" @click="refresh(true)">刷新</el-button>
        <el-button type="primary" :disabled="!canQueue || loading" :loading="queuing" @click="queue">
          {{ info?.revisions.length?'补录后重导新版':'补建该日备份' }}
        </el-button>
      </div>
    </header>
    <template v-if="info">
      <p v-if="info.configured" class="lab-muted">写入目录 <code>{{ info.directory }}</code></p>
      <p v-else class="lab-muted">请在容器的数据目录下创建 <code>processing-backups</code> 文件夹。使用其他挂载目录时，设置 <code>QIWULAB_PROCESSING_BACKUP_DIR</code> 并重启容器。</p>
      <p v-if="!info.plan_count" class="lab-muted">所选日期没有有效清单。</p>
      <p v-else-if="info.waiting.length" class="waiting">等待确认 {{ info.waiting.map(p=>`${p.owner}（清单 ${p.plan_id}）`).join('、') }}</p>
      <p v-else-if="info.pending" class="lab-muted">{{ info.ready_at && new Date(info.ready_at)>new Date() ? `已全部确认，${format(info.ready_at)} 后导出。` : '已排队，后台会处理本次导出。' }}</p>
      <el-alert v-if="info.error" type="warning" :closable="false" show-icon :title="`最近一次导出失败，后台将重试。${info.error}`" />
      <el-table v-if="info.revisions.length" :data="info.revisions.slice().reverse()" size="small" aria-label="Excel 备份版本">
        <el-table-column prop="number" label="版本" width="68" />
        <el-table-column prop="filename" label="NAS 文件名" min-width="235" />
        <el-table-column label="快照时间" width="172"><template #default="{row}">{{ format(row.exported_at) }}</template></el-table-column>
      </el-table>
    </template>
  </section>
</template>

<script setup>
import {computed,onBeforeUnmount,ref,watch} from 'vue'
import {ElMessage,ElMessageBox} from 'element-plus'
import {importExportApi} from '@/api'
import {apiErrorMessage} from '@/utils/apiError'

const day=ref(new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Shanghai'}).format(new Date()))
const info=ref(null),loading=ref(false),queuing=ref(false)
const canQueue=computed(()=>info.value?.configured&&info.value.plan_count>0&&!info.value.waiting.length&&!info.value.pending)
const format=value=>value?.slice(0,16).replace('T',' ')||''
let request=0
async function refresh(showErrors=false){
  const selected=day.value
  const id=++request
  if(showErrors)loading.value=true
  try{
    const result=await importExportApi.processingBackup(selected)
    if(id===request)info.value=result
  }catch(e){if(id===request&&showErrors)ElMessage.error(apiErrorMessage(e,'备份状态加载失败'))}
  finally{if(id===request)loading.value=false}
}
watch(day,()=>{info.value=null;refresh(true)},{immediate:true})
const timer=setInterval(()=>{if(!loading.value&&!queuing.value)refresh()},15000)
onBeforeUnmount(()=>clearInterval(timer))
async function queue(){
  if(!canQueue.value||queuing.value)return
  const selected=day.value
  try{
    await ElMessageBox.confirm(`为 ${selected} 生成当前数据的快照？已经存在的备份会保留。`,'确认生成 Excel',{type:'warning'})
    if(day.value!==selected)return
    queuing.value=true
    await importExportApi.reexportProcessingBackup(selected)
    ElMessage.success('备份任务已加入后台队列')
    await refresh(true)
  }catch(e){if(!['cancel','close'].includes(e))ElMessage.error(apiErrorMessage(e,'备份任务提交失败'))}
  finally{queuing.value=false}
}
</script>

<style scoped>
.processing-backup{margin-top:16px;padding:14px 16px;background:#fff;border:1px solid #e2e8f0;border-radius:12px}
header,.controls{display:flex;align-items:center;flex-wrap:wrap;gap:8px}
header{justify-content:space-between}h3{font-size:16px;font-weight:600;margin:0}
.controls .el-button+.el-button{margin-left:0}.waiting{color:#9a3412}
code{overflow-wrap:anywhere}.el-alert,.el-table{margin-top:8px}
</style>
