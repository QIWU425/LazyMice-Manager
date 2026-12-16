<template>
  <div class="ear-box">
    <div class="box-row">
      <span>{{ state.room }} · {{ active ? '当前盒 ' + range(active) : '未设置当前盒' }}</span>
      <el-button link type="primary" :aria-expanded="open" :disabled="busy" @click="open=!open">
        {{ open ? '收起' : active ? '切换或转移' : '设置耳标盒' }}
      </el-button>
    </div>
    <div v-if="open" class="box-editor">
      <div class="box-choices">
        <el-select v-model="choice" aria-label="选择耳标盒" :disabled="busy">
          <el-option label="添加新盒" value="new" />
          <el-option v-for="box in state.boxes" :key="box.first" :value="box.first"
            :label="range(box)+' · '+box.room+(box.active?'（当前盒）':'')" />
        </el-select>
        <el-input v-if="choice==='new'" v-model.trim="newFirst" :disabled="busy" :maxlength="7"
          inputmode="numeric" aria-label="新盒首号" placeholder="首号，如 201">
          <template #prepend>{{ prefix }}</template>
        </el-input>
        <el-button :disabled="!valid || first===active?.first || busy" :loading="saving"
          type="primary" plain @click="emit('assign',first)">{{ action }}</el-button>
      </div>
      <p v-if="choice==='new' && !valid" :class="{invalid:newFirst}">每盒 100 个，首号为 1、101、201、301 等。</p>
      <p v-else-if="transferring">{{ range(existing) }} 现属{{ existing.room }}，整盒转移后余号由{{ state.room }}使用。</p>
      <p v-else-if="valid">{{ prefix }}{{ first }}–{{ prefix }}{{ first+99 }}{{ first===active?.first?' 已是当前盒':' 将设为本房间的当前盒' }}</p>
      <p>换盒单独保存，取消清单不会撤销。已有清单和历史记录不变。</p>
    </div>
    <div v-if="otherBoxes.length" class="box-row box-second">
      <span>接用第二盒</span>
      <el-select :model-value="second" aria-label="接用第二盒" clearable :disabled="busy"
        placeholder="可选，仅本窝余号不足时接用" @update:model-value="emit('update:second',$event??null)">
        <el-option v-for="box in otherBoxes" :key="box.first" :value="box.first" :label="range(box)" />
      </el-select>
    </div>
  </div>
</template>

<script setup>
import {computed,ref} from 'vue'

const props=defineProps({
  prefix:{type:String,required:true},
  state:{type:Object,required:true},
  start:Number,second:Number,busy:Boolean,saving:Boolean,
})
const emit=defineEmits(['assign','update:second'])
const open=ref(false),choice=ref('new'),newFirst=ref('')
const range=box=>`${props.prefix}${box.first}–${props.prefix}${box.last}`
const active=computed(()=>props.state.boxes.find(box=>box.first===props.state.active_first && box.room===props.state.room))
const first=computed(()=>choice.value==='new'?Number(newFirst.value):choice.value)
const valid=computed(()=>/^[0-9]+$/.test(choice.value==='new'?newFirst.value:String(first.value)) &&
  first.value>=1 && first.value<=999901 && (first.value-1)%100===0)
const existing=computed(()=>props.state.boxes.find(box=>box.first===first.value))
const transferring=computed(()=>existing.value && existing.value.room!==props.state.room)
const action=computed(()=>transferring.value?'转入本房间':active.value?.first===first.value?'当前盒':'设为当前盒')
const otherBoxes=computed(()=>props.state.boxes.filter(box=>box.room===props.state.room &&
  (props.start ? props.start<box.first||props.start>box.last : box.first!==props.state.active_first)))
</script>

<style scoped>
.ear-box{margin:8px 0 10px;color:#475569;font-size:13px;line-height:1.6}
.box-row,.box-choices{display:flex;align-items:center;gap:8px}
.box-row{justify-content:space-between}
.box-row :deep(.el-button){margin-left:0}
.box-editor{margin:6px 0;padding:10px;background:#f8fafc;border:1px solid #e2e8f0;border-radius:6px}
.box-editor p{margin:5px 0 0;color:#64748b;font-size:12px}
.box-editor p.invalid{color:#b45309}
.box-choices{flex-wrap:wrap}
.box-choices .el-select{flex:1 1 165px}
.box-choices .el-input{flex:0 1 154px}
.box-choices :deep(.el-input-group__prepend){padding:0 10px}
.box-second{margin-top:6px}
.box-second .el-select{flex:1;min-width:0}
</style>
