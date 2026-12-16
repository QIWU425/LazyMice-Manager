<template>
  <div class="duty-page" v-loading="loading">
    <section v-if="nextMine" class="my-duty">
      <div><b>我的下一次值班：{{ nextMine.on_date }}（{{ nextMine.weekday }}）</b>
        <span>同班：{{ nextMine.people.filter(p=>p.username!==auth.user?.username).map(p=>p.name).join('、') || '仅本人' }} · 已提交 {{ nextMine.plan_count }} 份清单</span></div>
      <el-button type="primary" @click="openDay(nextMine)">查看当日汇总清单</el-button>
    </section>

    <div class="toolbar">
      <el-checkbox v-model="showPast">显示已过去的日期</el-checkbox>
      <span class="lab-muted">值班表用于饲养区。所有已登录成员均可按楼栋查看当天汇总。</span>
      <template v-if="auth.isAdmin">
        <el-upload :show-file-list="false" accept=".docx" :http-request="importRoster"><el-button type="primary" plain :loading="importing">导入 Word 值班表</el-button></el-upload>
        <el-button @click="editDay()">＋ 添加日期</el-button>
      </template>
    </div>

    <el-table :data="shownDays" size="small" border :row-class-name="rowClass" empty-text="暂无值班安排">
      <el-table-column label="日期"><template #default="{row}"><b>{{ row.on_date }}</b> <span class="lab-muted">{{ row.weekday }}</span><el-tag v-if="row.on_date===today" size="small" type="danger" effect="plain" class="ml">今天</el-tag></template></el-table-column>
      <el-table-column label="进入人员"><template #default="{row}">
        <span v-for="p in row.people" :key="p.name" class="person" :class="{me:p.username===auth.user?.username,unmatched:!p.username}" :title="p.username?p.username:'未匹配到系统账号，无法查看汇总清单'">{{ p.name }}</span>
      </template></el-table-column>
      <el-table-column prop="note" label="备注" />
      <el-table-column label="已提交清单"><template #default="{row}"><span :class="{zero:!row.plan_count}">{{ row.plan_count }} 份</span></template></el-table-column>
      <el-table-column label="操作"><template #default="{row}"><div class="row-actions">
        <el-button v-if="row.can_view" link type="primary" size="small" @click="openDay(row)">当日汇总</el-button>
        <template v-if="auth.isAdmin"><el-button link size="small" @click="editDay(row)">编辑</el-button><el-button link size="small" type="danger" @click="removeDay(row)">删除</el-button></template>
      </div></template></el-table-column>
    </el-table>

    <el-drawer v-model="dayOpen" :title="`当日汇总清单 · ${day.on_date} ${day.weekday||''}`" size="min(760px, 96vw)">
      <div v-loading="dayLoading">
        <el-radio-group v-model="buildingId" aria-label="汇总楼栋" class="building-switch">
          <el-radio-button v-for="b in day.buildings" :key="b.id" :value="b.id">{{ b.label }}</el-radio-button>
        </el-radio-group>
        <template v-if="building">
        <div class="day-head">
          <b>{{ building.assignment }}</b>
          <div class="day-actions"><el-button type="primary" @click="copyDay">复制本楼汇总</el-button><el-button @click="downloadDay">下载 MD</el-button></div>
        </div>
        <el-empty v-if="!dayLoading&&!building.plans.length" description="当天本楼暂无处理清单" :image-size="50" />
        <div v-else class="plan-chips">
          <span v-for="p in building.plans" :key="p.id" class="plan-chip">{{ p.owner_name }} · {{ p.strains.join('、') }} · {{ p.items.length }} 项<template v-if="p.progress.done"> · 已完成 {{ p.progress.done }}</template></span>
        </div>
        <p class="lab-muted">复制到邮件或 Word 时，正文为 16 磅，分区标题和重点词带颜色。发送前请核对最新清单。</p>
        <!-- renderMarkdownLite escapes all text before adding tags -->
        <div class="md-render" v-html="dayHtml"></div>
        </template>
      </div>
    </el-drawer>

    <el-dialog v-model="editOpen" :title="editForm.existing?`编辑值班 · ${editForm.on_date}`:'添加值班日期'" width="min(480px, 96vw)">
      <el-form label-position="top">
        <el-form-item label="日期"><el-date-picker v-model="editForm.on_date" type="date" value-format="YYYY-MM-DD" :disabled="editForm.existing" :clearable="false" /></el-form-item>
        <el-form-item label="值班人员（系统账号）"><el-select v-model="editForm.usernames" multiple filterable><el-option v-for="u in users" :key="u.username" :value="u.username" :label="`${u.display_name||u.username}（${u.username}）`" /></el-select></el-form-item>
        <el-form-item label="其他人员（无账号，仅显示）"><el-select v-model="editForm.extra_names" multiple filterable allow-create default-first-option placeholder="输入姓名后回车" /></el-form-item>
        <el-form-item label="备注"><el-input v-model="editForm.note" maxlength="500" /></el-form-item>
      </el-form>
      <template #footer><el-button @click="editOpen=false">取消</el-button><el-button type="primary" :loading="saving" @click="saveDay">保存</el-button></template>
    </el-dialog>
  </div>
</template>

<script setup>
import {ref,reactive,computed,onMounted} from 'vue'
import {ElMessage,ElMessageBox} from 'element-plus'
import {dutyApi,authApi} from '@/api'
import {useAuthStore} from '@/stores/auth'
import {renderMarkdownLite,copyRich} from '@/utils/markdownLite'
const auth=useAuthStore(),loading=ref(false),days=ref([]),today=ref(''),showPast=ref(false),importing=ref(false),saving=ref(false),users=ref([])
const fail=e=>ElMessage.error(e.response?.data?.detail||e.message||'操作失败')
const shownDays=computed(()=>days.value.filter(d=>showPast.value||d.on_date>=today.value))
const nextMine=computed(()=>days.value.find(d=>d.on_date>=today.value&&d.people.some(p=>p.username===auth.user?.username)))
function rowClass({row}){return [row.on_date<today.value?'past':'',row.people.some(p=>p.username===auth.user?.username)?'mine':'',row.on_date===today.value?'today':''].join(' ')}
async function load(){loading.value=true;try{const r=await dutyApi.list();days.value=r.days;today.value=r.today}catch(e){fail(e)}finally{loading.value=false}}

const dayOpen=ref(false),dayLoading=ref(false),day=reactive({}),buildingId=ref('housing')
const building=computed(()=>day.buildings?.find(b=>b.id===buildingId.value))
const dayHtml=computed(()=>renderMarkdownLite(building.value?.markdown))
let dayRequest=0
async function openDay(row){
  const request=++dayRequest
  Object.keys(day).forEach(k=>delete day[k])
  Object.assign(day,{on_date:row.on_date,weekday:row.weekday})
  dayOpen.value=true;dayLoading.value=true
  try{const response=await dutyApi.day(row.on_date);if(dayRequest===request)Object.assign(day,response)}
  catch(e){if(dayRequest===request)fail(e)}
  finally{if(dayRequest===request)dayLoading.value=false}
}
async function copyDay(){const date=day.on_date,id=buildingId.value;try{const summary=await dutyApi.day(date);if(date!==day.on_date||id!==buildingId.value||!dayOpen.value)return;Object.assign(day,summary);await copyRich(summary.buildings.find(b=>b.id===id).markdown);ElMessage.success('已复制本楼汇总')}catch(e){fail(e)}}
async function downloadDay(){
  const date=day.on_date,id=buildingId.value
  try{
    const summary=await dutyApi.day(date)
    if(date!==day.on_date||id!==buildingId.value||!dayOpen.value)return
    Object.assign(day,summary)
  }catch(e){fail(e);return}
  const url=URL.createObjectURL(new Blob([building.value.markdown],{type:'text/markdown;charset=utf-8'}));const a=document.createElement('a');a.href=url;a.download=`${building.value.label}-${day.on_date}.md`;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)}

async function importRoster({file}){
  importing.value=true
  try{const r=await dutyApi.import(file);await load();ElMessage({type:r.unmatched.length?'warning':'success',duration:6000,message:`已导入 ${r.first} 至 ${r.last}：新增 ${r.created} 天，更新 ${r.updated} 天`+(r.unmatched.length?`；未匹配到账号：${r.unmatched.join('、')}`:'')})}
  catch(e){fail(e)}finally{importing.value=false}
}
const editOpen=ref(false),editForm=reactive({})
async function editDay(row){
  if(!users.value.length){try{users.value=(await authApi.listAdmins()).filter(u=>u.is_active)}catch{users.value=[]}}
  Object.assign(editForm,row?{existing:true,on_date:row.on_date,usernames:row.people.filter(p=>p.username).map(p=>p.username),extra_names:row.people.filter(p=>!p.username).map(p=>p.name),note:row.note}:{existing:false,on_date:today.value,usernames:[],extra_names:[],note:''})
  editOpen.value=true
}
async function saveDay(){saving.value=true;try{await dutyApi.save(editForm.on_date,{usernames:editForm.usernames,extra_names:editForm.extra_names,note:editForm.note});editOpen.value=false;await load();ElMessage.success('已保存')}catch(e){fail(e)}finally{saving.value=false}}
async function removeDay(row){try{await ElMessageBox.confirm(`删除 ${row.on_date} 的值班安排？`,'删除值班',{type:'warning'});await dutyApi.remove(row.on_date);await load()}catch(e){if(!['cancel','close'].includes(e))fail(e)}}
onMounted(load)
</script>

<style scoped>
.duty-page{display:flex;flex-direction:column;gap:12px}
.my-duty{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;background:linear-gradient(90deg,#eff6ff,#fff);border:1px solid #bfdbfe;border-left:5px solid #2563eb;border-radius:12px;padding:12px 16px}
.my-duty b{display:block;font-size:16px;color:#1e3a8a}
.my-duty span{font-size:13px;color:#475569}
.toolbar{display:flex;flex-wrap:wrap;gap:10px;align-items:center}
.person{display:inline-block;padding:1px 8px;margin:1px 4px 1px 0;border-radius:999px;background:#f1f5f9;font-size:12px}
.person.me{background:#2563eb;color:#fff;font-weight:600}
.person.unmatched{background:#fff;border:1px dashed #cbd5e1;color:#94a3b8}
.zero{color:#cbd5e1}
.ml{margin-left:6px}
:deep(.past){opacity:.55}
:deep(.mine td){background:#eff6ff !important}
:deep(.today td){box-shadow:inset 0 1px 0 #fca5a5,inset 0 -1px 0 #fca5a5}
.day-head{display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:8px}
.building-switch{margin-bottom:12px}
.plan-chips{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:6px}
.plan-chip{font-size:12px;padding:2px 8px;border-radius:6px;background:#f0fdf4;border:1px solid #bbf7d0;color:#166534}
.md-render{border:1px solid #e2e8f0;border-radius:8px;padding:12px 16px;background:#fff;font-size:13px;line-height:1.7}
.md-render :deep(h1){font-size:17px;margin:0 0 8px}.md-render :deep(h2){font-size:14px;margin:14px 0 6px;color:#1e3a8a}
.md-render :deep(blockquote){margin:0 0 8px;padding:6px 10px;border-left:3px solid #94a3b8;background:#f8fafc}
.md-render :deep(ol),.md-render :deep(ul){padding-left:20px;margin:4px 0}
.md-render :deep(.md-note){color:#64748b;font-size:12px}
.md-render :deep(.md-box){display:inline-block;width:10px;height:10px;border:1px solid #94a3b8;margin-right:6px}
</style>
