<template>
  <input :value="typing ?? value" @input="typing=$event.target.value"
    @change="commit" @blur="typing=null" @keydown.enter="onEnter"/>
</template>
<script setup>
import {ref} from 'vue'
// A ResizeObserver or a background save can repaint the editor mid-keystroke.
// Keep the in-progress string local until the native change event, so a partial
// count such as the first '1' in '12' never drops existing lanes.
defineProps({value:[Number,String]})
const emit=defineEmits(['change'])
const typing=ref(null)
function commit(e){
  emit('change',e)
  typing.value=null
}
function onEnter(e){
  if(e.isComposing||e.target.type!=='number')return
  e.preventDefault()
  e.target.blur()
}
</script>
