<template>
  <el-drawer v-model="visible" :title="batch.title" size="min(1020px,96vw)" append-to-body @closed="emit('close')">
    <div class="metadata">
      <el-tag :type="batch.committed?'success':'info'">{{ batch.committed?'已归档':'旧草稿' }} · 只读</el-tag>
      <b>{{batch.strain}}</b><span>{{batch.owner}}</span><span>{{batch.recorded_on}}</span>
      <span v-if="batch.sampled_at">剪尾日期 {{batch.sampled_at}}</span>
      <span>{{batch.samples.length}} 个样本</span>
      <el-button v-if="batch.gel_board && mayViewImages && (auth.isAdmin || batch.owner===auth.user.username)"
        type="primary" plain size="small" @click="router.push('/genotypes/board/'+batch.gel_board)">回看来源画板</el-button>
    </div>
    <p v-if="!batch.committed" class="notice">这份草稿尚未归档，内容保留供核对。如需继续鉴定，请在小鼠列表按鼠号新建画板。</p>
    <el-table :data="batch.samples" size="small" stripe border max-height="440" class="batch-record">
      <el-table-column type="index" width="48"/>
      <el-table-column label="鼠号" width="150">
        <template #default="{row}">{{ tagAtRecord(row.mouse_code, batch.current_codes?.[row.mouse_id||applied.get(row.key)]) || '未编号' }}</template>
      </el-table-column>
      <el-table-column v-for="p in batch.pages" :key="p.id" :label="p.gene" min-width="135">
        <template #default="{row}">
          <b>{{row.results?.[p.id]||'—'}}</b>
          <small v-if="locations.get(p.id)?.get(row.mouse_id)">{{locations.get(p.id).get(row.mouse_id)}}</small>
        </template>
      </el-table-column>
      <el-table-column label="性别" width="72"><template #default="{row}">{{({M:'雄',F:'雌'})[row.gender]||'未知'}}</template></el-table-column>
      <el-table-column label="出生日期" prop="dob" width="115"/>
      <el-table-column label="笼位" min-width="96"><template #default="{row}">{{cageCodes.get(row.cage_id)||(row.cage_id?'ID '+row.cage_id:'—')}}</template></el-table-column>
      <el-table-column label="代数" prop="generation" min-width="65"/>
      <el-table-column label="亲本" prop="parents" min-width="155"/>
    </el-table>
    <p v-if="batch.archive_directory && mayViewImages" class="notice">归档目录　{{batch.archive_directory}}</p>
    <p v-if="!mayViewImages && batch.images.length" class="notice">胶图仅供该品系负责人和管理员查看。</p>
    <section v-for="p in batch.pages" :key="p.id" class="attachments">
      <h4>{{p.gene}}</h4>
      <div v-if="mayViewImages" class="files">
        <div v-for="id in p.image_ids" :key="id" class="file">
          <el-button link type="primary" :disabled="fetching" @click="download(id,false)"><Download :size="15"/>{{images.get(id)?.original_name||'下载图片'}}</el-button>
          <el-button v-if="images.get(id)?.annotated_path" link type="primary" :disabled="fetching" @click="download(id,true)">下载标注图</el-button>
        </div>
      </div>
      <p v-if="p.notes">{{p.notes}}</p>
      <p v-else-if="!p.image_ids?.length">无附件或备注</p>
    </section>
  </el-drawer>
</template>

<script setup>
import {computed,ref} from 'vue'
import {useRouter} from 'vue-router'
import {Download} from 'lucide-vue-next'
import {ElMessage} from 'element-plus'
import {tagAtRecord} from '@/utils/earChange'
import {qiwulabApi} from '@/api'
import {useAuthStore} from '@/stores/auth'

const props=defineProps({batch:Object,cages:Array,mayViewImages:Boolean})
const emit=defineEmits(['close'])
const auth=useAuthStore(),router=useRouter(),visible=ref(true),fetching=ref(false)
const applied=computed(()=>new Map((props.batch.applied||[]).map(s=>[s.key,s.mouse_id])))
const images=computed(()=>new Map(props.batch.images.map(image=>[image.id,image])))
const cageCodes=computed(()=>new Map(props.cages.map(c=>[c.id,c.cage_code])))
const locations=computed(()=>{
  const pieces=new Map((props.batch.gel_slices||[]).map(p=>[p.image_id,p]))
  return new Map(props.batch.pages.map(page=>{
    const positions=new Map()
    page.image_ids.forEach((id,i)=>pieces.get(id)?.lanes.forEach((l,n)=>{
      if(l.mouse_id && l.result)positions.set(l.mouse_id,'切片 '+(i+1)+' · 第 '+(n+1)+' 道')
    }))
    return [page.id,positions]
  }))
})
async function download(id,annotated){
  if(fetching.value||!props.mayViewImages)return
  fetching.value=true
  try{
    const file=images.value.get(id)
    const blob=await qiwulabApi.image(id,annotated)
    const link=document.createElement('a')
    const url=URL.createObjectURL(blob)
    link.href=url
    link.download=annotated?file.annotated_path.split('/').pop():file.original_name
    link.click()
    setTimeout(()=>URL.revokeObjectURL(url),30000)
  }catch{ElMessage.error('附件读取失败，请刷新后重试')}
  finally{fetching.value=false}
}
</script>

<style scoped>
.metadata,.files,.file{display:flex;flex-wrap:wrap;align-items:center;gap:10px}
.metadata{margin-bottom:18px;font-size:14px;color:#475569}
.metadata .el-button{margin-left:auto}
.notice,.attachments p,small{font-size:13px;color:#64748b;line-height:1.7;overflow-wrap:anywhere}
.notice{margin:12px 0}.batch-record small{display:block;font-size:11px}
.attachments{margin:20px 0;padding-top:12px;border-top:1px solid #e2e8f0}
.attachments h4{margin:0 0 10px;font-size:15px}
.attachments p{white-space:pre-wrap;margin:8px 0}
.file{max-width:100%;background:#eff6ff;padding:6px 10px;border-radius:7px}
.file :deep(.el-button){white-space:normal;word-break:break-all;text-align:left}
</style>
