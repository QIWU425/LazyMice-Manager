<template>
  <div class="colony-notes">
    <h3 v-if="title">{{ title }}</h3>
    <p v-if="!readOnly" class="lab-muted">{{ hint }}</p>
    <div v-if="!readOnly&&auth.canManageLab" class="note-form">
      <el-input v-model="text" type="textarea" :rows="3" maxlength="10000" :placeholder="placeholder" />
      <div class="note-form-foot">
        <div class="color-picker" role="radiogroup" aria-label="备注颜色">
          <button v-for="c in NOTE_COLORS" :key="c.value" type="button" class="color-chip" :class="{active:color===c.value}" :style="{'--c':c.color}" :aria-checked="color===c.value" role="radio" @click="color=c.value">
            <span class="dot"></span>{{ c.label }}
          </button>
        </div>
        <el-button type="primary" :loading="busy" @click="save">追加备注</el-button>
      </div>
    </div>
    <el-empty v-if="!notes.length" description="暂无追加备注" :image-size="40" />
    <article v-for="note in notes" :key="note.id" class="note" :style="{'--c':noteColor(note.color)}">
      <small><span class="dot"></span>{{ note.author }} · {{ new Date(note.created_at+'Z').toLocaleString('zh-CN') }}<el-button v-if="!readOnly&&note.can_delete" link type="danger" size="small" @click="remove(note)">删除</el-button></small>
      <p>{{ note.text }}</p>
    </article>
  </div>
</template>
<script setup>
import {ref,watch} from 'vue'
import {ElMessage,ElMessageBox} from 'element-plus'
import api,{qiwulabApi} from '@/api'
import {useAuthStore} from '@/stores/auth'
import {NOTE_COLORS,noteColor} from '@/utils/mouseStatus'
const props=defineProps({
  mouseId:Number,cageId:Number,readOnly:Boolean,
  title:{type:String,default:'追加备注 / 用鼠请求'},
  hint:{type:String,default:'可向其他品系留言。留言会记录账号与时间，不改变小鼠身份、去留或归属。'},
  placeholder:{type:String,default:'例如：希望在某时间使用哪些小鼠，请负责人确认'},
})
const emit=defineEmits(['saved'])
const auth=useAuthStore(),notes=ref([]),text=ref(''),color=ref(''),busy=ref(false)
const target=()=>props.mouseId?{mouse_id:props.mouseId}:{cage_id:props.cageId}
async function load(){try{notes.value=await qiwulabApi.notes(target())}catch{ElMessage.error('备注加载失败')}}
async function remove(note){
  try{
    await ElMessageBox.confirm('删除后将不再显示这条备注。是否继续？','删除备注',{type:'warning'})
    await ElMessageBox.confirm('请再次确认删除所选备注；审计记录会保留。','再次确认',{type:'warning',confirmButtonText:'确认删除'})
    await api.delete(`/qiwulab/notes/${note.id}`,{data:{version:note.version,confirmation:'确认删除备注'}})
    await load();emit('saved');ElMessage.success('备注已删除')
  }catch(e){if(!['cancel','close'].includes(e))ElMessage.error(e.response?.data?.detail||'删除失败')}
}
async function save(){
  if(!text.value.trim())return
  busy.value=true
  try{await qiwulabApi.addNote({...target(),text:text.value,color:color.value});text.value='';await load();emit('saved');ElMessage.success('备注已追加，原始记录保持不变')}
  catch(e){ElMessage.error(e.response?.data?.detail||'保存失败')}
  finally{busy.value=false}
}
watch(()=>[props.mouseId,props.cageId],()=>{text.value='';color.value='';load()},{immediate:true})
</script>
<style scoped>
.note-form{margin-bottom:12px}
.note-form-foot{display:flex;justify-content:space-between;align-items:center;gap:8px;margin-top:8px;flex-wrap:wrap}
.color-picker{display:flex;gap:6px;flex-wrap:wrap}
.color-chip{display:inline-flex;align-items:center;gap:5px;padding:3px 9px;border-radius:999px;border:1px solid #e2e8f0;background:#fff;font-size:12px;color:#475569;cursor:pointer}
.color-chip.active{border-color:var(--c);background:color-mix(in srgb,var(--c) 10%,#fff);color:var(--c);font-weight:600}
.dot{display:inline-block;width:8px;height:8px;border-radius:50%;background:var(--c);margin-right:2px}
.note{padding:10px 12px;margin:8px 0;border:1px solid #e2e8f0;border-left:4px solid var(--c);border-radius:8px;background:#fff}
.note p{margin:4px 0 0;white-space:pre-wrap;overflow-wrap:anywhere;font-size:13px}
.note small{color:#64748b;display:flex;align-items:center;gap:4px}
</style>
