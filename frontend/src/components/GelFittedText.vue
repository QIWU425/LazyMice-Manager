<template>
  <svg :viewBox="box" preserveAspectRatio="xMidYMid meet" :aria-label="value" role="img">
    <text ref="text" x="0" y="0" fill="currentColor" xml:space="preserve">{{value}}</text>
  </svg>
</template>

<script setup>
import {onMounted,ref,watch} from 'vue'
const props=defineProps({value:{type:String,required:true}})
const text=ref(null),box=ref('0 -16 16 22')
// Measure the actual glyph outlines once per value. The viewBox then scales
// both axes uniformly during resize, zoom and drag, without a font-size floor.
function measure(){
  if(!text.value||!props.value)return
  const {x,y,width,height}=text.value.getBBox()
  const h=Math.max(23,height+4)
  const inset=Math.max(3,width*.06)
  if(width>0)box.value=[x-inset,y+(height-h)/2,width+2*inset,h].join(' ')
}
onMounted(measure)
watch(()=>props.value,measure,{flush:'post'})
</script>

<style scoped>
svg{display:block;width:100%;height:100%;overflow:hidden;pointer-events:none}
text{font:700 16px "Segoe UI","Microsoft YaHei",sans-serif;white-space:pre;text-rendering:geometricPrecision}
</style>
