<template>
  <section class="lab-panel boards">
    <div class="board-header">
      <h2 class="lab-title"><PanelsTopLeft :size="20"/>鼠尾鉴定画板</h2>
      <el-button type="primary" @click="router.push('/mice')"><Plus :size="16"/>从小鼠列表选鼠</el-button>
      <el-button text :loading="loading" @click="load">刷新</el-button>
    </div>
    <p v-if="error" role="alert">{{error}}</p>
    <p v-else-if="!rows.length && !loading" class="lab-muted">勾选小鼠后点击「鼠尾鉴定」，在画板整理胶图、调整泳道和录入结果。草稿会保存在这里。</p>
    <template v-if="rows.length">
      <div class="filters">
        <el-radio-group v-model="filter" size="small" aria-label="画板状态">
          <el-radio-button value="all">全部 {{rows.length}}</el-radio-button>
          <el-radio-button value="draft">草稿 {{draftCount}}</el-radio-button>
          <el-radio-button value="done">已归档 {{rows.length-draftCount}}</el-radio-button>
        </el-radio-group>
        <el-input v-model="search" size="small" clearable placeholder="搜索名称、品系或负责人" aria-label="搜索画板"/>
      </div>
      <div class="history">
        <button v-for="b in visible" :key="b.id" @click="router.push('/genotypes/board/'+b.id)">
          <span class="state" :class="{done:b.archived}">{{ b.archived ? '已归档' : '继续编辑' }}</span>
          <strong :title="b.title">{{b.title}}</strong>
          <span :title="b.strains.join('、')">{{b.strains.join('、')}} · {{b.sample_count}} 只 · {{b.source_count}} 张原图 · {{b.owner}}</span>
        </button>
        <p v-if="!visible.length" class="lab-muted">暂无符合条件的画板</p>
      </div>
    </template>
  </section>
</template>

<script setup>
import {ref,computed,onMounted} from 'vue'
import {PanelsTopLeft,Plus} from 'lucide-vue-next'
import {useRouter} from 'vue-router'
import {qiwulabApi} from '@/api'
const router=useRouter(),rows=ref([]),error=ref(''),loading=ref(false)
const filter=ref('all'),search=ref('')
const draftCount=computed(()=>rows.value.filter(b=>!b.archived).length)
const visible=computed(()=>{
  const term=search.value.trim().toLowerCase()
  return rows.value.filter(b=>(filter.value==='all'||b.archived===(filter.value==='done'))&&
    [b.title,b.owner,...b.strains].some(s=>s.toLowerCase().includes(term)))
})
async function load(){
  loading.value=true
  try{rows.value=await qiwulabApi.gelBoards();error.value=''}
  catch{error.value='画板列表加载失败，请重试'}
  finally{loading.value=false}
}
onMounted(load)
</script>

<style scoped>
.board-header,.lab-title,.filters{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.board-header .lab-title{margin:0 auto 0 0;gap:7px;color:#142c48}
.board-header .el-button+.el-button{margin-left:0}
.boards p{margin:12px 0 0;font-size:13px;line-height:1.7}
.boards [role=alert]{color:#b91c1c}
.filters{margin:16px 0 12px}
.filters .el-input{width:min(255px,100%)}
.history{display:grid;gap:10px;grid-template-columns:repeat(auto-fill,minmax(min(270px,100%),1fr));max-height:255px;overflow-y:auto}
.history button{display:grid;grid-template-columns:auto minmax(0,1fr);gap:8px;align-items:center;text-align:left;padding:13px;border-radius:9px;border:1px solid #dbe3ef;background:#f8fafc;cursor:pointer;color:#203049}
.history button:hover{border-color:#60a5fa;background:#eff6ff}
.history strong,.history button span:last-child{white-space:nowrap;text-overflow:ellipsis;overflow:hidden}
.history button span:last-child{grid-column:1/-1;font-size:12px;color:#64748b}
.state{font-size:11px;color:#1d4ed8;background:#dbeafe;padding:3px 6px;border-radius:5px}
.done{color:#047857;background:#d1fae5}
</style>
