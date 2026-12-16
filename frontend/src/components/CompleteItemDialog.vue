<template>
  <el-dialog :model-value="modelValue" :title="title" width="min(720px, 96vw)" :top="tailLitter ? '5vh' : '15vh'"
    :close-on-click-modal="!tailLitter" @update:model-value="$emit('update:modelValue',$event)">
    <div v-if="item" class="complete-body" :class="{ 'tail-registration': tailLitter }" v-loading="loading">
      <div class="item-recap"><span class="kind-tag" :class="workSection(item)">{{ workSectionLabel(item) }}</span><b>{{ item.location }}</b><p>{{ item.action }}</p></div>
      <el-alert v-if="item.execution_blocked" type="warning" show-icon :closable="false"
        title="清单对象已变化，请重新核对。当前只能登记未完成。" />
      <el-radio-group v-if="initialState!=='not_done'" v-model="state" class="state-switch">
        <el-radio-button value="done">✓ 已完成</el-radio-button>
        <el-radio-button value="not_done">未完成</el-radio-button>
      </el-radio-group>
      <el-form label-position="top" :disabled="busy">
        <el-form-item :label="state==='done'?'实际处理日期':'登记日期'"><el-date-picker v-model="onDate" type="date" value-format="YYYY-MM-DD" :clearable="false" :disabled-date="d=>d>new Date()" /></el-form-item>

        <template v-if="state==='done'">
          <el-alert v-if="item.kind==='custom'" type="info" :closable="false" show-icon title="自定义任务只记录清单执行结果。如需修改小鼠状态、笼位或其他档案内容，请在小鼠列表中手动登记。" />
          <!-- numbered mice: which ones were actually handled -->
          <el-form-item v-if="hasMice && !['split','feedback'].includes(item.kind)" :label="item.kind==='cull'?`实际${item.cull_mode||'淘汰'}的小鼠`:item.kind==='custom'?'实际处理的小鼠':'实际剪尾的小鼠'">
            <el-checkbox-group v-model="mouseIds"><el-checkbox v-for="(id,i) in item.mouse_ids" :key="id" :value="id">{{ item.mouse_codes[i] }}</el-checkbox></el-checkbox-group>
            <p v-if="item.kind!=='custom'" class="hint">{{ item.kind==='cull' ? `完成后这些小鼠在小鼠列表中自动改为${item.cull_mode==='带出'?'出笼':'死亡'}，并记录日期` : '完成后自动记录剪尾日期' }}</p>
          </el-form-item>

          <!-- tail clipping of an unnumbered litter: counts and ear tags per sex -->
          <template v-if="item.kind==='tail' && isLitter">
            <p class="hint">输入实际耳标后自动计数。也可先填只数，再按建议起始号填充。</p>
            <div v-for="(part,index) in tailParts" :key="part.gender" class="tag-row">
              <span class="sex" :class="part.gender">{{ part.gender==='M'?'♂ 雄性':'♀ 雌性' }}</span>
              <el-input-number v-model="part.count" :min="0" :precision="0" size="small" :disabled="!!part.text.trim()"
                :aria-label="(part.gender==='M'?'雄性':'雌性')+'只数'" />
              <span>只，耳标</span>
              <el-input v-model="part.text" @input="typedTags(part,$event)" size="small"
                :aria-label="(part.gender==='M'?'雄性':'雌性')+'耳标'" placeholder="如 K28-K37，K40" />
              <div class="tag-preview" :class="{bad:!!tagIssue}">
                <template v-if="part.text.trim()">{{ actualParts[index].codes.join('、') }}（{{ part.count }} 只）</template>
                <template v-else>{{part.count?'待填写耳标':'未填写'}}</template>
              </div>
            </div>
            <p v-if="tagIssue" role="alert" class="tag-error">{{ tagIssue }}</p>
            <el-button v-if="tagSuggestion" size="small" @click="autoTags">{{ tagSuggestion.split?'按两段建议号填充':'按建议起始号填充' }}</el-button>
            <span v-if="tagSuggestion" class="hint">{{ tagSuggestion.hint }}。保留手动填写的耳标，请按现场情况核对。</span>
            <span v-else class="hint">请直接填写已实际使用的耳标。</span>
          </template>

          <!-- cull of an unnumbered litter -->
          <template v-if="item.kind==='cull' && isLitter">
            <div class="tag-row">
              <span>实际{{ item.cull_mode||'淘汰' }}：</span>
              <span class="sex M">♂</span><el-input-number v-model="cullCount.M" :disabled="sexRestricted && item.gender!=='M'" :min="0" :max="100" size="small" />
              <span class="sex F">♀</span><el-input-number v-model="cullCount.F" :disabled="sexRestricted && item.gender!=='F'" :min="0" :max="100" size="small" />
              <span>未分性别</span><el-input-number v-model="cullCount['未知']" :disabled="sexRestricted" :min="0" :max="100" size="small" />
            </div>
          </template>

          <!-- split -->
          <template v-if="item.kind==='split'">
            <template v-if="isLitter">
              <p class="hint">可分入一个或多个笼位，每行一笼；没有合适的笼可先“新建空笼”。</p>
              <div v-for="(row,i) in splitParts" :key="i" class="tag-row">
                <el-select v-model="row.target_cage_id" filterable size="small" placeholder="目标笼位" class="cage-select"><el-option v-for="c in strainCages" :key="c.id" :value="c.id" :label="cageLabel(c)" /></el-select>
                <el-select v-model="row.gender" :disabled="sexRestricted" size="small" style="width:96px"><el-option value="F" label="雌性" /><el-option value="M" label="雄性" /><el-option value="未知" label="未分性别" /></el-select>
                <el-input-number v-model="row.count" :min="0" :max="100" size="small" /><span>只</span>
                <el-button text type="danger" size="small" @click="splitParts.splice(i,1)">删除</el-button>
              </div>
              <el-button size="small" @click="splitParts.push({target_cage_id:item.target_cage_id,gender:item.gender,count:0})">＋ 再分一笼</el-button>
            </template>
            <template v-else>
              <div v-for="(row,i) in moves" :key="row.mouse_id" class="tag-row">
                <span class="code">{{ item.mouse_codes[i] }}</span><span>→</span>
                <el-select v-model="row.target_cage_id" filterable size="small" class="cage-select"><el-option v-for="c in strainCages" :key="c.id" :value="c.id" :label="cageLabel(c)" /></el-select>
              </div>
            </template>
            <el-button size="small" text type="primary" @click="newCage">＋ 新建空笼</el-button>
          </template>

          <TailRemainder v-if="isLitter && item.kind==='tail'" v-model="remaining" :actual="handled"
            :previous="litterCount" :tagged="currentLitter?.tagged_count" />
          <el-form-item v-if="isLitter && ['split','cull'].includes(item.kind)" label="处理后来源笼剩余未编号幼鼠（只）">
            <p v-if="sexRestricted" class="hint">仅限{{ item.gender==='M'?'雄':'雌' }}性，请按现场实际只数填写。</p>
            <el-input-number v-model="remaining" :min="0" :max="100" :value-on-clear="null" placeholder="请核对" />
            <span class="hint">记录数 {{ litterCount ?? '若干' }} 只；有食仔或死亡时按实际填写。</span>
          </el-form-item>

          <!-- feedback: structured changes -->
          <template v-if="item.kind==='feedback'">
            <section class="fb">
              <header><b>发现新生</b><el-button size="small" text type="primary" @click="addBirth">＋ 添加</el-button></header>
              <div v-for="(birth,i) in births" :key="birth.key" class="feedback-birth">
                <LitterBirthFields :draft="birth" :cages="planCages" :max-count="30" />
                <el-button text type="danger" size="small" @click="births.splice(i,1)">移除本窝</el-button>
              </div>
            </section>
            <section class="fb">
              <header><b>意外死亡</b><el-button size="small" text type="primary" @click="deaths.push({mouse_id:null,on_date:onDate,reason:''})">＋ 添加</el-button></header>
              <div v-for="(d,i) in deaths" :key="i" class="tag-row">
                <el-select-v2 v-model="d.mouse_id" :options="planMice" filterable size="small" class="cage-select" placeholder="选择小鼠" />
                <el-date-picker v-model="d.on_date" type="date" value-format="YYYY-MM-DD" size="small" style="width:140px" :disabled-date="x=>x>new Date()" />
                <el-input v-model="d.reason" size="small" placeholder="死亡情况（必填）" style="width:200px" />
                <el-button text type="danger" size="small" @click="deaths.splice(i,1)">删除</el-button>
              </div>
            </section>
            <section class="fb">
              <header><b>未编号幼鼠数量核对</b><span class="hint">食仔、死亡后按实际剩余填写</span><el-button size="small" text type="primary" @click="counts.push({litter_id:null,remaining:null})">＋ 添加</el-button></header>
              <div v-for="(c,i) in counts" :key="i" class="tag-row">
                <el-select v-model="c.litter_id" filterable size="small" @change="c.remaining=null" class="cage-select" placeholder="选择整窝"><el-option v-for="l in planLitters" :key="l.id" :value="l.id" :label="`${l.cage_code} · ${l.dob} 出生 · 记录 ${l.count??'若干'} 只`" /></el-select>
                <span>实际剩余</span><el-input-number v-model="c.remaining" :value-on-clear="null" :min="0" :max="100" size="small" /><span>只</span>
                <el-button text type="danger" size="small" @click="counts.splice(i,1)">删除</el-button>
              </div>
            </section>
            <section class="fb">
              <header><b>临时分笼</b><el-button size="small" text type="primary" @click="moves.push({mouse_id:null,target_cage_id:null})">＋ 添加</el-button><el-button size="small" text type="primary" @click="newCage">＋ 新建空笼</el-button></header>
              <div v-for="(m,i) in moves" :key="i" class="tag-row">
                <el-select-v2 v-model="m.mouse_id" :options="planMice" filterable size="small" class="cage-select" placeholder="选择小鼠" @change="m.target_cage_id=null" /><span>→</span>
                <el-select v-model="m.target_cage_id" filterable size="small" class="cage-select" placeholder="目标笼位"><el-option v-for="c in cagesFor(m.mouse_id)" :key="c.id" :value="c.id" :label="cageLabel(c)" /></el-select>
                <el-button text type="danger" size="small" @click="moves.splice(i,1)">删除</el-button>
              </div>
            </section>
            <p class="hint">笼位实际放置请在“笼位管理 → 编辑笼位及位置”中输入坐标。</p>
          </template>
        </template>

        <el-form-item :label="state==='not_done'?'未完成原因（选填）':item?.kind==='feedback'?'反馈说明':'备注（选填）'">
          <el-input v-model="note" type="textarea" :rows="2" maxlength="2000" :aria-label="state==='not_done'?'未完成原因（选填）':item?.kind==='feedback'?'反馈说明':'备注（选填）'" />
          <p v-if="state==='not_done'" class="hint">确认后计入本清单已登记进度。填写的原因仅保存在本次清单。</p>
        </el-form-item>
      </el-form>
    </div>
    <template #footer>
      <p v-if="stale" class="hint">清单已更新，请关闭后重新核对。</p>
      <el-button :disabled="busy" @click="$emit('update:modelValue',false)">取消</el-button>
      <el-button type="primary" :loading="busy" :disabled="stale || (state==='done'&&((tailLitter && !!tagIssue)||item?.execution_blocked||loading||contextError||births.some(b=>b.loading)))" @click="submit">{{ state==='not_done'?'确认未完成':item?.kind==='custom'?'确认完成':'确认完成并更新档案' }}</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import {ref,reactive,computed,watch} from 'vue'
import {ElMessage,ElMessageBox} from 'element-plus'
import {qiwulabApi} from '@/api'
import {expandEarTags,earTagProblem} from '@/utils/earTags'
import TailRemainder from './TailRemainder.vue'
import {litterBirthDraft,litterBirthPayload} from '@/utils/litterBirth'
import {withBreedingReview} from '@/utils/breedingReview'
import LitterBirthFields from '@/components/LitterBirthFields.vue'
import {workSection,workSectionLabel} from '@/utils/workSections'
const props=defineProps({modelValue:Boolean,plan:Object,item:Object,initialState:{type:String,default:'done'}})
const emit=defineEmits(['update:modelValue','saved'])
const today=()=>new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Shanghai'}).format(new Date())
const state=ref('done'),onDate=ref(today()),note=ref(''),busy=ref(false),loading=ref(false)
const mouseIds=ref([]),remaining=ref(0),tailParts=reactive([]),cullCount=reactive({M:0,F:0,'未知':0}),splitParts=reactive([])
const moves=reactive([]),births=reactive([]),deaths=reactive([]),counts=reactive([])
let birthKey=0
function addBirth(){births.push({...litterBirthDraft(props.item.cage_id,onDate.value),key:++birthKey})}
const cages=ref([]),racks=ref([]),availableCages=ref([]),planMice=ref([]),planLitters=ref([])
const openedVersion=ref(null),openedPlan=ref(null),contextError=ref(false)
const stale=computed(()=>props.plan?.id!==openedPlan.value||props.plan?.version!==openedVersion.value)
const sexRestricted=computed(()=>['split','cull'].includes(props.item?.kind)&&['M','F'].includes(props.item?.gender))
const isLitter=computed(()=>!!props.item?.litter_id),hasMice=computed(()=>!!props.item?.mouse_ids?.length)
const tailLitter=computed(()=>isLitter.value&&props.item?.kind==='tail')
const title=computed(()=>props.item?`${props.initialState==='not_done'?'登记未完成':'登记处理结果'} · ${workSectionLabel(props.item)}`:'登记处理结果')
const sourceStrain=computed(()=>cages.value.find(c=>c.id===props.item?.cage_id)?.strain)
const strainCages=computed(()=>cages.value.filter(c=>c.strain===sourceStrain.value&&c.id!==props.item?.cage_id))
const planCages=computed(()=>cages.value.filter(c=>props.plan?.strains.includes(c.strain)))
const currentLitter=computed(()=>planLitters.value.find(l=>l.id===props.item?.litter_id))
const litterCount=computed(()=>currentLitter.value?.count)

function cagesFor(mouseId){const m=planMice.value.find(x=>x.id===mouseId);return cages.value.filter(c=>m&&c.strain===m.strain&&c.id!==m.cage_id)}
function cageLabel(c){const r=racks.value.find(r=>r.id===c.rack_id);const location=r&&c.position!==null?`${r.name} ${r.rows-Math.floor(c.position/r.columns)}${String.fromCharCode(65+c.position%r.columns)} · ${c.cage_code}`:`${c.room} 待分配 · ${c.cage_code}`;return `${location} · ${c.kind||'笼位'}${c.kind==='同性笼'?' · '+({M:'雄',F:'雌'}[c.gender]||'性别未知'):''}`}

// "I102-I105, I107" → I102 I103 I104 I105 I107 (keeps zero padding)
const expand=expandEarTags
const actualParts=computed(()=>tailParts.map(({gender,text})=>{
  const codes=expand(text)
  return {gender,count:codes.length,codes}
}))
const tagIssue=computed(()=>earTagProblem(actualParts.value.flatMap(p=>p.codes)))
function typedTags(part,text){
  part.manual=true
  part.text=text
  part.count=actualParts.value.find(p=>p.gender===part.gender).count
}
const tagSuggestion=computed(()=>{
  const item=props.item
  if(item?.ear_review_required)return null
  const legacy=item?.action?.match(/从 ([A-Za-z]+)(\d+) 开始/)
  const prefix=item?.prefix||legacy?.[1]
  if(!prefix)return null
  const width=item.ear_width||(legacy?.[2].startsWith('0')?legacy[2].length:1)
  const label=n=>prefix+String(n).padStart(width,'0')
  const segments=item.ear_segments?.length?item.ear_segments:legacy?[{first:Number(legacy[2])}]:[]
  const numbers=[],ranges=[]
  for(const {first,last} of segments){
    if(!Number.isSafeInteger(first)||first<1)return null
    // Only an explicit next segment can cross the end of a physical box.
    const boxEnd=Math.ceil(first/100)*100
    const end=last??boxEnd
    if(!Number.isSafeInteger(end)||end<first||end>boxEnd)return null
    ranges.push(last==null||first===end?label(first):label(first)+'–'+label(end))
    for(let n=first;n<=end;n++)numbers.push(n)
  }
  if(!numbers.length)return null
  const split=ranges.length>1
  const hint=split?'建议号段 '+ranges.join('、'):'建议起始号 '+label(numbers[0])
  return {prefix,label,numbers,split,hint}
})
function autoTags(){
  const suggestion=tagSuggestion.value
  if(!suggestion)return
  const {prefix,label,numbers}=suggestion
  const used=new Set(),pending=[]
  for(const part of tailParts){
    if(!part.manual||!part.text.trim()){pending.push(part);continue}
    for(const code of expand(part.text)){
      const match=code.match(/^([A-Za-z]+)(\d+)$/)
      if(match?.[1]===prefix)used.add(Number(match[2]))
    }
  }
  const available=numbers.filter(n=>!used.has(n))
  if(pending.reduce((n,part)=>n+(part.count||0),0)>available.length){
    ElMessage.warning('已超过建议号段或本盒余量，请核对实际耳标并手动填写。')
    return
  }
  for(const part of pending){
    const tags=available.splice(0,part.count||0),ranges=[]
    for(let i=0;i<tags.length;i++){
      const first=tags[i]
      while(tags[i+1]===tags[i]+1&&tags[i]%100!==0)i++
      ranges.push(first===tags[i]?label(first):label(first)+'-'+label(tags[i]))
    }
    part.text=ranges.join(', ')
    part.manual=false
  }
}

let contextRequest=0
async function loadContext(){
  const request=++contextRequest, feedback=props.item.kind==='feedback'
  loading.value=true
  try{
    if(!feedback&&!isLitter.value&&props.item.kind!=='split')return
    const [h,cand]=await Promise.all([
      feedback||props.item.kind==='split'?qiwulabApi.housing():{cages:[],racks:[]},
      feedback||isLitter.value?qiwulabApi.workCandidates({include_excluded:true,include_mice:feedback}):{litters:[]}
    ])
    if(request!==contextRequest)return
    cages.value=h.cages;racks.value=h.racks;availableCages.value=h.available_cages||[]
    planLitters.value=cand.litters.filter(l=>props.plan.strains.includes(l.strain))
    if(feedback)planMice.value=cand.mice.filter(m=>props.plan.strains.includes(m.strain))
      .map(m=>({...m,label:m.mouse_code+' · '+m.cage_code+' · '+m.strain,value:m.id}))
    if(isLitter.value&&!feedback&&!planLitters.value.some(l=>l.id===props.item.litter_id))
      throw Error('整窝已处理或已变更，请重新核对。')
    const n=litterCount.value
    if(isLitter.value&&n!=null){
      // Defaults come from when the item was planned; the litter may have changed since.
      if(props.item.kind==='split'&&!sexRestricted.value&&splitParts[0])splitParts[0].count=Math.min(splitParts[0].count,n)
      if(props.item.kind==='cull')for(const k of Object.keys(cullCount))cullCount[k]=Math.min(cullCount[k],n)
      syncRemaining()
    }
  }catch(e){if(request===contextRequest){contextError.value=true;ElMessage.error(e.response?.data?.detail||e.message||'加载失败')}}
  finally{if(request===contextRequest)loading.value=false}
}
function reset(){
  openedVersion.value=props.plan.version;openedPlan.value=props.plan.id;contextError.value=false
  planMice.value=[];planLitters.value=[];cages.value=[];racks.value=[]
  const it=props.item;state.value=props.initialState;onDate.value=today();note.value=props.initialState==='not_done'?(it.result?.note||''):'';mouseIds.value=[...(it.mouse_ids||[])];remaining.value=it.kind==='tail'?0:null
  tailParts.splice(0,tailParts.length,{gender:'M',count:0,text:''},{gender:'F',count:0,text:''})
  Object.assign(cullCount,{M:0,F:0,'未知':0});if(isLitter.value&&it.kind==='cull'&&!sexRestricted.value)cullCount['未知']=it.count||0
  splitParts.splice(0,splitParts.length,...(it.kind==='split'&&isLitter.value?[{target_cage_id:it.target_cage_id,gender:it.gender,count:sexRestricted.value?0:(it.count||0)}]:[]))
  moves.splice(0,moves.length,...(it.kind==='split'&&!isLitter.value?it.mouse_ids.map(id=>({mouse_id:id,target_cage_id:it.target_cage_id})):[]))
  births.splice(0);deaths.splice(0);counts.splice(0)
}
watch(()=>[props.modelValue,props.item?.key],([open])=>{
  contextRequest++;loading.value=false
  if(!open||!props.item)return
  reset()
  if(state.value==='done'&&!props.item.execution_blocked)loadContext()
},{immediate:true})
const handled=computed(()=>props.item?.kind==='split'?splitParts.reduce((a,p)=>a+(p.count||0),0):props.item?.kind==='cull'?Object.values(cullCount).reduce((a,n)=>a+(n||0),0):actualParts.value.reduce((a,p)=>a+p.count,0))
function syncRemaining(){const n=litterCount.value;if(props.item?.kind!=='tail'&&n!=null)remaining.value=Math.max(0,n-handled.value)}
watch(handled,syncRemaining)

async function newCage(){
  try{
    const source=cages.value.find(c=>c.id===props.item?.cage_id)
    const strain=sourceStrain.value||props.plan.strains[0],room=source?.work_building_id==='observation'?'观察区':source?.room||'饲养区'
    const reusable=availableCages.value.filter(c=>c.strain===strain&&c.room===room)
    const prompt=reusable.length?`${room} 可复用笼号：${reusable.map(c=>c.cage_code).join('、')}。请输入要使用的笼号。`:`请输入新笼号。新笼先放在 ${room} 的待分配位置。`
    const {value}=await ElMessageBox.prompt(prompt,'新建空笼',{inputPattern:/\S/,inputErrorMessage:'请填写笼号'})
    const code=value.trim(),old=reusable.find(c=>c.cage_code===code)
    await qiwulabApi.cage(0,{cage_code:code,room,strain,gender:'未知',kind:'同性笼',treatment:'',rack_id:null,position:null,reuse_cage_id:old?.id??null})
    const h=await qiwulabApi.housing();cages.value=h.cages;availableCages.value=h.available_cages||[];ElMessage.success('已新建空笼')
  }catch(e){if(!['cancel','close'].includes(e))ElMessage.error(e.response?.data?.detail||'新建失败')}
}

function payload(){
  if(stale.value)throw Error('清单已更新，请重新核对')
  const it=props.item,data={version:openedVersion.value,state:state.value,on_date:onDate.value,note:note.value}
  if(state.value!=='done')return data
  if(it.execution_blocked||contextError.value)throw Error('请刷新清单并重新核对')
  if(hasMice.value&&!['split','feedback'].includes(it.kind))data.mouse_ids=mouseIds.value
  if(it.kind==='tail'&&isLitter.value){
    if(tailParts.some(p=>p.count&&!p.text.trim()))throw Error('请填写实际耳标，未处理的性别请将只数设为 0')
    if(tagIssue.value)throw Error(tagIssue.value)
    data.parts=actualParts.value.filter(p=>p.count)
  }
  if(it.kind==='cull'&&isLitter.value)data.parts=Object.entries(cullCount).filter(([,n])=>n).map(([gender,count])=>({gender,count}))
  if(it.kind==='split'&&isLitter.value){if(splitParts.some(p=>!p.target_cage_id))throw Error('请为每行选择目标笼位');data.parts=splitParts.map(p=>({...p}))}
  if(isLitter.value&&['tail','split','cull'].includes(it.kind)){
    if(!handled.value||remaining.value==null)throw Error('请填写实际处理只数和剩余数量')
    if(it.kind!=='tail'&&litterCount.value!=null&&handled.value+remaining.value>litterCount.value)throw Error('处理与剩余数量超过未编号总数，请先核对')
    data.remaining_count=remaining.value
  }
  if(it.kind==='split'&&!isLitter.value)data.moves=moves.map(m=>({...m}))
  if(it.kind==='feedback'){
    if(deaths.some(d=>!d.mouse_id||!d.reason.trim()))throw Error('意外死亡需选择小鼠并填写情况')
    if(moves.some(m=>!m.mouse_id||!m.target_cage_id)||counts.some(c=>!c.litter_id||c.remaining==null))throw Error('请补全临时分笼或数量核对的选择')
    if(births.some(b=>!b.cage_id||!b.birth_date||b.loading))throw Error('请核对新生笼位和出生日期')
    const ids=[...moves,...deaths].map(m=>m.mouse_id)
    if(new Set(ids).size!==ids.length||new Set(counts.map(c=>c.litter_id)).size!==counts.length)throw Error('同一只小鼠或同一窝只能登记一次')
    const withMouse=row=>{
      const {id,mouse_code,strain,cage_id,gender,status}=planMice.value.find(m=>m.id===row.mouse_id)
      return {...row,expected:{id,mouse_code,strain,cage_id,gender,status}}
    }
    const withLitter=row=>{
      const {cage_id,strain,dob,total_count,tagged_count}=planLitters.value.find(l=>l.id===row.litter_id)
      return {...row,expected:{cage_id,strain,birth_date:dob,count:total_count,tagged_count}}
    }
    Object.assign(data,{births:births.map(litterBirthPayload),deaths:deaths.map(withMouse),litter_counts:counts.map(withLitter),moves:moves.map(withMouse)})
  }
  return data
}
async function submit(){
  if(busy.value||stale.value||loading.value)return
  busy.value=true
  try{
    const id=openedPlan.value, {key,kind}=props.item
    const data=payload()
    if(state.value==='done'&&props.item.kind==='cull'){
      const warning=isLitter.value
        ? '本次'+(props.item.cull_mode||'淘汰')+'未编号幼鼠 '+handled.value+' 只，来源笼剩余 '+remaining.value+' 只。'
        : '所选 '+mouseIds.value.length+' 只小鼠状态将改为'+(props.item.cull_mode==='带出'?'出笼':'死亡')+'并记录日期。'
      await ElMessageBox.confirm(warning+'此操作不能在这里撤回。','确认登记',{type:'warning'})
    }
    if(stale.value||id!==openedPlan.value||key!==props.item?.key||!props.modelValue)throw Error('清单已更新，请重新核对')
    const plan=await withBreedingReview(breeding_review=>qiwulabApi.completeWorkItem(id,key,{...data,breeding_review}))
    ElMessage.success(data.state==='not_done'?'该项目已登记为未完成':kind==='custom'?'已登记自定义任务结果':'处理结果已登记')
    const notice=plan.items.find(item=>item.key===key)?.result?.ear_tag_notice
    if(notice)ElMessage.warning({message:notice,duration:8500,showClose:true})
    if(id===props.plan?.id&&key===props.item?.key){
      if(plan.version>=props.plan.version)emit('saved',plan)
      emit('update:modelValue',false)
    }
    window.dispatchEvent(new Event('work-plan-updated'))
  }catch(e){if(!['cancel','close'].includes(e))ElMessage.error(e.response?.data?.detail||e.message||'保存失败')}
  finally{busy.value=false}
}
</script>

<style scoped>
.item-recap{background:#f8fafc;border:1px solid #e2e8f0;border-radius:8px;padding:8px 12px;margin-bottom:12px;font-size:13px}
.item-recap p{margin:4px 0 0;color:#334155}
.kind-tag{font-size:11px;padding:1px 6px;border-radius:4px;margin-right:6px;color:#fff;background:#64748b}
.kind-tag.cull{background:#dc2626}.kind-tag.tail{background:#2563eb}.kind-tag.split{background:#7c3aed}.kind-tag.feedback{background:#0d9488}
.kind-tag.takeout{background:#b45309}
.state-switch{margin-bottom:12px}
.feedback-birth{padding:8px 0;border-top:1px solid #e2e8f0}
.tag-row{display:flex;flex-wrap:wrap;align-items:center;gap:6px;margin:6px 0;font-size:13px}
.tag-row .el-input{flex:1;min-width:220px}
.tag-preview{width:100%;max-height:72px;overflow:auto;overflow-wrap:anywhere;font-size:12px;color:#166534;padding-left:4px}
.tag-preview.bad,.tag-error{color:#b91c1c}
.tag-error{font-size:13px;margin:4px 0 10px}
.tail-registration{max-height:calc(90vh - 112px);overflow:auto;padding:1px 5px;overscroll-behavior:contain}
.sex{font-weight:600}.sex.M{color:#2563eb}.sex.F{color:#db2777}
.cage-select{width:230px}
.code{font-weight:600;min-width:60px}
.hint{font-size:12px;color:#64748b;margin-left:6px}
.fb{border:1px solid #e2e8f0;border-radius:8px;padding:6px 10px;margin-bottom:8px}
.fb header{display:flex;align-items:center;gap:8px}
</style>
