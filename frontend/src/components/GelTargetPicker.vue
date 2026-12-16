<template>
  <div class="target-picker">
    <div class="picker-head">
      <strong>检测项</strong><span>已选 {{ group.checked.length }} 项</span>
      <button v-if="available.length>1 && choices.length<=20" @click="emit('add',available)">全选</button>
      <button @click="toggleCustom" :aria-expanded="adding"><Plus :size="13"/>自定义</button>
    </div>
    <div v-if="choices.length" class="choices" role="group" :aria-label="group.strain+' 检测项'">
      <label v-for="name in choices" :key="name" :class="{chosen:group.checked.includes(name)}">
        <input type="checkbox" :checked="group.checked.includes(name)" :aria-label="group.strain+' 检测 '+name"
          @change="toggle($event,name)"/>
        <span>{{name}}</span>
      </label>
    </div>
    <form v-if="adding||!choices.length" class="custom" @submit.prevent="addCustom">
      <input ref="field" v-model="value" maxlength="64" aria-label="自定义检测项名称" placeholder="输入检测基因名称"
        @keydown.esc.prevent="adding=false;value=''" @input="error=''"/>
      <button type="submit" :disabled="!value.trim()">添加并勾选</button>
    </form>
    <p v-if="error" role="alert">{{error}}</p>
  </div>
</template>

<script setup>
import {ref,watch,computed,nextTick} from 'vue'
import {Plus} from 'lucide-vue-next'
import {targetError} from '@/utils/gelTargets'
const props=defineProps({group:{type:Object,required:true}})
const emit=defineEmits(['add','remove'])
const adding=ref(false),value=ref(''),field=ref(),error=ref('')
// A custom name remains available to recheck on this page after removing it.
const choices=ref([])
watch(()=>props.group.choices,names=>{
  choices.value=[...new Set([...choices.value,...names])]
},{immediate:true})
const available=computed(()=>choices.value.filter(n=>!props.group.checked.includes(n)))
function toggle(e,name){
  // Keep the native control in sync while removal of an assigned slice is pending.
  const checked=props.group.checked.includes(name)
  e.target.checked=checked
  if(checked)emit('remove',name)
  else emit('add',[name])
}
function toggleCustom(){
  adding.value=!adding.value
  error.value=''
  nextTick(()=>field.value?.focus())
}
function addCustom(){
  const name=value.value.trim()
  error.value=targetError(name)
  if(error.value)return
  if(props.group.checked.includes(name)){error.value='这个检测项已勾选';return}
  emit('add',[name])
  value.value=''
  adding.value=false
}
</script>

<style scoped>
.target-picker{margin-top:12px;font-size:12px}
.picker-head,.picker-head button,.choices,.choices label,.custom{display:flex;align-items:center}
.picker-head{gap:6px;flex-wrap:wrap;line-height:1.5}
.picker-head strong{font-size:12px;color:#324662}
.picker-head span{color:#708299;font-size:11px;margin-right:auto}
.picker-head button,.custom button{font-size:12px;border:0;background:none;color:#2463c7;cursor:pointer;white-space:nowrap}
.picker-head button{gap:2px;padding:3px 0 3px 4px}
.picker-head button:hover{color:#1849aa}
.choices{flex-wrap:wrap;gap:6px;margin-top:6px}
.choices label{max-width:100%;background:#fff;border:1px solid #d6e0ed;gap:6px;padding:6px 9px;border-radius:7px;
  color:#435574;cursor:pointer;line-height:1.3;user-select:none;font-weight:550}
.choices span{overflow-wrap:anywhere}
.choices label:hover{border-color:#779cdd}
.choices label.chosen{color:#174fb6;background:#eaf2ff;border-color:#a2c2fa}
.choices input{accent-color:#2362d5;width:14px;height:14px;flex:none;margin:0;cursor:pointer}
.custom{gap:6px;margin-top:8px}
.custom input{border:1px solid #bccce2;background:white;color:#273e5d;flex:1;min-width:0;padding:7px 8px;font:inherit;border-radius:6px}
.custom button{background:#2563dc;color:white;border-radius:6px;padding:8px}
.custom button:disabled{opacity:.5}
p{color:#ad4517;font-size:12px;margin:4px 0 0}
</style>
