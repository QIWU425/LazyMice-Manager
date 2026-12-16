<template>
  <aside class="band-guide" :class="{'many-bands':bands.length>3}" aria-label="条带大小参照">
    <div class="guide-head">
      <Ruler :size="15"/><strong>条带大小</strong><span>bp</span>
      <button v-if="!readonly" type="button" :disabled="!gene||loading" @click="edit()">{{ bands.length?'修改':'设置' }}</button>
    </div>
    <div v-if="bands.length" class="guide-lines">
      <div v-for="b of bands" :key="b.label" class="guide-row" :class="colorClass(b.label)">
        <b>{{b.label}}</b><span>{{b.size}}</span>
      </div>
    </div>
    <p v-else-if="legacy">{{legacy}}</p>
    <p v-else>{{readonly?'历史记录未填写':!gene?'先选择检测基因':loading?'加载中…':failed?'加载失败，点击设置重试':'首次判读前必填'}}</p>
    <el-dialog v-if="!readonly" v-model="open" append-to-body title="设置条带大小" width="min(520px,95vw)" top="7vh"
      :close-on-click-modal="false" :close-on-press-escape="!saving" :show-close="!saving" @opened="focusBlank" @closed="closeDialog">
      <form ref="form" class="band-form" @submit.prevent="save">
        <div class="scope"><b>{{strain}} · {{gene}}</b></div>
        <p>每个基因型填写一行，多条带用 + 连接。可以增减型号。</p>
        <p v-if="legacy&&!bands.length">原备注　{{legacy}}</p>
        <div class="grid heading"><span>基因型</span><span>条带大小（bp）</span></div>
        <div class="band-fields">
          <div class="grid" v-for="(b,i) in rows" :key="i">
            <input class="band-name" v-model="b.label" maxlength="64" :aria-label="'基因型 '+(i+1)" placeholder="型号" :disabled="saving"/>
            <input class="band-size" v-model="b.size" maxlength="100" :aria-label="'条带大小 '+(i+1)" placeholder="请输入大小" :disabled="saving"/>
            <button type="button" class="remove" :aria-label="'移除第 '+(i+1)+' 行'" :disabled="saving||rows.length===1" @click="rows.splice(i,1)"><Trash2 :size="15"/></button>
          </div>
        </div>
        <div class="add-row">
          <el-button size="small" :disabled="saving||rows.length>=100" @click="add()"><Plus :size="14"/>添加型号</el-button>
          <el-button v-for="name of suggestions" :key="name" size="small" plain :disabled="saving||rows.length>=100" @click="add(name)">＋ {{name}}</el-button>
        </div>
        <p>保存在当前账号，下次同一品系和基因会自动带入。已归档的参照保持原样。</p>
        <div class="error" v-if="error" role="alert">{{error}}</div>
        <el-button v-if="conflict" type="warning" plain @click="reload">载入最新参照</el-button>
      </form>
      <template #footer>
        <el-button :disabled="saving" @click="open=false">取消</el-button>
        <el-button type="primary" :loading="saving" :disabled="conflict" @click="save">保存参照</el-button>
      </template>
    </el-dialog>
  </aside>
</template>

<script setup>
import {computed,ref,nextTick,onBeforeUnmount} from 'vue'
import {ElMessage} from 'element-plus'
import {Ruler,Trash2,Plus} from 'lucide-vue-next'
import {qiwulabApi} from '@/api'
import {apiErrorMessage} from '@/utils/apiError'
import {missingBands,validateBands,callKeys,copy,colorClass} from '@/utils/gelMath'

const props=defineProps({boardId:String,strain:String,gene:String,readonly:Boolean,modelValue:Array,legacy:String,calls:Array})
const emit=defineEmits(['update:modelValue','editing'])
const bands=computed(()=>props.modelValue||[])
const rows=ref([]),open=ref(false),loading=ref(false),saving=ref(false),form=ref(null)
const error=ref(''),failed=ref(false),conflict=ref(false)
const suggestions=computed(()=>missingBands(rows.value,callKeys.map(k=>k.text)))
let pending=null, revision=0, requested=[], accept=false, disposed=false, reading
async function load(replace=false){
  if(props.readonly||!props.gene)return
  loading.value=true
  try{
    const result=await qiwulabApi.gelBandTemplate(props.boardId,props.strain,props.gene)
    if(disposed)return
    revision=result.revision
    failed.value=false
    // Never replace the copy saved with a historical or in-progress slice.
    if(replace)prepare(result.bands)
    else if(!bands.value.length&&result.bands.length&&!props.calls.length)emit('update:modelValue',copy(result.bands))
  }catch{
    if(!disposed)failed.value=true
  }finally{loading.value=false}
}
reading=load()
function prepare(saved){
  const base=saved.length?copy(saved):['WT','KO','HE'].map(label=>({label,size:''}))
  rows.value=[...base,...missingBands(base,[...props.calls,...requested]).map(label=>({label,size:''}))]
  error.value=''
  conflict.value=false
}
async function edit(values=[]){
  if(props.readonly||!props.gene||pending||disposed)return false
  if(failed.value)reading=load()
  await reading
  if(disposed||pending)return false
  if(failed.value){ElMessage.error('条带参照未能载入，请重试');return false}
  requested=values
  prepare(bands.value)
  accept=false
  emit('editing',true)
  open.value=true
  return new Promise(resolve=>{pending=resolve})
}
async function ensure(values=[]){
  if(props.readonly||disposed||pending)return false
  await reading
  if(disposed||pending)return false
  if(bands.value.length&&!missingBands(bands.value,[...props.calls,...values]).length)return true
  return edit(values)
}
defineExpose({ensure})
async function reload(){
  reading=load(true)
  await reading
  if(failed.value)error.value='读取最新参照失败，请重试'
}
function focusBlank(){
  const inputs=Array.from(form.value?.querySelectorAll('input')||[])
  const target=inputs.find(input=>!input.value.trim()) || inputs[1]
  target?.focus()
}
function add(label=''){
  rows.value.push({label,size:''})
  nextTick(()=>form.value?.querySelector('.band-fields .grid:last-child '+(label?'.band-size':'.band-name'))?.focus())
}
async function save(){
  if(saving.value||conflict.value)return
  const check=validateBands(rows.value,[...props.calls,...requested])
  if(check.error){error.value=check.error;focusBlank();return}
  saving.value=true
  try{
    const result=await qiwulabApi.saveGelBandTemplate(props.boardId,{
      strain:props.strain,gene:props.gene,bands:check.bands,revision
    })
    if(disposed)return
    revision=result.revision
    emit('update:modelValue',copy(result.bands))
    accept=true
    open.value=false
  }catch(e){
    conflict.value=e.response?.status===409
    error.value=apiErrorMessage(e,'条带参照未保存，请重试')
  }finally{saving.value=false}
}
function closeDialog(){
  emit('editing',false)
  pending?.(accept)
  pending=null
}
onBeforeUnmount(()=>{disposed=true;pending?.(false)})
</script>

<style scoped>
.band-guide{box-sizing:border-box;align-self:start;border:1px solid #246177;border-radius:10px;background:#0b2032;padding:8px 11px;color:#e2eefa;min-width:194px;max-width:100%}
.guide-head,.guide-row{display:flex;align-items:center;gap:6px;line-height:1.4}
.guide-head{color:#87deed;font-size:12px}
.guide-head span{font:12px ui-monospace,monospace;color:#90aabd}
.guide-head button{padding:1px 3px;margin-left:auto;color:#9bdfff;background:none;border:0;cursor:pointer;font:inherit}
.guide-head button:hover{color:white;text-decoration:underline}
.guide-head button:disabled{opacity:.5}
.guide-lines{margin-top:5px;max-height:125px;overflow:auto;scrollbar-width:thin}
.guide-row{padding:2px 0;justify-content:space-between;gap:12px;font-size:14px;overflow-wrap:anywhere}
.guide-row b{color:#e5f4ff;max-width:56%}
.guide-row span{color:#ffdc83;font:700 15px/1.25 ui-monospace,monospace;text-align:right;overflow-wrap:anywhere}
.guide-row+.guide-row{border-top:1px solid #203a4c}
.many-bands .guide-lines{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));column-gap:14px}
.many-bands .guide-row{gap:6px;border-top:1px solid #203a4c}
.many-bands .guide-row span{font-size:14px}
@media(max-width:800px){
  .guide-lines{max-height:89px}
  .guide-row{padding:1px 0}
  .band-guide{padding:5px 9px}
}
.band-guide p{font-size:12px;line-height:1.6;margin:4px 0 0;color:#ffe3a6;overflow-wrap:anywhere}
.band-form{font-size:13px;line-height:1.55;color:#54657c}
.band-form p{margin:8px 0 12px}
.scope{color:#12557b;font-size:15px;overflow-wrap:anywhere}
.grid{display:grid;grid-template-columns: minmax(70px,2fr) minmax(105px,3fr) 28px;align-items:center;gap:8px}
.heading{font-weight:600;color:#34475b}
.band-fields{max-height:36vh;overflow:auto;padding:2px}
.band-fields input{width:100%;min-width:0;border:1px solid #c8d4e4;background:#fff;border-radius:6px;padding:8px;color:#1e293b;box-sizing:border-box;font:inherit}
.band-fields input:focus{outline:2px solid #4ca3f7}
.band-fields .grid{margin:5px 0}
.remove{color:#60768c;border:0;background:none;display:grid;place-items:center;cursor:pointer;padding:6px}
.remove:disabled{opacity:.3;cursor:default}
.add-row{display:flex;flex-wrap:wrap;align-items:center;gap:6px;margin:7px 0 14px}
.add-row .el-button+.el-button{margin-left:0}
.error{color:#bd3424;overflow-wrap:anywhere}
</style>
