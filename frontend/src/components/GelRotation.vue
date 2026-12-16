<template>
  <div class="turn" role="group" aria-label="旋转纠偏">
    <button class="drag" :class="{on:active}" :aria-pressed="active" title="按住图片，绕中心拖动" @click="emit('activate')">
      <RotateCw :size="15"/>拖动旋转
    </button>
    <div class="pair">
      <button aria-label="向左旋转 90 度" title="向左旋转 90°" @click="set(angle-90)"><RotateCcw :size="16"/>90°</button>
      <button aria-label="向右旋转 90 度" title="向右旋转 90°" @click="set(angle+90)"><RotateCw :size="16"/>90°</button>
    </div>
    <div class="fine">
      <button aria-label="逆时针微调 0.5 度" @click="set(angle-.5)">−0.5°</button>
      <input type="range" min="-15" max="15" step="0.1" aria-label="旋转微调" title="当前方向微调 ±15°，方向键每次 0.1°"
        :value="offset" :aria-valuetext="angle.toFixed(1)+'°'" @input="set(center+Number($event.target.value))"/>
      <button aria-label="顺时针微调 0.5 度" @click="set(angle+.5)">+0.5°</button>
    </div>
    <label class="number"><GelField type="number" step="0.1" aria-label="旋转角度" :value="angle.toFixed(1)"
      @change="inputAngle"/>°</label>
    <button :disabled="angle===0" @click="set(0)">归零</button>
    <label class="grid-toggle"><input type="checkbox" :checked="grid" @change="emit('update:grid',$event.target.checked)"/>参考网格</label>
  </div>
</template>
<script setup>
import {computed,ref,watch} from 'vue'
import {RotateCcw,RotateCw} from 'lucide-vue-next'
import {degrees} from '@/utils/gelGeometry'
import GelField from './GelField.vue'
const props=defineProps({angle:Number,active:Boolean,grid:Boolean})
const emit=defineEmits(['rotate','activate','update:grid'])
const center=ref(0)
const offset=computed(()=>degrees(props.angle-center.value))
watch(()=>props.angle,angle=>{
  if(Math.abs(offset.value)>15){
    const quarter=Math.round(angle/90)*90
    center.value=Math.abs(angle-quarter)<=15?quarter:angle
  }
},{immediate:true,flush:'sync'})
function set(value){
  if(Number.isFinite(value))emit('rotate',degrees(value))
}
function inputAngle(e){
  const value=e.target.valueAsNumber
  set(value)
  e.target.value=(Number.isFinite(value)?degrees(value):props.angle).toFixed(1)
}
</script>
<style scoped>
.turn,.pair,.fine,.turn button,.turn label{display:inline-flex;align-items:center;gap:6px}
.turn{flex-wrap:wrap;gap:8px;font-size:12px}
button{border:1px solid #354761;color:#e1eaf9;background:#1c2b40;height:30px;padding:0 8px;font:inherit;cursor:pointer;border-radius:6px}
button.on,button:hover:not(:disabled){color:#a5f3fc;background:#16435b;border-color:#26748d}
button:disabled{opacity:.5;cursor:default}
.pair{gap:0}
.pair button:first-child{border-radius:6px 0 0 6px}
.pair button+button{border-left:0;border-radius:0 6px 6px 0}
.fine{background:#101b2c;border-radius:6px}
.fine button{background:transparent;border-color:transparent;color:#a5e5fb}
.fine input{width:clamp(95px,10vw,190px);margin:0;accent-color:#22d3ee;cursor:ew-resize}
.number{border:1px solid #355478;color:#67e8f9;border-radius:6px;height:28px;background:#0d192c;padding:0 6px}
.number input{width:64px;min-width:0;padding:0;background:transparent;border:0;color:inherit;font:600 13px ui-monospace,monospace}
.grid-toggle{white-space:nowrap;cursor:pointer;color:#c6dae9}
.grid-toggle input{margin:0;accent-color:#22d3ee}
@media(max-width:800px){.turn{gap:6px}.fine input{width:105px}.turn button{padding:0 6px}}
</style>
