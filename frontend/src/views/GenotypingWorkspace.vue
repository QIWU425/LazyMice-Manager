<template>
  <div class="genotyping-workspace">
    <GelBoardHistory v-if="auth.canManageLab" />
    <section class="lab-panel">
      <div class="lab-toolbar">
        <h2 class="lab-title">剪尾与鉴定记录</h2>
        <el-button v-if="auth.isAdmin" plain :disabled="!ready" @click="openSettings">规则与品系基因</el-button>
        <el-button @click="router.push('/genotypes-history')">历史鉴定记录</el-button>
        <el-button v-if="!ready" :loading="initializing" @click="loadOptions">重新加载</el-button>
      </div>
      <el-tabs v-model="tab" class="record-tabs">
        <el-tab-pane :label="'待剪尾（'+queue.length+'）'" name="queue">
          <div class="lab-toolbar">
            <el-select v-model="strainFilter" clearable placeholder="全部品系" aria-label="待剪尾品系" @change="loadQueue">
              <el-option v-for="s in strains" :key="s" :label="s" :value="s"/>
            </el-select>
            <el-checkbox v-model="includeUpcoming" @change="loadQueue">显示未满 {{ options.settings.tail_age_days }} 天的整窝幼鼠</el-checkbox>
            <el-button :loading="loading" @click="loadQueue">刷新</el-button>
            <el-button v-if="auth.canManageLab" type="primary" :disabled="loading||!selected.length" :loading="starting"
              @click="start(selected)">进入画板{{ selected.length ? '（'+selected.length+' 只）' : '' }}</el-button>
          </div>
          <p class="lab-muted">已编号小鼠可直接勾选进入画板。未编号整窝请先到「Litter 窝次」登记。补充鉴定或复检可从小鼠列表选鼠。</p>
          <el-table :data="queue" v-loading="loading" class="lab-table queue" size="small" stripe max-height="490"
            @selection-change="selected=$event" empty-text="暂无符合条件的小鼠">
            <el-table-column v-if="auth.canManageLab" type="selection" width="42" :selectable="selectable"/>
            <el-table-column label="鼠号 / 整窝" min-width="145">
              <template #default="{row}">{{ row.mouse_code }}<span v-if="row.kind==='litter'">（{{ row.count??'若干' }}只）</span></template>
            </el-table-column>
            <el-table-column prop="strain" label="品系" min-width="95"/>
            <el-table-column prop="cage_code" label="笼位" min-width="95"/>
            <el-table-column prop="parents" label="父母" min-width="145" show-overflow-tooltip/>
            <el-table-column prop="generation" label="代数" width="64"/>
            <el-table-column prop="dob" label="出生日期" width="110"/>
            <el-table-column prop="due_date" label="到期日期" width="110"/>
            <el-table-column label="状态" width="86"><template #default="{row}">
              <el-tag :type="row.due?'warning':'info'" size="small">{{ row.due?'待剪尾':'未到期' }}</el-tag>
            </template></el-table-column>
            <el-table-column v-if="auth.canManageLab" label="操作" width="192" fixed="right">
              <template #default="{row}">
                <template v-if="canManage(row)">
                  <el-button v-if="selectable(row)" link type="primary" :disabled="starting" @click="start([row])">进入画板</el-button>
                  <el-button v-else link type="primary" @click="register(row)">{{ row.kind!=='litter'?'核实身份':row.count===null?'补数量':'登记鼠号' }}</el-button>
                  <el-button link @click="exclude(row)">{{row.kind==='litter'?'暂停提醒':'排除'}}</el-button>
                </template>
              </template>
            </el-table-column>
          </el-table>
        </el-tab-pane>
        <el-tab-pane :label="'鉴定批次（'+batches.length+'）'" name="batches">
          <div class="lab-toolbar">
            <el-input v-model="keyword" placeholder="搜索批次、品系或负责人" clearable aria-label="搜索鉴定批次"/>
            <el-button :loading="batchLoading" @click="loadBatches">刷新</el-button>
            <span class="lab-muted">按品系归档。批次和旧草稿仅供查阅。</span>
          </div>
          <el-table :data="matchingBatches" class="lab-table batches" stripe max-height="490" empty-text="暂无匹配的鉴定批次">
            <el-table-column prop="title" label="批次名称" min-width="205" show-overflow-tooltip/>
            <el-table-column prop="strain" label="品系" min-width="120"/>
            <el-table-column prop="owner" label="负责人" min-width="115"/>
            <el-table-column label="状态" width="95"><template #default="{row}">{{ row.committed?'已归档':'旧草稿' }}</template></el-table-column>
            <el-table-column prop="recorded_on" label="填写日期" width="115"/>
            <el-table-column label="操作" width="108" fixed="right"><template #default="{row}">
              <el-button link type="primary" :loading="opening===row.id" :disabled="opening!==null" @click="openBatch(row.id)">查看记录</el-button>
            </template></el-table-column>
          </el-table>
        </el-tab-pane>
      </el-tabs>
    </section>
    <GelBatchRecord v-if="batch" :batch="batch" :cages="cages" :may-view-images="canManage(batch)" @close="batch=null"/>
    <el-dialog v-model="settingsOpen" title="剪尾规则与多基因配置" width="min(600px,95vw)">
      <el-form label-position="top">
        <el-form-item label="出生满多少天标记待剪尾">
          <el-input-number v-model="settingsForm.tail_age_days" :min="1" :max="180"/>
        </el-form-item>
        <div v-for="(r,i) in geneRows" :key="i" class="gene-config-row">
          <el-input v-model="r.strain" placeholder="品系" aria-label="品系"/>
          <el-input v-model="r.genes" placeholder="基因名称，以逗号分隔" aria-label="基因名称"/>
          <el-button @click="geneRows.splice(i,1)">移除</el-button>
        </div>
        <el-button @click="geneRows.push({strain:'',genes:''})">添加品系配置</el-button>
      </el-form>
      <template #footer><el-button type="primary" :loading="busy" @click="saveSettings">保存规则</el-button></template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, shallowRef, reactive, computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { qiwulabApi } from '@/api'
import { useAuthStore } from '@/stores/auth'
import { apiErrorMessage } from '@/utils/apiError'
import GelBoardHistory from '@/components/GelBoardHistory.vue'
import GelBatchRecord from '@/components/GelBatchRecord.vue'

const router=useRouter(), auth=useAuthStore()
const options=reactive({strains:[],settings:{tail_age_days:21,strain_genes:{}}})
const tab=ref('queue'), ready=ref(false), initializing=ref(false), busy=ref(false)
const strains=computed(()=>auth.isAdmin?options.strains:options.my_strains||[])
const queue=shallowRef([]), selected=shallowRef([]), includeUpcoming=ref(false), strainFilter=ref('')
const loading=ref(false), starting=ref(false)
const batches=shallowRef([]), batch=shallowRef(null), cages=shallowRef([]), opening=ref(null)
const keyword=ref(''), batchLoading=ref(false)
const matchingBatches=computed(()=>{
  const key=keyword.value.trim().toLowerCase()
  return batches.value.filter(row=>[row.title,row.strain,row.owner].some(v=>v?.toLowerCase().includes(key)))
})
function canManage(row) {
  return auth.isAdmin || (auth.canManageLab && strains.value.includes(row.strain))
}
function selectable(row) {
  return canManage(row) && row.kind==='mouse' && !row.identity_pending
}
function register(row) {
  const query=row.kind==='litter'?{sheet:'litters',cage_id:row.cage_id}:{strain:row.strain,cage_id:row.cage_id}
  router.push({path:'/mice',query})
}
async function start(rows) {
  if(starting.value||!rows.length||!rows.every(selectable))return
  if(rows.length>500)return ElMessage.warning('每个画板最多 500 只小鼠')
  starting.value=true
  try{
    const created=await qiwulabApi.startGelBoard(rows.map(({id,mouse_code,strain})=>({id,mouse_code,strain})))
    await router.push('/genotypes/board/'+created.id)
  }catch(e){fail(e)}
  finally{starting.value=false}
}
async function loadOptions() {
  initializing.value=true
  try{Object.assign(options,await qiwulabApi.options()); ready.value=true}
  catch(e){fail(e)}
  finally{initializing.value=false}
}
async function loadBatches() {
  batchLoading.value=true
  try{batches.value=await qiwulabApi.batches()}
  catch(e){fail(e)}
  finally{batchLoading.value=false}
}
async function openBatch(id) {
  if(opening.value!==null)return
  opening.value=id
  try{
    batch.value=await qiwulabApi.batch(id)
    if(!cages.value.length)cages.value=(await qiwulabApi.housing()).cages
  }catch(e){fail(e)}
  finally{opening.value=null}
}
function fail(e){ElMessage.error(apiErrorMessage(e,'操作未完成，请刷新页面后重试；若仍失败，请联系管理员'))}
let queueRequest=0
async function loadQueue(){
  const request=++queueRequest
  loading.value=true
  try{
    const rows=await qiwulabApi.tailQueue({include_upcoming:includeUpcoming.value,strain:strainFilter.value})
    if(request===queueRequest)queue.value=rows
  }catch(e){if(request===queueRequest)fail(e)}
  finally{if(request===queueRequest)loading.value=false}
}
async function exclude(row){try{const litter=row.kind==='litter';await ElMessageBox.confirm(litter?'暂停后，这窝暂时不会出现在待剪尾队列。可在小鼠列表的对应窝次恢复提醒或登记已剪尾。':'该记录会从自动待剪尾队列排除，原始档案仍保留。',litter?'暂停剪尾提醒':'排除提醒');if(litter)await qiwulabApi.excludeLitter(row.id,true);else await qiwulabApi.profile(row.id,{tail_excluded:true,expected_updated_at:row.updated_at??''});await loadQueue()}catch(e){if(e!=='cancel'&&e!=='close')fail(e)}}
const settingsOpen=ref(false),settingsForm=reactive({tail_age_days:21}),geneRows=ref([])
function openSettings(){settingsForm.tail_age_days=options.settings.tail_age_days;geneRows.value=Object.entries(options.settings.strain_genes).map(([strain,genes])=>({strain,genes:genes.join(', ')}));settingsOpen.value=true}
async function saveSettings(){
  busy.value=true
  try{
    const pairs=geneRows.value.map(r=>[r.strain.trim(),r.genes.split(/[,，]/).map(s=>s.trim()).filter(Boolean)])
    if(pairs.some(([name])=>!name)||new Set(pairs.map(([name])=>name)).size!==pairs.length)
      return ElMessage.warning('请填写品系名称，并检查是否重复')
    options.settings=await qiwulabApi.settings({...settingsForm,strain_genes:Object.fromEntries(pairs)})
    settingsOpen.value=false
    await loadQueue()
    ElMessage.success('规则已保存')
  }catch(e){fail(e)}
  finally{busy.value=false}
}
onMounted(()=>{loadOptions();loadQueue();loadBatches()})
</script>

<style scoped>
.genotyping-workspace{display:grid;gap:16px;min-width:0;grid-template-columns:minmax(0,1fr)}
.genotyping-workspace :deep(.lab-panel){min-width:0;margin:0}
.lab-toolbar{flex-wrap:wrap;gap:10px}
.lab-toolbar .el-select{width:min(200px,100%)}
.lab-toolbar .el-input{width:min(270px,100%)}
.lab-toolbar .el-button+.el-button{margin-left:0}
.lab-muted{font-size:13px;margin:0 0 12px;line-height:1.6}
.lab-toolbar .lab-muted{margin:0}
.gene-config-row{display:grid;grid-template-columns:minmax(72px,1fr) minmax(110px,2fr) auto;gap:8px;margin-bottom:10px}
</style>
