<template>
  <div>
    <div class="lab-panel"><div class="lab-toolbar"><h2 class="lab-title">品系间小鼠移交</h2><el-button v-if="auth.canManageLab" type="primary" @click="openRequest">申请接收小鼠</el-button><el-button @click="load">刷新</el-button></div>
      <p class="lab-muted">接收品系负责人提出申请，来源品系负责人确认后，小鼠转入接收品系和指定笼位。原鼠号、基因结果及历史鉴定记录保留。</p></div>
    <div class="lab-panel"><el-table :data="requests" stripe scrollbar-always-on>
      <el-table-column prop="source_strain" label="来源品系"/><el-table-column prop="target_strain" label="接收品系"/>
      <el-table-column label="小鼠" min-width="180"><template #default="{row}">{{ row.snapshot.map(m=>m.mouse_code).join('、') }}</template></el-table-column>
      <el-table-column prop="requester" label="申请人"/><el-table-column prop="reason" label="用途 / 申请原因" min-width="200" show-overflow-tooltip/>
      <el-table-column label="状态"><template #default="{row}">{{ statuses[row.status] }}</template></el-table-column>
      <el-table-column prop="reviewer" label="处理人"/><el-table-column label="接收笼位"><template #default="{row}">{{ cagesById.get(row.target_cage_id)?.cage_code || '笼位已移除' }}</template></el-table-column>
      <el-table-column label="操作" fixed="right"><template #default="{row}"><el-button v-if="row.can_review && auth.canManageLab" link type="primary" @click="decide(row,'approve')">接收申请</el-button><el-button v-if="row.can_review && auth.canManageLab" link type="danger" @click="decide(row,'reject')">拒绝</el-button><el-button v-if="row.can_cancel && auth.canManageLab" link @click="decide(row,'cancel')">撤回</el-button></template></el-table-column>
    </el-table></div>
    <el-dialog v-model="opened" title="申请接收其他品系的小鼠" width="min(880px, 96vw)" :close-on-click-modal="false">
      <el-form v-loading="opening" :aria-busy="opening" label-position="top" :disabled="busy||opening">
        <div class="lab-toolbar">
          <el-form-item label="接收品系（自己负责）"><el-select v-model="form.target_strain" @change="targetChanged"><el-option v-for="s in targets" :key="s" :label="s" :value="s"/></el-select></el-form-item>
          <el-form-item label="接收笼位"><el-select-v2 v-model="form.target_cage_id" :options="targetCages" filterable placeholder="选择实际接收笼位"/></el-form-item>
          <el-form-item label="来源品系"><el-select v-model="form.source_strain" @change="sourceChanged"><el-option v-for="s in sources" :key="s" :label="s" :value="s"/></el-select></el-form-item>
        </div>
        <el-form-item label="按鼠号或笼号查找"><el-input v-model="keyword" clearable maxlength="128" placeholder="输入鼠号或笼号" @input="searchCandidates" /></el-form-item>
        <el-table :key="selectionKey" v-loading="fetching" :data="candidates" height="260" row-key="id" @selection-change="selectRows">
          <el-table-column type="selection" width="42" reserve-selection/><el-table-column prop="mouse_code" label="鼠号" min-width="130"/><el-table-column prop="cage_code" label="来源笼位"/><el-table-column prop="gender" label="性别"/><el-table-column prop="dob" label="出生日期"/><el-table-column prop="notes" label="原备注" min-width="200" show-overflow-tooltip/>
        </el-table>
        <el-pagination v-if="form.source_strain" v-model:current-page="page" :page-size="50" :total="total" layout="total, prev, pager, next" @current-change="loadCandidates" />
        <p v-if="selected.length" class="lab-muted">已选 {{ selected.map(m=>m.mouse_code).join('、') }} <el-button link type="primary" @click="clearSelected">清空所选</el-button></p>
        <el-form-item label="用途 / 申请原因" required class="mt-4"><el-input v-model="form.reason" type="textarea" :rows="3" maxlength="5000"/></el-form-item>
      </el-form>
      <template #footer><el-button @click="opened=false" :disabled="busy">取消</el-button><el-button type="primary" :loading="busy" :disabled="opening||fetching" @click="submit">提交申请（{{ form.mouse_ids.length }} 只）</el-button></template>
    </el-dialog>
  </div>
</template>
<script setup>
import {computed,onMounted,onBeforeUnmount,reactive,ref,shallowRef} from 'vue'
import {ElMessage,ElMessageBox} from 'element-plus'
import {qiwulabApi} from '@/api'
import {useAuthStore} from '@/stores/auth'
const auth=useAuthStore(),options=reactive({strains:[],my_strains:[]}),requests=shallowRef([]),cages=shallowRef([]),candidates=shallowRef([]),keyword=ref(''),opened=ref(false),busy=ref(false)
const statuses={pending:'待确认',approved:'已移交',rejected:'已拒绝',cancelled:'已撤回'}
const form=reactive({source_strain:'',target_strain:'',target_cage_id:null,mouse_ids:[],reason:''})
const opening=ref(false)
const targets=computed(()=>auth.isAdmin?options.strains:options.my_strains)
const sources=computed(()=>options.strains.filter(s=>s!==form.target_strain))
const cagesById=computed(()=>new Map(cages.value.map(c=>[c.id,c])))
const targetCages=computed(()=>cages.value.filter(c=>c.strain===form.target_strain && !c.reserved)
  .map(c=>({value:c.id,label:c.cage_code+' · '+c.room})))
const page=ref(1), total=ref(0), fetching=ref(false), selected=ref([]), selectionKey=ref(0)
let candidateRequest=0, listRequest=0, dialogRequest=0, searchTimer
function selectRows(rows){
  selected.value = rows.filter(row => row.strain === form.source_strain)
  form.mouse_ids = selected.value.map(m=>m.id)
}
function clearSelected(){
  selectionKey.value++
  selected.value=[]
  form.mouse_ids=[]
}
function targetChanged(){
  form.target_cage_id=null
  if(form.target_strain===form.source_strain){
    form.source_strain=''
    sourceChanged()
  }
}
function sourceChanged(){
  clearSelected()
  keyword.value=''
  page.value=1
  total.value=0
  candidates.value=[]
  loadCandidates()
}
function searchCandidates(){
  clearTimeout(searchTimer)
  candidateRequest++
  fetching.value=true
  searchTimer=setTimeout(()=>{page.value=1;loadCandidates()},240)
}
onBeforeUnmount(()=>{clearTimeout(searchTimer);candidateRequest++;listRequest++;dialogRequest++})
function fail(e){ElMessage.error(typeof e.response?.data?.detail==='string'?e.response.data.detail:'操作失败，请核对填写内容')}
async function load(){
  const request=++listRequest
  try {
    const [o,h,r]=await Promise.all([qiwulabApi.options(),qiwulabApi.housing(),qiwulabApi.strainTransfers()])
    if(request!==listRequest)return false
    Object.assign(options,o)
    cages.value=h.cages
    requests.value=r
    return true
  } catch(e) {
    if(request===listRequest)fail(e)
    return false
  }
}
async function openRequest(){
  if(busy.value||opened.value)return
  const request=++dialogRequest
  opening.value=true
  Object.assign(form,{source_strain:'',target_strain:'',target_cage_id:null,mouse_ids:[],reason:''})
  sourceChanged()
  opened.value=true
  const ready=await load()
  if(request!==dialogRequest)return
  opening.value=false
  if(!ready||!auth.canManageLab){opened.value=false;return}
  if(opened.value)form.target_strain=targets.value[0]||''
}
async function loadCandidates(){
  clearTimeout(searchTimer)
  const request=++candidateRequest
  if(!form.source_strain){fetching.value=false;return}
  fetching.value=true
  try{
    const result=await qiwulabApi.mice({scope:'all',strain:form.source_strain,lifecycle:'alive',transfer_search:keyword.value.trim(),page:page.value,page_size:50})
    if(request!==candidateRequest)return
    candidates.value=result.items
    total.value=result.total
  }catch(e){
    if(request===candidateRequest){candidates.value=[];total.value=0;fail(e)}
  }finally{if(request===candidateRequest)fetching.value=false}
}
async function submit(){
  if(!opened.value||opening.value||busy.value||fetching.value)return
  if(form.mouse_ids.length>100)return ElMessage.warning('每次最多移交100只小鼠')
  if(!form.target_strain||!form.source_strain||!form.target_cage_id||!form.mouse_ids.length||!form.reason.trim()){
    return ElMessage.warning('请选择品系、接收笼位和小鼠，并填写申请原因')
  }
  const expected_sources=Object.fromEntries(selected.value.map(m=>[m.id,{cage_id:m.cage_id??null,updated_at:m.updated_at||''}]))
  busy.value=true
  try{
    await qiwulabApi.requestStrainTransfer({...form,expected_sources})
    opened.value=false
    await load()
    ElMessage.success('已提交，等待来源品系负责人确认')
  }catch(e){fail(e)}finally{busy.value=false}
}
async function decide(row,action){try{await ElMessageBox.confirm(action==='approve'?`确认将 ${row.snapshot.map(m=>m.mouse_code).join('、')} 移交至 ${row.target_strain} 的接收笼位？确认后由接收品系负责人管理。`:`确认${action==='reject'?'拒绝':'撤回'}这份申请？`,'处理品系移交',{confirmButtonText:'确认',cancelButtonText:'取消',type:'warning'});await qiwulabApi.decideStrainTransfer(row.id,{action});await load();ElMessage.success('申请已处理')}catch(e){if(e!=='cancel'&&e!=='close')fail(e)}}
onMounted(load)
</script>
