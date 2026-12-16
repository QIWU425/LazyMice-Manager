<template>
  <el-dialog v-model="open" title="登记新生整窝" width="min(580px, 96vw)" destroy-on-close
    :close-on-click-modal="!saving" :close-on-press-escape="!saving" :show-close="!saving">
    <el-form v-if="draft" label-position="top" :disabled="saving">
      <LitterBirthFields :draft="draft" :cages="cages" />
    </el-form>
    <el-empty v-if="!cages.length" description="暂时没有可登记的繁殖笼" :image-size="56" />
    <template #footer>
      <el-button :disabled="saving" @click="open=false">取消</el-button>
      <el-button type="primary" :loading="saving" :disabled="!cage || !draft?.birth_date || draft.loading" @click="save">保存生鼠记录</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { qiwulabApi } from '@/api'
import { litterBirthDraft, litterBirthPayload } from '@/utils/litterBirth'
import LitterBirthFields from '@/components/LitterBirthFields.vue'

const open = defineModel({type:Boolean})
const props = defineProps({cages:{type:Array,required:true}, initialCageId:{type:Number,default:null}})
const emit = defineEmits(['saved'])
const draft = ref(null), saving = ref(false)
const cage = computed(()=>props.cages.find(c=>c.id===draft.value?.cage_id))

watch(open, value=>{
  if (value) {
    const date = new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Shanghai'}).format(new Date())
    draft.value = litterBirthDraft(props.initialCageId,date)
  }
})

async function save() {
  if (saving.value || !cage.value || draft.value.loading) return
  saving.value = true
  try {
    await qiwulabApi.litter({...litterBirthPayload(draft.value),strain:cage.value.strain})
    open.value = false
    emit('saved')
    window.dispatchEvent(new Event('work-plan-updated'))
    ElMessage.success('生鼠记录已保存')
  } catch (e) {
    const detail = e.response?.data?.detail
    ElMessage.error(typeof detail === 'string' ? detail : '保存失败，请核对出生日期和数量')
  } finally {
    saving.value = false
  }
}
</script>
