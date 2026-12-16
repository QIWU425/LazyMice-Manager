<template>
  <div>
    <el-button size="small" @click="open">表格原始记录</el-button>
    <el-dialog v-model="opened" title="本地导入原始记录" width="min(850px, 96vw)">
      <el-select v-if="!mouseId" v-model="strain" placeholder="选择品系" @change="page=1;load()"><el-option v-for="s in strains" :key="s" :value="s" :label="s" /></el-select>
      <div v-loading="busy" style="max-height:60vh;overflow:auto">
        <article v-for="item in items" :key="item.id" class="source-row">
          <strong>{{ item.payload.file || item.category }} · {{ item.payload.sheet || '' }} {{ item.payload.row ? '第'+item.payload.row+'行' : '' }}</strong>
          <pre v-if="item.payload.notes">{{ item.payload.notes }}</pre>
          <div v-for="(value,key) in item.payload.original" :key="key"><b>{{ key }}：</b>{{ value }}</div>
          <div v-for="(value,key) in item.payload.values" :key="key"><b>{{ item.payload.labels?.[key] || '列 '+(Number(key)+1) }}：</b>{{ value }}</div>
          <div v-for="(value,index) in item.payload.comments" :key="index">批注：{{ value }}</div>
        </article>
      </div>
      <el-pagination v-model:current-page="page" :page-size="20" :total="total" layout="total, prev, pager, next" @current-change="load" />
    </el-dialog>
  </div>
</template>
<script setup>
import {ref} from 'vue'
import {ElMessage} from 'element-plus'
import {qiwulabApi} from '@/api'
const props=defineProps({mouseId:Number,strains:{type:Array,default:()=>[]}})
const opened=ref(false),strain=ref(''),page=ref(1),total=ref(0),items=ref([]),busy=ref(false)
async function open(){strain.value=props.strains[0]||'';page.value=1;opened.value=true;await load()}
async function load(){busy.value=true;try{const r=await qiwulabApi.sourceRecords({strain:props.mouseId?'':strain.value,mouse_id:props.mouseId,page:page.value,page_size:20});items.value=r.items;total.value=r.total}catch{ElMessage.error('原始记录加载失败')}finally{busy.value=false}}
</script>
<style scoped>.source-row{font-size:13px;line-height:1.7;padding:16px 0;border-bottom:1px solid #ddd;overflow-wrap:anywhere}.source-row pre{white-space:pre-wrap}</style>
