import { defineStore } from 'pinia'
import { ref } from 'vue'

export const useWorkPlanStore=defineStore('work-plan',()=>{
  const open=ref(false),plan=ref(null),request=ref(null),buildingId=ref('housing')
  function add(context){request.value={...context,nonce:Date.now()};open.value=true}
  function reset(){open.value=false;plan.value=null;request.value=null;buildingId.value='housing'}
  return {open,plan,request,buildingId,add,reset}
})
