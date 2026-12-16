<template>
  <div class="emergency" v-loading="loading">
    <header class="em-head">
      <div class="incident-pick">
        <el-select v-model="currentId" placeholder="选择应急事件" style="width:320px" @change="loadIncident">
          <el-option v-for="i in incidents" :key="i.id" :value="i.id" :label="`${i.discovered_on} · ${i.title}（${i.status}）`" />
        </el-select>
        <el-button v-if="canEdit" type="danger" @click="openIncident()">＋ 新建应急事件</el-button>
      </div>
      <span class="lab-muted">{{ canEdit ? '检测与标记：管理员和品系负责人；转移、扑杀、保种：仅限本人负责的品系' : '只读：可查看全部感染分布与处置记录' }}</span>
    </header>

    <el-empty v-if="!inc" :image-size="70" description="暂无应急事件。动物房出现微生物感染时，在这里建立事件，按笼登记检测结果，在笼架图上查看分布，再进行转移、扑杀和保种。">
      <ol class="framework">
        <li v-for="s in opts.checklist" :key="s.key"><b>{{ s.title }}</b>：{{ s.hint }}</li>
      </ol>
    </el-empty>

    <template v-else>
      <section class="inc-card" :class="statusClass(inc.status)">
        <div class="inc-top">
          <div>
            <h2>{{ inc.title }} <span class="status-pill">{{ inc.status }}</span></h2>
            <p class="lab-muted">病原：<b>{{ inc.pathogen || '待确认' }}</b> · 发现 {{ inc.discovered_on }}<template v-if="inc.closed_on"> · 解除 {{ inc.closed_on }}</template> · 涉及房间：{{ inc.rooms.join('、') || '—' }} · 建立人 {{ inc.created_by }}</p>
            <p v-if="inc.description" class="desc">{{ inc.description }}</p>
          </div>
          <el-button v-if="canEdit" @click="openIncident(inc)">编辑 / 更新状态</el-button>
        </div>
        <div class="state-bar">
          <button v-for="s in opts.states" :key="s" type="button" class="state-chip" :class="{active:filterState===s}" :style="{'--c':STATE_COLORS[s]}" @click="filterState=filterState===s?'':s">
            <i></i>{{ s }} <b>{{ inc.state_counts[s]||0 }}</b>
          </button>
          <span class="lab-muted">点击筛选；未记录的在用笼位视为“未检测”</span>
        </div>
      </section>

      <el-tabs v-model="tab">
        <el-tab-pane label="笼架分布" name="map">
          <div class="map-tools">
            <el-select v-model="strainFilter" clearable placeholder="按品系高亮" size="small" style="width:160px"><el-option v-for="s in strains" :key="s" :value="s" /></el-select>
            <template v-if="canEdit">
              <el-button size="small" @click="selectState('阳性')">选中全部阳性</el-button>
              <el-button size="small" @click="selectState('疑似')">选中全部疑似</el-button>
              <el-button size="small" @click="selectState('未检测')">选中全部未检测</el-button>
            </template>
          </div>
          <div v-for="room in rooms" :key="room" class="room-block">
            <h3>{{ room }} <small>{{ roomSummary(room) }}</small></h3>
            <div class="rack-row">
              <div v-for="r in usedRacks(room)" :key="r.id" class="rack">
                <div class="rack-name">{{ r.name }}</div>
                <div class="grid" :style="{gridTemplateColumns:`22px repeat(${r.columns},minmax(58px,1fr))`}">
                  <span></span><span v-for="c in r.columns" :key="'h'+c" class="axis">{{ String.fromCharCode(64+c) }}</span>
                  <template v-for="row in r.rows" :key="'r'+row">
                    <span class="axis">{{ r.rows-row+1 }}</span>
                    <template v-for="col in r.columns" :key="row+'-'+col">
                      <button v-if="cageAt(r,(row-1)*r.columns+col-1)" type="button" class="cell" :class="cellClass(cageAt(r,(row-1)*r.columns+col-1))" :style="{'--c':STATE_COLORS[cageAt(r,(row-1)*r.columns+col-1).state]}" :title="cellTitle(cageAt(r,(row-1)*r.columns+col-1))" @click="toggle(cageAt(r,(row-1)*r.columns+col-1))">
                        <b>{{ cageAt(r,(row-1)*r.columns+col-1).cage_code }}</b>
                        <small>{{ cageAt(r,(row-1)*r.columns+col-1).strain }} · {{ cageAt(r,(row-1)*r.columns+col-1).live }}只</small>
                      </button>
                      <span v-else class="cell empty"></span>
                    </template>
                  </template>
                </div>
              </div>
            </div>
            <p v-if="emptyRacks(room).length" class="lab-muted">未放置笼位的笼架：{{ emptyRacks(room).map(r=>r.name).join('、') }}</p>
            <div v-if="unplaced(room).length" class="unplaced">
              <span class="lab-muted">未放置笼架：</span>
              <button v-for="c in unplaced(room)" :key="c.cage_id" type="button" class="cell inline" :class="cellClass(c)" :style="{'--c':STATE_COLORS[c.state]}" :title="cellTitle(c)" @click="toggle(c)"><b>{{ c.cage_code }}</b><small>{{ c.strain }} · {{ c.live }}只</small></button>
            </div>
          </div>
          <p v-if="inc.removed_cages.length" class="lab-muted">已删除笼位的历史标记：{{ inc.removed_cages.map(c=>`${c.cage_code}（${c.state}）`).join('、') }}</p>
        </el-tab-pane>

        <el-tab-pane :label="`检测记录（${inc.tests.length}）`" name="tests">
          <el-button v-if="canEdit" type="primary" size="small" class="mb" @click="openTest([])">＋ 登记检测</el-button>
          <el-table :data="inc.tests" size="small" empty-text="暂无检测记录">
            <el-table-column prop="sampled_on" label="采样日期" sortable />
            <el-table-column prop="cage_code" label="笼位" sortable />
            <el-table-column prop="mouse_codes" label="样本小鼠" />
            <el-table-column prop="sample_type" label="样本" />
            <el-table-column prop="method" label="方法" />
            <el-table-column prop="target" label="检测项目" />
            <el-table-column label="结果">
              <template #default="{row}">
                <el-select v-if="canEdit" :model-value="row.result" size="small" style="width:96px" @change="v=>updateTest(row,v)"><el-option v-for="r in opts.results" :key="r" :value="r" /></el-select>
                <span v-else class="result" :style="{color:STATE_COLORS[row.result]}">{{ row.result }}</span>
              </template>
            </el-table-column>
            <el-table-column prop="notes" label="备注" />
            <el-table-column prop="author" label="登记人" />
          </el-table>
        </el-tab-pane>

        <el-tab-pane label="保种评估" name="preserve">
          <p class="lab-muted">按品系统计确认“阴性 / 保种”笼位中的雌雄数量。每个品系至少保留可繁殖的阴性雌雄个体；数量不足时考虑冻精、冻胚或从合作单位引种。</p>
          <el-table :data="inc.preservation" size="small" :row-class-name="({row})=>row.warning?'warn-row':''">
            <el-table-column prop="strain" label="品系" />
            <el-table-column prop="live" label="在笼" />
            <el-table-column label="阴性/保种 ♂"><template #default="{row}"><b :class="{bad:!row.safe_male}">{{ row.safe_male }}</b></template></el-table-column>
            <el-table-column label="阴性/保种 ♀"><template #default="{row}"><b :class="{bad:!row.safe_female}">{{ row.safe_female }}</b></template></el-table-column>
            <el-table-column prop="preserved" label="已标记保种" />
            <el-table-column prop="positive" label="阳性笼内" />
            <el-table-column prop="risk" label="阳性/疑似笼内" />
            <el-table-column prop="untested" label="未检测/待结果" />
            <el-table-column label="提示"><template #default="{row}"><span class="bad">{{ row.warning }}</span></template></el-table-column>
          </el-table>
        </el-tab-pane>

        <el-tab-pane label="处置流程" name="steps">
          <div v-for="(s,i) in opts.checklist" :key="s.key" class="step" :class="{done:inc.checklist[s.key]?.done}">
            <el-checkbox :model-value="!!inc.checklist[s.key]?.done" :disabled="!canEdit||busy" @change="v=>toggleStep(s,v)" />
            <div><b>{{ i+1 }}. {{ s.title }}</b><p>{{ s.hint }}</p>
              <small v-if="inc.checklist[s.key]">{{ inc.checklist[s.key].done?'已完成':'已取消' }} · {{ inc.checklist[s.key].by }} · {{ inc.checklist[s.key].at.replace('T',' ').slice(0,16) }}<template v-if="inc.checklist[s.key].note"> · {{ inc.checklist[s.key].note }}</template></small>
            </div>
          </div>
        </el-tab-pane>

        <el-tab-pane :label="`操作日志（${inc.logs.length}）`" name="logs">
          <ol class="logs">
            <li v-for="g in inc.logs" :key="g.id"><b>{{ g.action }}</b> <small>{{ g.at.replace('T',' ') }} · {{ g.author }}</small><div>{{ describeLog(g) }}</div></li>
          </ol>
        </el-tab-pane>
      </el-tabs>

      <transition name="fade">
        <div v-if="canEdit && selected.length" class="select-bar">
          <span>已选 <b>{{ selected.length }}</b> 笼（{{ selectedMice }} 只）</span>
          <el-dropdown @command="openState"><el-button size="small">标记状态 ▾</el-button>
            <template #dropdown><el-dropdown-menu><el-dropdown-item v-for="s in opts.states" :key="s" :command="s">{{ s }}</el-dropdown-item></el-dropdown-menu></template>
          </el-dropdown>
          <el-button size="small" @click="openTest(selected)">登记检测</el-button>
          <el-button size="small" type="warning" @click="openTransfer">转移鼠房</el-button>
          <el-button size="small" type="success" @click="openState('保种')">保种</el-button>
          <el-button size="small" type="danger" @click="openCull">扑杀</el-button>
          <el-button size="small" text @click="selected=[]">清除选择</el-button>
        </div>
      </transition>
    </template>

    <!-- incident -->
    <el-dialog v-model="incOpen" :title="incForm.id?'编辑应急事件':'新建应急事件'" width="min(560px,96vw)">
      <el-form label-position="top">
        <el-form-item label="事件名称"><el-input v-model="incForm.title" maxlength="160" placeholder="例如 饲养区 A 架 MHV 阳性" /></el-form-item>
        <el-form-item label="病原 / 感染类型"><el-select v-model="incForm.pathogen" filterable allow-create default-first-option><el-option v-for="p in opts.pathogens" :key="p" :value="p" /></el-select></el-form-item>
        <el-form-item label="发现日期"><el-date-picker v-model="incForm.discovered_on" type="date" value-format="YYYY-MM-DD" :clearable="false" /></el-form-item>
        <el-form-item label="涉及房间"><el-select v-model="incForm.rooms" multiple filterable allow-create><el-option v-for="r in opts.rooms" :key="r" :value="r" /></el-select></el-form-item>
        <template v-if="incForm.id">
          <el-form-item label="当前阶段"><el-select v-model="incForm.status"><el-option v-for="s in opts.statuses" :key="s" :value="s" /></el-select></el-form-item>
          <el-form-item v-if="incForm.status==='已解除'" label="解除日期"><el-date-picker v-model="incForm.closed_on" type="date" value-format="YYYY-MM-DD" /></el-form-item>
        </template>
        <el-form-item label="情况说明"><el-input v-model="incForm.description" type="textarea" :rows="4" maxlength="10000" placeholder="发现经过、症状、通知了谁、动物中心要求等" /></el-form-item>
      </el-form>
      <template #footer><el-button @click="incOpen=false">取消</el-button><el-button type="primary" :loading="busy" @click="saveIncident">保存</el-button></template>
    </el-dialog>

    <!-- state -->
    <el-dialog v-model="stateOpen" :title="`标记为「${stateForm.state}」`" width="min(480px,96vw)">
      <p>{{ selectedCodes }}</p>
      <el-alert v-if="stateForm.state==='保种'" type="success" :closable="false" title="保种笼内在笼小鼠会在小鼠列表状态栏显示“保种”。只能标记本人负责品系的笼位。" class="mb" />
      <el-input v-model="stateForm.note" type="textarea" :rows="2" placeholder="说明（可选）" />
      <template #footer><el-button @click="stateOpen=false">取消</el-button><el-button type="primary" :loading="busy" @click="saveState">确认</el-button></template>
    </el-dialog>

    <!-- test -->
    <el-dialog v-model="testOpen" title="登记检测" width="min(560px,96vw)">
      <el-form label-position="top">
        <el-form-item label="笼位（每笼生成一条记录）"><el-select v-model="testForm.cage_ids" multiple filterable><el-option v-for="c in inc?.cages||[]" :key="c.cage_id" :value="c.cage_id" :label="`${c.cage_code} · ${c.strain} · ${c.room}`" /></el-select></el-form-item>
        <el-form-item label="样本小鼠（可选）"><el-input v-model="testForm.mouse_codes" placeholder="如 I102、I105 或 哨兵鼠S1" /></el-form-item>
        <div class="two">
          <el-form-item label="采样日期"><el-date-picker v-model="testForm.sampled_on" type="date" value-format="YYYY-MM-DD" :clearable="false" /></el-form-item>
          <el-form-item label="结果"><el-select v-model="testForm.result"><el-option v-for="r in opts.results" :key="r" :value="r" /></el-select></el-form-item>
          <el-form-item label="样本类型"><el-select v-model="testForm.sample_type" filterable allow-create><el-option v-for="s in opts.sample_types" :key="s" :value="s" /></el-select></el-form-item>
          <el-form-item label="方法"><el-select v-model="testForm.method" filterable allow-create><el-option v-for="s in opts.methods" :key="s" :value="s" /></el-select></el-form-item>
        </div>
        <el-form-item label="检测项目"><el-input v-model="testForm.target" :placeholder="inc?.pathogen||'默认为事件病原'" /></el-form-item>
        <el-form-item label="备注"><el-input v-model="testForm.notes" type="textarea" :rows="2" /></el-form-item>
        <el-checkbox v-model="testForm.apply_state">同时把笼位标记为该结果（已扑杀/保种的笼只有阳性才会覆盖）</el-checkbox>
      </el-form>
      <template #footer><el-button @click="testOpen=false">取消</el-button><el-button type="primary" :loading="busy" @click="saveTest">保存</el-button></template>
    </el-dialog>

    <!-- transfer -->
    <el-dialog v-model="transferOpen" title="转移鼠房" width="min(500px,96vw)">
      <p>{{ selectedCodes }}</p>
      <el-form label-position="top">
        <el-form-item label="转移到"><el-select v-model="transferForm.room" filterable allow-create default-first-option placeholder="选择或输入新房间名"><el-option v-for="r in opts.rooms" :key="r" :value="r" /></el-select></el-form-item>
        <el-form-item label="转移日期"><el-date-picker v-model="transferForm.on_date" type="date" value-format="YYYY-MM-DD" :clearable="false" /></el-form-item>
        <el-form-item label="说明"><el-input v-model="transferForm.note" type="textarea" :rows="2" /></el-form-item>
      </el-form>
      <p class="lab-muted">转移后笼位进入新房间的“待分配”区，请再到笼位管理放到实际笼架位置。新房间名会加入房间列表。</p>
      <template #footer><el-button @click="transferOpen=false">取消</el-button><el-button type="warning" :loading="busy" @click="saveTransfer">确认转移</el-button></template>
    </el-dialog>

    <!-- cull -->
    <el-dialog v-model="cullOpen" title="扑杀登记" width="min(640px,96vw)">
      <el-alert type="error" :closable="false" show-icon title="扑杀后小鼠状态改为死亡（安乐死）并记录日期；未编号幼鼠数量清零。勾选的个体作为保种保留。" class="mb" />
      <div v-for="c in selected" :key="c.cage_id" class="cull-cage">
        <b>{{ c.cage_code }}</b> <span class="lab-muted">{{ c.strain }} · {{ c.state }}<template v-if="c.pups"> · 未编号幼鼠 {{ c.pups }} 只</template><strong v-if="c.unknown_litters"> · 数量待补 {{ c.unknown_litters }} 窝（也将清零）</strong></span>
        <div class="cull-mice"><el-checkbox v-for="m in c.mice" :key="m.id" :model-value="cullForm.keep.includes(m.id)" @change="v=>toggleKeep(m.id,v)">保留 {{ m.mouse_code }}（{{ m.gender==='M'?'♂':m.gender==='F'?'♀':'?' }}）</el-checkbox></div>
      </div>
      <el-form label-position="top">
        <el-form-item label="扑杀日期"><el-date-picker v-model="cullForm.on_date" type="date" value-format="YYYY-MM-DD" :clearable="false" /></el-form-item>
        <el-form-item label="原因（必填）"><el-input v-model="cullForm.reason" placeholder="如 PCR 阳性，按动物中心要求扑杀" /></el-form-item>
        <el-form-item label="请输入“确认扑杀”"><el-input v-model="cullForm.confirm" /></el-form-item>
      </el-form>
      <template #footer><el-button @click="cullOpen=false">取消</el-button><el-button type="danger" :loading="busy" :disabled="cullForm.confirm!=='确认扑杀'||!cullForm.reason.trim()" @click="saveCull">执行登记（编号 {{ cullCount }} 只，未编号 {{ selectedPups }} 只{{ selectedUnknown ? '，另有 '+selectedUnknown+' 窝数量待补' : '' }}）</el-button></template>
    </el-dialog>
  </div>
</template>

<script setup>
import {ref,reactive,computed,onMounted} from 'vue'
import {ElMessage} from 'element-plus'
import {emergencyApi} from '@/api'
import {useAuthStore} from '@/stores/auth'
const auth=useAuthStore(),canEdit=computed(()=>auth.canManageLab)
const STATE_COLORS={未检测:'#94a3b8',待结果:'#a855f7',阴性:'#16a34a',疑似:'#f59e0b',阳性:'#dc2626',保种:'#0891b2',已清空:'#334155'}
const loading=ref(false),busy=ref(false),tab=ref('map'),incidents=ref([]),currentId=ref(null),inc=ref(null)
const opts=reactive({states:[],statuses:[],results:[],rooms:[],checklist:[],sample_types:[],methods:[],pathogens:[]})
const filterState=ref(''),strainFilter=ref(''),selected=ref([])
const today=()=>new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Shanghai'}).format(new Date())
const fail=e=>ElMessage.error(e.response?.data?.detail||e.message||'操作失败')

const strains=computed(()=>[...new Set((inc.value?.cages||[]).map(c=>c.strain).filter(Boolean))].sort())
const rooms=computed(()=>{if(!inc.value)return[];const set=new Set([...inc.value.racks.map(r=>r.room),...inc.value.cages.map(c=>c.room)]);return [...set].filter(Boolean)})
const placed=computed(()=>{const map={};for(const c of inc.value?.cages||[])if(c.rack_id!==null&&c.position!==null)map[c.rack_id+':'+c.position]=c;return map})
const cageAt=(rack,pos)=>placed.value[rack.id+':'+pos]
const usedRacks=room=>(inc.value?.racks||[]).filter(r=>r.room===room&&inc.value.cages.some(c=>c.rack_id===r.id))
const emptyRacks=room=>(inc.value?.racks||[]).filter(r=>r.room===room&&!inc.value.cages.some(c=>c.rack_id===r.id))
const unplaced=room=>(inc.value?.cages||[]).filter(c=>c.room===room&&(c.rack_id===null||!inc.value.racks.some(r=>r.id===c.rack_id)))
const selectedMice=computed(()=>selected.value.reduce((n,c)=>n+c.live,0))
const selectedCodes=computed(()=>selected.value.map(c=>c.cage_code).join('、'))
const selectedPups=computed(()=>selected.value.reduce((n,c)=>n+c.pups,0))
const selectedUnknown=computed(()=>selected.value.reduce((n,c)=>n+c.unknown_litters,0))
const selectionSnapshot=()=>Object.fromEntries(selected.value.map(c=>[c.cage_id,c.custody]))
const cullCount=computed(()=>selected.value.reduce((n,c)=>n+c.mice.filter(m=>!cullForm.keep.includes(m.id)).length,0))
function roomSummary(room){const list=(inc.value?.cages||[]).filter(c=>c.room===room);const pos=list.filter(c=>c.state==='阳性').length,sus=list.filter(c=>c.state==='疑似').length;return `${list.length} 笼 · 阳性 ${pos} · 疑似 ${sus}`}
function cellClass(c){return {selected:selected.value.some(s=>s.cage_id===c.cage_id),dim:(filterState.value&&c.state!==filterState.value)||(strainFilter.value&&c.strain!==strainFilter.value),breeding:c.breeding,solid:['阳性','疑似','保种','已清空'].includes(c.state)}}
function cellTitle(c){return `${c.cage_code} · ${c.strain} · ${c.state}\n在笼 ${c.live} 只（♂${c.male} ♀${c.female}）${c.pups?` · 幼鼠 ${c.pups}`:''}${c.unknown_litters?' · 数量待补 '+c.unknown_litters+' 窝':''}${c.breeding?' · 繁育笼':''}${c.note?'\n'+c.note:''}`}
function toggle(c){if(!canEdit.value)return;const i=selected.value.findIndex(s=>s.cage_id===c.cage_id);if(i>=0)selected.value.splice(i,1);else selected.value.push(c)}
function selectState(state){selected.value=(inc.value?.cages||[]).filter(c=>c.state===state&&(!strainFilter.value||c.strain===strainFilter.value))}
function statusClass(s){return {closed:s==='已解除',hot:['隔离处置中','扑杀中'].includes(s)}}

async function loadList(){incidents.value=await emergencyApi.list()}
let incidentRequest=0
async function loadIncident(){
  const request=++incidentRequest, id=currentId.value
  cullOpen.value=transferOpen.value=stateOpen.value=testOpen.value=false
  selected.value=[]
  if(!id){inc.value=null;loading.value=false;return}
  if(inc.value?.id!==id)inc.value=null
  loading.value=true
  try{const data=await emergencyApi.get(id);if(request===incidentRequest&&currentId.value===id)apply(data)}
  catch(e){if(request===incidentRequest)fail(e)}
  finally{if(request===incidentRequest)loading.value=false}
}
function apply(data){inc.value=data;const ids=new Set(selected.value.map(c=>c.cage_id));selected.value=data.cages.filter(c=>ids.has(c.cage_id))}
async function after(promise,message){busy.value=true;try{const data=await promise;if(data.id!==currentId.value)return false;apply(data);await loadList();if(message||data.message)ElMessage.success(data.message||message);return true}catch(e){fail(e);await loadIncident();return false}finally{busy.value=false}}

const incOpen=ref(false),incForm=reactive({})
function openIncident(i){Object.assign(incForm,i?{id:i.id,title:i.title,pathogen:i.pathogen,discovered_on:i.discovered_on,rooms:[...i.rooms],description:i.description,status:i.status,closed_on:i.closed_on}:{id:null,title:'',pathogen:'',discovered_on:today(),rooms:['饲养区'],description:'',status:'监测中',closed_on:null});incOpen.value=true}
async function saveIncident(){
  busy.value=true
  try{
    const body={title:incForm.title,pathogen:incForm.pathogen||'',discovered_on:incForm.discovered_on,rooms:incForm.rooms,description:incForm.description}
    const data=incForm.id?await emergencyApi.update(incForm.id,{...body,version:inc.value.version,status:incForm.status,closed_on:incForm.closed_on||null}):await emergencyApi.create(body)
    apply(data);currentId.value=data.id;incOpen.value=false;await loadList();ElMessage.success('已保存')
  }catch(e){fail(e)}finally{busy.value=false}
}
const stateOpen=ref(false),stateForm=reactive({state:'',note:''})
function openState(state){stateForm.state=state;stateForm.note='';stateOpen.value=true}
async function saveState(){if(await after(emergencyApi.states(inc.value.id,{version:inc.value.version,cage_ids:selected.value.map(c=>c.cage_id),expected:selectionSnapshot(),state:stateForm.state,note:stateForm.note}),'已标记'))stateOpen.value=false}
const testOpen=ref(false),testForm=reactive({})
function openTest(cages){Object.assign(testForm,{cage_ids:cages.map(c=>c.cage_id),mouse_codes:'',sampled_on:today(),sample_type:'粪便',method:'PCR',target:'',result:'待结果',notes:'',apply_state:true});testOpen.value=true}
async function saveTest(){if(await after(emergencyApi.tests(inc.value.id,{version:inc.value.version,...testForm}),'检测已登记'))testOpen.value=false}
async function updateTest(row,result){await after(emergencyApi.updateTest(row.id,{result,version:inc.value.version}),'结果已更新')}
const transferOpen=ref(false),transferForm=reactive({room:'观察区',on_date:today(),note:''})
function openTransfer(){Object.assign(transferForm,{room:'观察区',on_date:today(),note:''});transferOpen.value=true}
async function saveTransfer(){if(await after(emergencyApi.transfer(inc.value.id,{version:inc.value.version,cage_ids:selected.value.map(c=>c.cage_id),expected:selectionSnapshot(),...transferForm}),'已转移')){transferOpen.value=false;Object.assign(opts,await emergencyApi.options())}}
const cullOpen=ref(false),cullForm=reactive({keep:[],on_date:today(),reason:'',confirm:''})
function openCull(){Object.assign(cullForm,{keep:[],on_date:today(),reason:'',confirm:''});cullOpen.value=true}
function toggleKeep(id,on){cullForm.keep=on?[...cullForm.keep,id]:cullForm.keep.filter(x=>x!==id)}
async function saveCull(){if(await after(emergencyApi.cull(inc.value.id,{version:inc.value.version,cage_ids:selected.value.map(c=>c.cage_id),expected:selectionSnapshot(),keep_mouse_ids:cullForm.keep,on_date:cullForm.on_date,reason:cullForm.reason,confirm:cullForm.confirm}))){cullOpen.value=false;selected.value=[]}}
async function toggleStep(step,done){await after(emergencyApi.checklist(inc.value.id,{version:inc.value.version,key:step.key,done,note:''}))}
function describeLog(g){
  const d=g.detail||{},parts=[]
  if(d.cages)parts.push('笼位：'+(Array.isArray(d.cages)?d.cages.join('、'):d.cages))
  if(d.state)parts.push('标记为 '+d.state)
  if(d.result)parts.push('结果 '+d.result)
  if(d.room)parts.push('转至 '+d.room)
  if(d.killed)parts.push(`扑杀 ${d.killed.length} 只${d.pups?`，幼鼠 ${d.pups} 只`:''}${d.unknown_litters?'，另有 '+d.unknown_litters+' 窝数量待补':''}${d.kept?.length?`，保留 ${d.kept.join('、')}`:''}`)
  if(d.step)parts.push(`${d.step}：${d.done?'完成':'取消'}`)
  if(d.status)parts.push(`阶段 ${d.status_before?d.status_before+' → ':''}${d.status}`)
  for(const k of ['reason','note'])if(d[k])parts.push(d[k])
  return parts.join('；')
}
onMounted(async()=>{loading.value=true;try{Object.assign(opts,await emergencyApi.options());await loadList();currentId.value=incidents.value.find(i=>i.status!=='已解除')?.id||incidents.value[0]?.id||null;await loadIncident()}catch(e){fail(e)}finally{loading.value=false}})
</script>

<style scoped>
.emergency{display:flex;flex-direction:column;gap:12px;padding-bottom:70px}
.em-head{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}
.incident-pick{display:flex;gap:8px}
.framework{text-align:left;font-size:13px;color:#475569;line-height:1.9;max-width:720px;margin:0 auto}
.inc-card{background:#fff;border:1px solid #fecaca;border-left:6px solid #dc2626;border-radius:12px;padding:12px 16px}
.inc-card.closed{border-color:#bbf7d0;border-left-color:#16a34a}
.inc-top{display:flex;justify-content:space-between;gap:12px;align-items:flex-start}
.inc-card h2{margin:0;font-size:18px}
.status-pill{font-size:12px;padding:2px 8px;border-radius:999px;background:#fee2e2;color:#b91c1c;vertical-align:3px;margin-left:6px}
.closed .status-pill{background:#dcfce7;color:#166534}
.desc{white-space:pre-wrap;font-size:13px;color:#334155;margin:6px 0 0}
.state-bar{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin-top:10px}
.state-chip{display:inline-flex;align-items:center;gap:5px;border:1px solid #e2e8f0;background:#fff;border-radius:999px;padding:3px 10px;font-size:12px;cursor:pointer}
.state-chip i{width:10px;height:10px;border-radius:3px;background:var(--c)}
.state-chip b{color:var(--c)}
.state-chip.active{border-color:var(--c);background:color-mix(in srgb,var(--c) 10%,#fff)}
.map-tools{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:8px}
.room-block{margin-bottom:16px}
.room-block h3{margin:4px 0 8px;font-size:15px}.room-block h3 small{font-weight:400;color:#64748b;font-size:12px;margin-left:6px}
.rack-row{display:flex;flex-wrap:wrap;gap:16px}
.rack{background:#fff;border:1px solid #e2e8f0;border-radius:10px;padding:8px;overflow:auto;max-width:100%}
.rack-name{font-weight:600;font-size:13px;margin-bottom:6px}
.grid{display:grid;gap:3px}
.axis{font-size:11px;color:#94a3b8;display:flex;align-items:center;justify-content:center}
.cell{min-height:40px;border-radius:6px;border:1px solid color-mix(in srgb,var(--c) 55%,#fff);background:color-mix(in srgb,var(--c) 12%,#fff);display:flex;flex-direction:column;align-items:center;justify-content:center;font-size:11px;line-height:1.2;padding:2px;cursor:pointer;color:#0f172a}
.cell.solid{background:var(--c);color:#fff;border-color:var(--c)}
.cell small{font-size:10px;opacity:.85;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:100%}
.cell.empty{background:#f8fafc;border:1px dashed #e2e8f0;cursor:default}
.cell.breeding{box-shadow:inset 0 -3px 0 #db2777}
.cell.selected{outline:3px solid #0f172a;outline-offset:1px}
.cell.dim{opacity:.22}
.cell.inline{display:inline-flex;min-width:70px;margin:2px}
.unplaced{margin-top:6px}
.mb{margin-bottom:10px}
.two{display:grid;grid-template-columns:1fr 1fr;gap:0 12px}
.bad{color:#dc2626;font-weight:600}
:deep(.warn-row){background:#fef2f2}
.step{display:flex;gap:10px;padding:8px 10px;border-bottom:1px solid #f1f5f9}
.step p{margin:2px 0;font-size:12px;color:#64748b}
.step small{font-size:12px;color:#15803d}
.step.done b{color:#15803d}
.logs{list-style:none;padding:0;margin:0}
.logs li{padding:6px 0;border-bottom:1px solid #f1f5f9;font-size:13px}
.logs small{color:#94a3b8}
.select-bar{position:fixed;left:calc(50% + 110px);bottom:18px;transform:translateX(-50%);white-space:nowrap;z-index:30;display:flex;gap:8px;align-items:center;background:#0f172a;color:#fff;padding:8px 14px;border-radius:12px;box-shadow:0 10px 30px rgba(15,23,42,.35)}
.cull-cage{border:1px solid #fee2e2;border-radius:8px;padding:6px 10px;margin-bottom:6px}
.cull-mice{display:flex;flex-wrap:wrap;gap:4px 10px}
.result{font-weight:600}
</style>
