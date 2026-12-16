<template>
  <section class="breeding-card" v-loading="busy">
    <header><h3>交配与 Litter 窝次记录</h3><el-button v-if="canEdit" size="small" @click="editCycle()">新增繁殖周期</el-button></header>
    <el-empty v-if="!cycles.length" description="暂无繁殖周期" :image-size="36" />
    <article v-for="cycle in cycles" :key="cycle.id">
      <header><strong>配对 #{{ cycle.id }} · {{ cycle.mating_date || '日期未记录' }}</strong><span v-if="cycle.strain!==strain" class="muted">原品系 {{ cycle.strain }} · 历史只读</span><span v-else-if="canEdit"><el-button link type="primary" @click="editCycle(cycle,true)">更换亲本／新建阶段</el-button><el-button link type="primary" @click="editCycle(cycle)">编辑记录</el-button></span></header>
      <p class="muted">{{ cycle.parents.map(p=>`${{father:'父本',mother:'母本',unknown:'亲本'}[p.role]} ${tagAtRecord(p.mouse_code, p.current_mouse_code)}`).join('；') }}</p>
      <p v-for="p in cycle.parents.filter(p=>p.removed_on)" :key="p.mouse_id||p.mouse_code" class="departure-note">{{ tagAtRecord(p.mouse_code, p.current_mouse_code) }} 已移出：{{ p.removed_on }} · {{ p.removal_note }}</p>
      <p v-if="cycle.notes" class="notes">{{ cycle.notes }}</p>
      <el-table :data="cycle.litters" size="small" border>
        <el-table-column prop="label" label="窝次" width="60" /><el-table-column prop="birth_date" label="出生日期" min-width="105" />
        <el-table-column label="数量 / 性别" min-width="120"><template #default="{row}"><b>{{ row.total_count ?? '若干' }}只</b><span v-if="row.male_count!=null||row.female_count!=null">（{{ row.male_count??'?' }}M {{ row.female_count??'?' }}F）</span></template></el-table-column>
        <el-table-column label="记录" min-width="130"><template #default="{row}">{{ row.notes || row.raw_text || '—' }}</template></el-table-column>
        <el-table-column v-if="canEdit&&cycle.strain===strain" width="65"><template #default="{row}"><el-button link type="primary" @click="editLitter(cycle,row)">编辑</el-button></template></el-table-column>
      </el-table>
      <el-button v-if="canEdit&&cycle.strain===strain" size="small" class="add-litter" @click="editLitter(cycle)">添加 Litter</el-button>
    </article>
    <el-dialog v-model="cycleOpen" :title="cycleForm.previous_cycle_id?'更换亲本／新建配对阶段':'繁殖周期'" width="min(520px,95vw)" append-to-body>
      <p v-if="cycleForm.previous_cycle_id" class="muted">旧配对及原有窝次完整保留。请更换亲本鼠号并填写更换日期；归属不明确的窝次先记为亲本待确认，不自动划入新阶段。</p>
      <el-form label-position="top"><el-form-item :label="cycleForm.previous_cycle_id?'更换日期':'交配日期'"><el-date-picker v-model="cycleForm.mating_date" type="date" value-format="YYYY-MM-DD" clearable /></el-form-item>
        <el-form-item label="登记时笼位（仅用于定位）"><el-select v-model="cycleForm.cage_id" clearable><el-option v-for="c in cages.filter(c=>c.strain===strain)" :key="c.id" :value="c.id" :label="c.cage_code" /></el-select></el-form-item>
        <p class="muted">添加亲本时按鼠号选择；未建档的亲本可输入原鼠号。</p>
        <div v-for="(p,i) in cycleForm.parents" :key="i" class="parent-row"><el-select v-model="p.role"><el-option label="父本" value="father" /><el-option label="母本" value="mother" /><el-option label="亲本" value="unknown" /></el-select><el-autocomplete v-model="p.mouse_code" :fetch-suggestions="parentSuggestions" :highlight-first-item="false" :select-when-unmatched="true" aria-label="亲本鼠号（区分大小写）" placeholder="输入原鼠号，区分 F / f" @update:model-value="p.mouse_id=null" @select="item=>p.mouse_id=item.id||null" @change="value=>p.mouse_id=mice.find(m=>m.mouse_code===value)?.id||null" /><el-button link type="danger" @click="cycleForm.parents.splice(i,1)">移除</el-button></div>
        <el-button size="small" @click="cycleForm.parents.push({mouse_id:null,mouse_code:'',role:'unknown'})">添加亲本</el-button>
        <div v-if="cycleId" class="departures-box"><b>补记原亲本移出信息</b><p class="muted">仍在配对中的亲本留空。填写后会显示“已移出”，原窝次归属保持不变。</p><div v-for="(p,i) in cycleForm.parents" :key="i" class="departure-row"><strong>{{ p.mouse_code||'未填写鼠号' }}</strong><el-date-picker v-model="p.removed_on" type="date" value-format="YYYY-MM-DD" clearable placeholder="实际移出日期（仍在笼则留空）" /><el-input v-model="p.removal_note" placeholder="移至哪个笼／带出用途／其他原因" /></div></div>
        <div v-if="cycleForm.previous_cycle_id" class="departures-box">
          <b>原亲本移出记录（逐只填写）</b><p v-if="!departures.length" class="muted">从上方移除旧亲本并添加新亲本后，在这里登记实际移出日期和去向。</p>
          <div v-for="d in departures" :key="d.mouse_id||d.mouse_code" class="departure-row"><strong>{{ d.mouse_code }}</strong><el-date-picker v-model="d.removed_on" type="date" value-format="YYYY-MM-DD" :aria-label="`${d.mouse_code}移出日期`" placeholder="实际移出日期" /><el-input v-model="d.removal_note" :aria-label="`${d.mouse_code}移出去向或原因`" placeholder="移至哪个笼／带出用途／其他原因" /></div>
          <el-checkbox v-model="cycleForm.hide_previous">保存后隐藏旧配对（仍可展开查看）</el-checkbox>
        </div>
        <el-form-item label="周期备注"><el-input v-model="cycleForm.notes" type="textarea" /></el-form-item>
      </el-form><template #footer><el-button type="primary" :loading="busy" @click="saveCycle">保存周期</el-button></template>
    </el-dialog>
    <el-dialog v-model="litterOpen" title="Litter 窝次" width="min(510px,95vw)" append-to-body>
      <el-form label-position="top"><el-form-item label="窝次编号"><el-input v-model="litterForm.label" placeholder="L1" /></el-form-item><el-form-item label="出生日期"><el-date-picker v-model="litterForm.birth_date" type="date" value-format="YYYY-MM-DD" clearable /></el-form-item>
        <el-form-item label="总数（留空表示若干）"><el-input-number v-model="litterForm.total_count" :min="0" :max="200" :value-on-clear="null" /></el-form-item>
        <div class="parent-row"><el-form-item label="雄鼠数 M"><el-input-number v-model="litterForm.male_count" :min="0" :max="200" :value-on-clear="null" /></el-form-item><el-form-item label="雌鼠数 F"><el-input-number v-model="litterForm.female_count" :min="0" :max="200" :value-on-clear="null" /></el-form-item></div>
        <el-form-item label="记录状态"><el-select v-model="litterForm.state"><el-option label="历史记录" value="historical" /><el-option label="当前未编号整窝" value="current" /><el-option label="已完成编号 / 处理" value="resolved" /><el-option label="整窝丢失 / 死亡" value="lost" /></el-select></el-form-item>
        <p class="muted">本页新增窝次用于繁殖历史；需要剪尾提醒时，请在笼位详情登记未编号幼鼠。已关联整窝的修改会同步数量和状态。</p>
        <el-form-item label="备注"><el-input v-model="litterForm.notes" type="textarea" /></el-form-item>
      </el-form><template #footer><el-button type="primary" :loading="busy" @click="saveLitter">保存窝次</el-button></template>
    </el-dialog>
  </section>
</template>
<script setup>
import { tagAtRecord } from '@/utils/earChange'
import {ref,reactive,watch,computed} from 'vue'
import {ElMessage,ElMessageBox} from 'element-plus'
import api,{qiwulabApi} from '@/api'
const props=defineProps({mouseId:Number,cageId:Number,strain:String,mouseCode:String,gender:String,canEdit:Boolean,currentParents:Boolean,seedParents:{type:Array,default:()=>[]}})
const emit=defineEmits(['saved'])
const cycles=ref([]),cages=ref([]),mice=ref([]),busy=ref(false),cycleOpen=ref(false),litterOpen=ref(false),cycleId=ref(null),litterId=ref(null),litterCycle=ref(null)
const cycleForm=reactive({strain:'',cage_id:null,mating_date:null,parents:[],notes:'',version:null,previous_cycle_id:null,previous_cycle_version:null,confirm_parent_correction:false,hide_previous:true}),originalParents=ref(''),previousParents=ref([]),departureValues=reactive({})
const identity=p=>p.mouse_id!=null?'id:'+p.mouse_id:'code:'+p.mouse_code
const departures=computed(()=>previousParents.value.filter(p=>!cycleForm.parents.some(q=>identity(q)===identity(p))).map(p=>departureValues[identity(p)]))
const editableParents=ps=>ps.map(p=>({mouse_id:p.mouse_id??null,mouse_code:p.mouse_code,role:p.role||'unknown',removed_on:p.removed_on||null,removal_note:p.removal_note||''}))
const litterForm=reactive({label:'',birth_date:null,total_count:null,male_count:null,female_count:null,state:'historical',notes:'',raw_text:'',version:null})
async function parentSuggestions(query,callback){
  try{if(query){const result=await qiwulabApi.mice({strain:props.strain,lifecycle:'all',keyword:query,page_size:500});const merged=new Map(mice.value.map(m=>[m.id,m]));for(const m of result.items)merged.set(m.id,m);mice.value=[...merged.values()]}}
  catch{ /* Keep typed text and available local candidates if lookup is unavailable. */ }
  callback(mice.value.filter(m=>m.mouse_code.includes(query)).slice(0,50).map(m=>({value:m.mouse_code,id:m.id})))
}
let loadSequence=0
async function load(){const seq=++loadSequence;try{const data=(await api.get('/qiwulab/breeding/cycles',{params:{mouse_id:props.mouseId,cage_id:props.cageId,current_parents:props.currentParents||undefined}})).items;if(seq===loadSequence)cycles.value=data}catch(e){if(seq===loadSequence)ElMessage.error(e.response?.data?.detail||'窝次加载失败')}}
const parentSignature=ps=>JSON.stringify(ps.map(p=>[p.mouse_id??p.mouse_code,p.role]).sort((a,b)=>JSON.stringify(a).localeCompare(JSON.stringify(b))))
async function editCycle(c,asNew=false){
  cycleId.value=asNew?null:c?.id||null
  const parents=editableParents(c?.parents||(props.mouseId?[{mouse_id:props.mouseId,mouse_code:props.mouseCode,role:props.gender==='M'?'father':props.gender==='F'?'mother':'unknown'}]:props.seedParents)).filter(p=>!asNew||!p.removed_on)
  previousParents.value=asNew?editableParents(c.parents):[]
  for(const k of Object.keys(departureValues))delete departureValues[k]
  for(const p of previousParents.value)departureValues[identity(p)]={mouse_id:p.mouse_id,mouse_code:p.mouse_code,removed_on:p.removed_on,removal_note:p.removal_note}
  Object.assign(cycleForm,{strain:props.strain,cage_id:asNew?(props.cageId??c?.cage_id??null):c?.cage_id??props.cageId??null,mating_date:asNew?null:c?.mating_date||null,parents,notes:asNew?`接续配对 #${c.id}；原有窝次保留原亲本。`:c?.notes||'',version:asNew?null:c?.version??null,previous_cycle_id:asNew?c.id:null,previous_cycle_version:asNew?c.version:null,confirm_parent_correction:false,hide_previous:true})
  originalParents.value=parentSignature(cycleForm.parents);cycleOpen.value=true
  try{cages.value=(await qiwulabApi.housing()).cages;mice.value=(await qiwulabApi.mice({strain:props.strain,lifecycle:'all',page_size:500})).items}catch{ElMessage.error('亲本选项加载失败')}
}
async function saveCycle(){busy.value=true;try{
  if(cycleForm.previous_cycle_id&&(!cycleForm.mating_date||departures.value.some(d=>!d.removed_on||!d.removal_note.trim()))){ElMessage.warning('请填写更换日期及每只旧亲本的实际移出日期、去向或原因');return}
  if(cycleId.value&&parentSignature(cycleForm.parents)!==originalParents.value){await ElMessageBox.confirm('这会修改该配对及已有窝次的亲本归属。如果实际更换了亲本，请取消并使用“更换亲本／新建阶段”。仅在修正录入错误时继续。','确认更正历史亲本',{type:'warning',confirmButtonText:'仅修正录入错误',cancelButtonText:'取消'});cycleForm.confirm_parent_correction=true}
  await api[cycleId.value?'put':'post'](`/qiwulab/breeding/cycles${cycleId.value?'/'+cycleId.value:''}`,{...cycleForm,departures:cycleForm.previous_cycle_id?departures.value:[]})
  cycleOpen.value=false;await load();emit('saved')
}catch(e){if(!['cancel','close'].includes(e))ElMessage.error(e.response?.data?.detail||'保存失败')}finally{busy.value=false}}
let linkedLitter=false
function editLitter(c,l){linkedLitter=!!l?.operational_litter_id&&l.state!=='lost';litterCycle.value=c.id;litterId.value=l?.id||null;Object.assign(litterForm,{label:l?.label||c.next_litter_label||`L${c.litters.length+1}`,birth_date:l?.birth_date||null,total_count:l?.total_count??null,male_count:l?.male_count??null,female_count:l?.female_count??null,state:l?.state||'historical',notes:l?.notes||'',raw_text:l?.raw_text||'',version:l?.version??null});litterOpen.value=true}
async function saveLitter(){
  if(busy.value)return
  busy.value=true
  try{
    const confirm_loss=linkedLitter&&litterForm.state==='lost'
    if(confirm_loss)await ElMessageBox.confirm('将清零此窝剩余未编号幼鼠并同步待处理项目。已编号小鼠去留需要单独登记。','确认整窝丢失或死亡',{type:'warning'})
    await api[litterId.value?'put':'post'](litterId.value?`/qiwulab/breeding/litters/${litterId.value}`:`/qiwulab/breeding/cycles/${litterCycle.value}/litters`,
      {...litterForm,confirm_loss})
    litterOpen.value=false;await load();emit('saved')
  }catch(e){if(!['cancel','close'].includes(e))ElMessage.error(e.response?.data?.detail||'保存失败')}
  finally{busy.value=false}}
watch(()=>[props.mouseId,props.cageId],load,{immediate:true})
</script>
<style scoped>
.breeding-card{border:1px solid #f5c4dd;background:#fff7fb;border-radius:10px;padding:14px;margin:16px 0}.breeding-card header{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap}.breeding-card h3{margin:0;font-size:16px}.breeding-card article{margin-top:14px}.muted{font-size:12px;color:#64748b}.notes{white-space:pre-wrap}.parent-row{display:flex;gap:8px;margin:8px 0}.parent-row>*{min-width:0}.add-litter{margin-top:8px}.departures-box{border:1px solid #fed7aa;background:#fff7ed;border-radius:8px;padding:10px;margin:12px 0}.departure-row{display:grid;gap:8px;margin:10px 0}.departure-note{color:#9f1239;font-size:12px}
</style>
