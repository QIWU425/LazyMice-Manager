<template>
  <g :stroke="shape.color" :stroke-width="shape.width" fill="none" stroke-linecap="round" stroke-linejoin="round">
    <template v-if="['line','hline','arrow'].includes(shape.kind)">
      <defs v-if="shape.kind==='arrow'"><marker :id="markerId" markerWidth="10" markerHeight="10" refX="9" refY="5" orient="auto"><path d="M1,1 L9,5 L1,9" :stroke="shape.color" stroke-width="1.5" fill="none"/></marker></defs>
      <line :x1="x" :y1="y" :x2="x2" :y2="shape.kind==='hline'?y:y2" :marker-end="shape.kind==='arrow'?`url(#${markerId})`:undefined"/>
    </template>
    <rect v-else-if="shape.kind==='rect'" :x="Math.min(x,x2)" :y="Math.min(y,y2)" :width="Math.abs(x2-x)" :height="Math.abs(y2-y)"/>
    <ellipse v-else-if="shape.kind==='ellipse'" :cx="(x+x2)/2" :cy="(y+y2)/2" :rx="Math.abs(x2-x)/2" :ry="Math.abs(y2-y)/2"/>
    <polyline v-else-if="shape.kind==='freehand'" :points="shape.points.map(p=>`${p.x*1000},${p.y*height}`).join(' ')"/>
    <text v-else-if="shape.kind==='text'" :x="x" :y="y" :fill="shape.color" stroke="none" :font-size="shape.font_size" font-family="Arial, sans-serif" dominant-baseline="hanging" xml:space="preserve">{{ shape.text }}</text>
  </g>
</template>

<script setup>
import { computed } from 'vue'
const props=defineProps({shape:{type:Object,required:true},height:{type:Number,required:true},prefix:{type:String,required:true}})
const x=computed(()=>props.shape.x*1000), y=computed(()=>props.shape.y*props.height)
const x2=computed(()=>props.shape.x2*1000), y2=computed(()=>props.shape.y2*props.height)
const markerId=computed(()=>`${props.prefix}-${props.shape.id}`)
</script>
