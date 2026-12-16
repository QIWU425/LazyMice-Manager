<template>
  <div class="my-home" v-loading="loading">
    <header class="home-head">
      <div>
        <h2>{{ auth.user?.display_name || auth.user?.username }} 的首页</h2>
        <div class="strain-chips"><span v-for="s in data.strains" :key="s" class="chip">{{ s }}</span><span v-if="!data.strains.length" class="lab-muted">尚未分配负责品系</span></div>
      </div>
      <div class="head-actions">
        <el-radio-group v-if="auth.isAdmin" v-model="scope" size="small" @change="load"><el-radio-button value="mine">我的清单</el-radio-button><el-radio-button value="all">全部清单</el-radio-button></el-radio-group>
        <el-button size="small" @click="load">刷新</el-button>
      </div>
    </header>

    <section v-if="nextDuty" class="duty-banner">
      <span>🗓 我的下一次值班：<b>{{ nextDuty.on_date }}（{{ nextDuty.weekday }}）</b>，同班 {{ nextDuty.people.filter(p=>p.username!==auth.user?.username).map(p=>p.name).join('、')||'无' }}；当天可在“值班表”查看并复制全部负责人的汇总清单。</span>
      <el-button size="small" type="primary" @click="$router.push('/duty')">打开值班表</el-button>
    </section>
    <section class="tiles">
      <div class="tile blue"><span>在笼小鼠</span><b>{{ t.live }}</b><small>♂ {{ t.male }} · ♀ {{ t.female }}</small></div>
      <div class="tile pink"><span>繁育中</span><b>{{ t.breeding }}</b><small>繁育笼 {{ t.breeding_cages }} 个</small></div>
      <div class="tile slate"><span>在用笼位</span><b>{{ t.cages }}</b><small>未放置 {{ t.unplaced }} 个</small></div>
      <div class="tile cyan"><span>未编号幼鼠</span><b>{{ t.pups }}</b><small>数量待补 {{ t.unknown_litters }} 窝</small></div>
      <div class="tile amber"><span>待剪尾 / 鉴定</span><b>{{ t.tail_pending }}</b><small>已鉴定 {{ t.genotyped }} 只</small></div>
      <div class="tile red"><span>近 30 天死亡</span><b>{{ t.deaths_30d }}</b><small>累计死亡 {{ t.dead }} · 出笼 {{ t.out }}</small></div>
    </section>

    <section class="card">
      <h3>负责品系概况</h3>
      <el-table :data="data.rows" size="small" empty-text="暂无负责品系">
        <el-table-column prop="strain" label="品系" />
        <el-table-column label="在笼"><template #default="{row}"><b>{{ row.live }}</b> <span class="lab-muted">♂{{ row.male }} ♀{{ row.female }}</span></template></el-table-column>
        <el-table-column label="繁育中 / 窝次"><template #default="{row}"><el-button link type="primary" class="num-link" @click="showBreeding(row.strain)">{{ row.breeding }} · 查看窝次</el-button></template></el-table-column>
        <el-table-column label="鉴定进度"><template #default="{row}"><el-progress v-if="row.genes.length" :percentage="row.live?Math.round(row.genotyped/row.live*100):0" :stroke-width="8" style="width:120px" /><span v-else class="lab-muted">未配置基因</span></template></el-table-column>
        <el-table-column prop="tail_pending" label="待剪尾" />
        <el-table-column label="基因型分布（在笼）">
          <template #default="{row}">
            <div v-for="g in row.genes" :key="g" class="gene-line"><b>{{ g }}</b><button v-for="v in row.distribution[g]" :key="v.value" type="button" class="gene-chip" :class="{none:v.value==='未鉴定'}" :title="`查看 ${g} = ${v.value} 的小鼠`" @click="showGenotype(row.strain,g,v.value)">{{ v.value }} × {{ v.count }}</button></div>
          </template>
        </el-table-column>
        <el-table-column label="存活情况"><template #default="{row}"><span class="lab-muted">出笼 {{ row.out }} · 死亡 {{ row.dead }}<template v-if="row.missing"> · 下落不明 {{ row.missing }}</template></span></template></el-table-column>
      </el-table>
    </section>

    <section v-if="data.parent_retirements.length" class="card">
      <h3>笼位去雄与亲本去留</h3>
      <div v-for="event in data.parent_retirements" :key="event.id" class="parent-event">
        <router-link :to="{path:'/mice',query:{cage_id:event.cage_id}}">{{ event.cage_code }}</router-link>
        <span>{{ event.label }} · {{ event.date }} · {{ event.mouse_code }}</span>
      </div>
    </section>

    <section class="card execution-section">
      <header class="execution-header">
        <h3>处理清单执行</h3>
        <el-radio-group v-model="executionMode" size="small" aria-label="清单执行视图">
          <el-radio-button value="pending">待执行<span v-if="data.plans.length">（{{ data.plans.length }}）</span></el-radio-button>
          <el-radio-button value="history">已完成</el-radio-button>
        </el-radio-group>
      </header>
      <template v-if="executionMode==='pending'">
        <el-empty v-if="!data.plans.length" description="暂无待执行清单" :image-size="60" />
        <HomeWorkPlan v-for="plan in data.plans" :key="plan.id" :plan="plan" :can-record="auth.canManageLab" :show-owner="auth.isAdmin&&scope==='all'" @finish="reviewPlan" @record="open" />
      </template>
      <div v-else class="execution-history" v-loading="history.loading">
        <el-calendar v-model="historyDate" class="execution-calendar" aria-label="已完成清单日历">
          <template #date-cell="{data:day}">
            <span>{{ Number(day.day.slice(-2)) }}</span>
            <span v-if="history.counts[day.day]" class="history-count">{{ history.counts[day.day] }} 份</span>
          </template>
        </el-calendar>
        <div class="history-results">
          <h4>{{ historyDay }} 的已完成清单</h4>
          <el-empty v-if="!history.loading&&!history.plans.length" description="当天没有已完成清单" :image-size="56" />
          <HomeWorkPlan v-for="plan in history.plans" :key="plan.id" :plan="plan" history :show-owner="auth.isAdmin&&scope==='all'" />
        </div>
      </div>
    </section>
    <el-dialog v-model="finish.open" title="确认此清单已完成" width="min(640px,96vw)" :close-on-click-modal="!finish.saving">
      <p class="lab-muted">确认后整份清单进入已完成日历。尚未执行的任务保留为「未完成」。</p>
      <div v-if="finish.plan?.items.length" class="finish-items">
        <div v-for="item in finish.plan.items" :key="item.key" class="finish-item">
          <b>{{ item.action }}</b><small>{{ item.location }}</small>
          <el-input v-model="finish.notes[item.key]" type="textarea" :rows="2" maxlength="2000" placeholder="未完成原因（选填）" :aria-label="`${item.action}的未完成原因`" />
        </div>
      </div>
      <template #footer>
        <el-button :disabled="finish.saving" @click="finish.open=false">取消</el-button>
        <el-button type="primary" :loading="finish.saving" @click="finishPlan">确认完成并归档</el-button>
      </template>
    </el-dialog>
    <el-dialog v-model="breeding.open" :title="`${breeding.strain} · 繁育笼与亲本`" width="min(920px,96vw)" top="6vh">
      <div v-loading="breeding.loading" class="detail-body">
        <el-empty v-if="!breeding.loading&&!breeding.cages.length" description="没有繁育笼" :image-size="50" />
        <section v-for="c in breeding.cages" :key="c.cage_id" class="breed-card">
          <header><b>{{ c.cage_code }}</b><span class="lab-muted">当前位置：{{ c.location }}</span><el-button link type="primary" @click="managePairing(c)">管理配对与窝次</el-button></header>
          <p v-for="event in c.parent_retirements" :key="event.id" class="parent-event">{{ event.text }}</p>
          <p v-if="c.former_breeding" class="lab-muted">原繁育笼 · 当前为{{ c.cage_kind||'非繁育笼' }}：保留与原亲本同笼的子代，窝次仍归原配对阶段。</p>
          <MouseRows :rows="c.parents" :genes="breeding.genes" />
          <BreedingLitterSummary :cycles="c.breeding_cycles||[]" :available="Array.isArray(c.breeding_cycles)&&Array.isArray(c.current_litters)" :current-litters="c.current_litters||[]" :pending-litters="c.litters||[]" :cage-id="c.cage_id" @visibility="togglePairing" />
          <LazyDetails v-if="c.young.length">
            <template #summary>同笼子代及其他个体（{{ c.young.length }}）</template>
            <MouseRows :rows="c.young" :genes="breeding.genes" />
          </LazyDetails>
        </section>
      </div>
    </el-dialog>
    <el-dialog v-model="pairing.open" title="亲本配对与窝次管理" width="min(900px,96vw)" append-to-body>
      <p class="lab-muted">窝次归属绑定亲本档案。更换亲本请新建配对阶段；本页登记配对历史不会移动小鼠，实际分笼请在小鼠档案或处理清单登记。</p>
      <BreedingHistory v-if="pairing.open&&pairing.cage" :key="pairing.cage.cage_id" :cage-id="pairing.cage.cage_id" :strain="breeding.strain" :seed-parents="pairing.cage.parents.map(m=>({mouse_id:m.id,mouse_code:m.mouse_code,role:m.gender==='M'?'father':m.gender==='F'?'mother':'unknown'}))" current-parents can-edit @saved="refreshBreeding" />
    </el-dialog>
    <el-dialog v-model="genotype.open" :title="`${genotype.strain} · ${genotype.gene} = ${genotype.value}（${genotype.mice.length} 只在笼）`" width="min(920px,96vw)" top="6vh">
      <div v-loading="genotype.loading" class="detail-body"><MouseRows :rows="genotype.mice" :genes="genotype.genes" show-cage :highlight="genotype.gene" /></div>
    </el-dialog>
    <CompleteItemDialog v-model="dialogOpen" :plan="active.plan" :item="active.item" :initial-state="active.state" />
  </div>
</template>

<script setup>
import {ref,reactive,computed,watch,onMounted,onBeforeUnmount} from 'vue'
import {ElMessage} from 'element-plus'
import api,{qiwulabApi,dutyApi} from '@/api'
import {useAuthStore} from '@/stores/auth'
import CompleteItemDialog from '@/components/CompleteItemDialog.vue'
import HomeWorkPlan from '@/components/HomeWorkPlan.vue'
import MouseRows from '@/components/MouseRows.vue'
import LazyDetails from '@/components/LazyDetails.vue'
import BreedingLitterSummary from '@/components/BreedingLitterSummary.vue'
import BreedingHistory from '@/components/BreedingHistory.vue'
const auth=useAuthStore(),loading=ref(false),scope=ref('mine'),dialogOpen=ref(false)
const data=reactive({strains:[],totals:{},rows:[],plans:[],parent_retirements:[]}),t=computed(()=>data.totals)
const active=reactive({plan:null,item:null,state:'done'})
const dateText=d=>`${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`
const today=()=>new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Shanghai'}).format(new Date())
const executionMode=ref('pending'),historyDate=ref(new Date(`${today()}T12:00:00`))
const historyDay=computed(()=>dateText(historyDate.value))
const history=reactive({counts:{},plans:[],loading:false})
const finish=reactive({open:false,saving:false,plan:null,notes:{}})
const nextDuty=ref(null)
async function loadDuty(){try{const r=await dutyApi.list({start:new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Shanghai'}).format(new Date())});nextDuty.value=r.days.find(d=>d.people.some(p=>p.username===auth.user?.username))||null}catch{nextDuty.value=null}}
let loadRequest = 0
async function load() {
  const id = ++loadRequest
  loading.value = true
  try {
    const next = await qiwulabApi.home({scope:scope.value})
    if(id === loadRequest) Object.assign(data, next)
  } catch(e) {
    if(id === loadRequest) ElMessage.error(e.response?.data?.detail || '首页加载失败')
  } finally {
    if(id === loadRequest) loading.value = false
  }
}
let historyRequest=0
async function loadHistory(){
  const request=++historyRequest,date=historyDate.value
  const start=dateText(new Date(date.getFullYear(),date.getMonth(),1)),end=dateText(new Date(date.getFullYear(),date.getMonth()+1,0))
  history.loading=true;history.plans=[]
  try{
    const result=await qiwulabApi.homeWorkHistory({start,end,on_date:historyDay.value,scope:scope.value})
    if(request===historyRequest)Object.assign(history,result)
  }catch(e){if(request===historyRequest)ElMessage.error(e.response?.data?.detail||'已完成清单加载失败')}
  finally{if(request===historyRequest)history.loading=false}
}
watch([executionMode,historyDay,scope],()=>{if(executionMode.value==='history')loadHistory()})
function reviewPlan(plan){
  Object.assign(finish,{open:true,plan,notes:Object.fromEntries(plan.items.map(item=>[item.key,item.result?.note||'']))})
}
async function finishPlan(){
  const plan=finish.plan
  if(!plan||finish.saving)return
  finish.saving=true
  try{
    await qiwulabApi.finishWorkExecution(plan.id,{version:plan.version,notes:finish.notes})
    finish.open=false;historyDate.value=new Date(`${plan.scheduled_on}T12:00:00`);executionMode.value='history'
    window.dispatchEvent(new Event('work-plan-updated'))
    ElMessage.success('清单已归档到完成日历')
  }catch(e){
    ElMessage.error(e.response?.data?.detail||'清单归档失败')
    if(e.response?.status===409){finish.open=false;await load()}
  }finally{finish.saving=false}
}
const breeding=reactive({open:false,loading:false,strain:'',genes:[],cages:[]})
const pairing=reactive({open:false,cage:null})
function managePairing(c){pairing.cage=c;pairing.open=true}
async function refreshBreeding(){await showBreeding(breeding.strain)}
async function togglePairing(cycle,hidden){try{await api.put(`/qiwulab/breeding/cycles/${cycle.id}/visibility`,{hidden,version:cycle.version});await refreshBreeding();ElMessage.success(hidden?'已隐藏，可展开历史配对查看':'已恢复显示')}catch(e){ElMessage.error(e.response?.data?.detail||'保存失败')}}
const genotype=reactive({open:false,loading:false,strain:'',gene:'',value:'',genes:[],mice:[]})
const detailRequests = new WeakMap()
async function loadDetails(dialog, initial, request) {
  const id = Symbol()
  detailRequests.set(dialog, id)
  Object.assign(dialog, {open:true, loading:true, ...initial})
  try {
    const result = await request()
    if(detailRequests.get(dialog) === id) Object.assign(dialog, result)
  } catch(e) {
    if(detailRequests.get(dialog) === id) ElMessage.error(e.response?.data?.detail || '加载失败')
  } finally {
    if(detailRequests.get(dialog) === id) dialog.loading = false
  }
}
function showBreeding(strain) {
  return loadDetails(breeding, {strain, cages:[], genes:[]}, () => qiwulabApi.homeBreeding(strain))
}
function showGenotype(strain,gene,value) {
  return loadDetails(genotype, {strain,gene,value,mice:[],genes:[]}, () => qiwulabApi.homeGenotype({strain,gene,value}))
}
function open(plan,item,state){Object.assign(active,{plan,item,state});dialogOpen.value=true}
function refresh(){load();if(executionMode.value==='history')loadHistory()}
onMounted(()=>{loadDuty();load();window.addEventListener('work-plan-updated',refresh)})
onBeforeUnmount(()=>window.removeEventListener('work-plan-updated',refresh))
</script>

<style scoped>
.my-home{display:flex;flex-direction:column;gap:16px}
.home-head{display:flex;justify-content:space-between;align-items:flex-end;gap:12px;flex-wrap:wrap}
.home-head h2{margin:0 0 6px;font-size:20px}
.head-actions{display:flex;gap:8px;align-items:center}
.chip{display:inline-block;padding:2px 10px;border-radius:999px;background:#eff6ff;color:#1d4ed8;font-size:12px;margin-right:6px;font-weight:600}
.chip.small{padding:0 8px;font-size:11px}
.duty-banner{display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;background:#eff6ff;border:1px solid #bfdbfe;border-radius:10px;padding:8px 14px;font-size:13px;color:#1e3a8a}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px}
.tile{background:#fff;border:1px solid #e2e8f0;border-top:4px solid var(--c);border-radius:12px;padding:12px 14px;display:flex;flex-direction:column;gap:2px}
.tile span{font-size:12px;color:#64748b}.tile b{font-size:26px;color:var(--c);line-height:1.2}.tile small{font-size:12px;color:#94a3b8}
.tile.blue{--c:#2563eb}.tile.pink{--c:#db2777}.tile.slate{--c:#334155}.tile.cyan{--c:#0891b2}.tile.amber{--c:#d97706}.tile.red{--c:#dc2626}
.card{background:#fff;border:1px solid #e2e8f0;border-radius:12px;padding:14px 16px}
.card h3{margin:0 0 10px;font-size:15px}.card h3 small{font-weight:400;font-size:12px;color:#94a3b8;margin-left:6px}
.gene-line{display:flex;flex-wrap:wrap;gap:4px;align-items:center;margin:2px 0}
.gene-line b{font-size:12px;margin-right:2px}
.gene-chip{font-size:11px;padding:0 6px;border-radius:4px;background:#f0fdf4;color:#166534;border:1px solid #bbf7d0;cursor:pointer;font-family:inherit;line-height:18px}
.gene-chip:hover{border-color:#16a34a;background:#dcfce7}
.num-link{font-weight:700;font-size:14px}
.detail-body{max-height:72vh;overflow:auto}
.breed-card{border:1px solid #e2e8f0;border-left:4px solid #db2777;border-radius:8px;padding:8px 10px;margin-bottom:10px}
.breed-card header{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-bottom:6px}
.breed-card details{margin-top:6px;font-size:12px}
.litter-chip{font-size:11px;padding:0 6px;border-radius:999px;background:#fdf2f8;color:#9d174d;border:1px solid #fbcfe8}
.gene-chip.none{background:#f8fafc;color:#94a3b8;border-color:#e2e8f0}
.parent-event{display:flex;gap:8px;flex-wrap:wrap;margin:4px 0;color:#9f1239;font-size:13px;overflow-wrap:anywhere}
.execution-header{display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:12px}
.execution-header h3{margin:0}.execution-history{display:grid;grid-template-columns:minmax(260px,360px) minmax(0,1fr);gap:16px;align-items:start}
.execution-calendar{border:1px solid #e2e8f0;border-radius:8px;min-width:0}
.execution-calendar :deep(.el-calendar__header){padding:8px;gap:4px;flex-wrap:wrap}
.execution-calendar :deep(.el-calendar__body){padding:8px}
.execution-calendar :deep(.el-calendar-day){height:45px;padding:3px 5px;font-size:12px}
.execution-calendar :deep(.el-calendar-table th){padding:4px;font-size:11px}
.history-count{display:block;color:#1d4ed8;font-size:11px;font-weight:600;line-height:1.3;white-space:nowrap}
.history-results h4{font-size:14px;margin:0 0 8px}
.finish-items{display:flex;flex-direction:column;gap:10px;max-height:55vh;overflow:auto}
.finish-item{display:grid;gap:4px;background:#fff7ed;border-left:3px solid #ea580c;border-radius:4px;padding:8px;overflow-wrap:anywhere}
.finish-item b{color:#9a3412}.finish-item small{color:#64748b}
@media(max-width:780px){.execution-history{grid-template-columns:minmax(0,1fr)}}
</style>
