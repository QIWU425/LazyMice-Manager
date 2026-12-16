<template>
  <canvas ref="surface" :aria-label="label" role="img"></canvas>
</template>
<script setup>
import {ref, shallowRef, watch, watchEffect} from 'vue'
import {ElMessage} from 'element-plus'
import {renderSlice} from '@/utils/gelImage'
const props=defineProps({image:Object,piece:Object,label:String,hideMarks:Boolean,detailed:Boolean})
const surface=ref(),bitmap=shallowRef()
watch(()=>props.detailed&&props.image?.blob,async(blob,_,onCleanup)=>{
  if(!blob)return
  let disposed=false
  onCleanup(()=>{
    disposed=true
    bitmap.value?.close()
    bitmap.value=null
  })
  try{
    const image=await createImageBitmap(blob)
    if(disposed)image.close()
    else bitmap.value=image
  }catch{
    if(!disposed)ElMessage.warning('原图细节暂时无法加载，当前显示缩略图')
  }
},{immediate:true})
watchEffect(onCleanup=>{
  if(!surface.value||!props.image)return
  // Render a light preview while turning, then take the crop from the original.
  renderSlice(props.image.preview,props.piece,surface.value,!props.hideMarks)
  const img=bitmap.value
  if(!img)return
  const timer=setTimeout(()=>renderSlice(img,props.piece,surface.value,!props.hideMarks,true),90)
  onCleanup(()=>clearTimeout(timer))
},{flush:'post'})
</script>
