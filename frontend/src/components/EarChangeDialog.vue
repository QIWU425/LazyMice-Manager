<template>
  <el-dialog v-model="visible" :title="review ? '核对耳标变更' : '更换耳标'" class="ear-change-dialog"
    append-to-body destroy-on-close align-center width="min(540px, 94vw)"
    :close-on-click-modal="false" :close-on-press-escape="!saving" :show-close="!saving">
    <div v-if="target" class="ear-body">
      <div class="ear-head">
        <div>
          <span>{{ target.strain }} · {{ target.room || target.cage_room || '房间未记' }} · {{ target.cage_code || '未入笼' }}</span>
          <strong>{{ archiveName(target) }}</strong>
        </div>
        <el-tag v-if="target.identity_pending" type="warning" effect="plain">身份待确认</el-tag>
      </div>

      <el-alert v-if="error" :title="error" type="error" :closable="false" show-icon />
      <section v-if="review" class="review" aria-live="polite">
        <div class="change-line">
          <b>{{ submitted.old_code }}</b>
          <span v-if="submitted.new_code">{{ pending ? '候选号' : '→' }}</span>
          <b v-if="submitted.new_code">{{ submitted.new_code }}</b>
        </div>
        <div>{{ submitted.reason }} · {{ submitted.on_date }}</div>
        <p v-if="submitted.note">{{ submitted.note }}</p>
        <p>{{ explanation }}</p>
        <p v-if="review.box_room">耳标盒所在房间 · {{ review.box_room }}</p>
        <p v-if="review.draft_count">将同步 {{ review.draft_count }} 份鉴定草稿，保留原样本顺序和已填结果。</p>
        <el-alert v-for="warning in review.warnings" :key="warning" type="warning" :closable="false"
          :title="warning" show-icon />
      </section>

      <el-form v-else label-position="top" class="ear-form" :disabled="busy" @submit.prevent="preview">
        <el-form-item label="登记原因">
          <el-radio-group v-model="form.reason" class="reasons" @change="reasonChanged">
            <el-radio-button v-for="reason in reasons" :key="reason" :value="reason">{{ reason }}</el-radio-button>
          </el-radio-group>
        </el-form-item>
        <p v-if="pendingInfo" class="prior">待核实的候选号 · {{ pendingInfo.new_code || '未填写' }} · {{ pendingInfo.on_date }}</p>
        <div class="ear-fields">
          <el-form-item v-if="!restore" :label="pending ? '候选耳标（可留空）' : correction ? '正确耳标' : '新耳标'">
            <el-input v-model.trim="form.new_code" maxlength="64" placeholder="字母区分大小写" clearable
              @input="form.release_old=false; error=''" />
          </el-form-item>
          <el-form-item label="实际日期">
            <el-date-picker v-model="form.on_date" type="date" :clearable="false" value-format="YYYY-MM-DD"
              :disabled-date="invalidDay" style="width:100%" />
          </el-form-item>
        </div>
        <div class="guide" :class="{ caution: correction || pending }">
          <el-checkbox v-if="canRelease" v-model="form.release_old" @change="error=''">
            核实无其他占用后，释放错号 {{ target.mouse_code }}
          </el-checkbox>
          <div>{{ explanation }}</div>
        </div>
        <el-form-item :label="form.reason === '其他换标' ? '换标原因（必填）' : '备注（可选）'">
          <el-input v-model="form.note" type="textarea" :rows="2" maxlength="500" show-word-limit
            placeholder="可记录现场情况或核对依据" />
        </el-form-item>
      </el-form>

      <details v-if="events.length && !review" class="past">
        <summary>耳标记录（{{ events.length }}）</summary>
        <div v-for="item in events" :key="item.recorded_at" class="past-event">
          <strong>{{ item.old_code }}{{ item.new_code ? (item.reason === '身份待确认' ? ' · 候选 ' : ' → ') + item.new_code : '' }}</strong>
          <span>{{ item.on_date }} · {{ item.reason }} · {{ item.operator }}{{ item.released ? ' · 错号已释放' : '' }}</span>
          <p v-if="item.note">{{ item.note }}</p>
        </div>
      </details>
    </div>
    <template #footer>
      <el-button v-if="review" :disabled="saving" @click="back">返回修改</el-button>
      <el-button v-else :disabled="saving" @click="visible=false">取消</el-button>
      <el-button v-if="review" :type="submitted.release_old ? 'danger' : 'primary'" :loading="saving" @click="save">
        {{ submitted.release_old ? '确认纠错并释放' : pending ? '确认标记待核实' : restore ? '确认沿用原号' : correction ? '确认纠错' : '确认更换' }}
      </el-button>
      <el-button v-else type="primary" :loading="busy" @click="preview">核对变更</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { qiwulabApi } from '@/api'
import { apiErrorMessage } from '@/utils/apiError'
import { archiveName, earChangeRequest, earChangeError, sameEarNumber } from '@/utils/earChange'

const visible = defineModel({ type: Boolean, default: false })
const props = defineProps({ mouse: Object })
const emit = defineEmits(['saved'])
const target = ref(null)
const form = reactive({ reason:'', new_code:'', on_date:'', note:'', release_old:false })
const review = ref(null), submitted = ref(null), error = ref(''), events = ref([]), pendingInfo = ref(null)
const busy = ref(false), saving = ref(false)
const correction = computed(() => form.reason === '原始录入错误')
const pending = computed(() => form.reason === '身份待确认')
const restore = computed(() => form.reason === '确认原耳标')
const reasons = computed(() => {
  if (['死亡','下落不明','淘汰'].includes(target.value?.status)) return ['原始录入错误']
  return ['耳标脱落', '耳标损坏', '原始录入错误', target.value?.identity_pending ? '确认原耳标' : '身份待确认', '其他换标']
})
const canRelease = computed(() => correction.value && /^[A-Za-z]{1,8}\s*\d+$/.test(target.value?.mouse_code)
  && !sameEarNumber(form.new_code, target.value.mouse_code))
const explanation = computed(() => {
  if (pending.value) return '身份不确定时保留原档案。候选号将暂时占用，不关联鉴定结果，待核实后再确认。'
  if (restore.value) return '确认仍使用原号，解除待确认标记和候选号占用。'
  if (correction.value) {
    if (form.release_old) return '错号只留纠错记录，释放后其他小鼠可以使用。请确认从未实际使用过这个耳标。'
    return '错号仅留纠错记录，不列入曾用名。默认保留占用，补零更正不会释放号码。'
  }
  return '旧耳标将作为曾用名保留，可用新旧号码搜索。同一只小鼠的鉴定结果、笼位和窝次保持关联。'
})
const shanghai = new Intl.DateTimeFormat('sv-SE', { timeZone:'Asia/Shanghai' })
const today = () => shanghai.format(new Date())
function invalidDay(date) {
  const value = [date.getFullYear(), date.getMonth()+1, date.getDate()].map(v => String(v).padStart(2, '0')).join('-')
  return value > today() || Boolean(target.value?.dob && value < target.value.dob)
}
function reasonChanged() {
  form.release_old = false
  if (restore.value) form.new_code = ''
  error.value = ''
}
let seq = 0
watch([visible, () => props.mouse?.id], async ([open, id]) => {
  const current = ++seq
  busy.value = false
  if (!open || !id) return
  target.value = { ...props.mouse }
  review.value = submitted.value = pendingInfo.value = null
  events.value = []
  error.value = ''
  Object.assign(form, { reason:reasons.value[0], new_code:'', on_date:today(), note:'', release_old:false })
  busy.value = true
  try {
    const result = await qiwulabApi.earHistory(id)
    if (current !== seq) return
    events.value = [...result.events].reverse()
    pendingInfo.value = result.pending
    target.value.identity_pending = Boolean(result.pending)
    form.new_code = result.pending?.new_code || ''
  } catch (err) {
    if (current === seq) error.value = apiErrorMessage(err, '读取耳标历史失败，请重新打开档案')
  } finally {
    if (current === seq) busy.value = false
  }
}, { immediate:true })

function back() {
  review.value = submitted.value = null
  error.value = ''
}

async function preview() {
  if (busy.value || saving.value || review.value || !target.value) return
  const body = earChangeRequest(target.value, form)
  error.value = earChangeError(body)
  if (error.value) return
  busy.value = true
  const current = seq
  try {
    const result = await qiwulabApi.previewEarChange(target.value.id, body)
    if (current !== seq) return
    submitted.value = body
    review.value = result
  } catch (err) {
    if (current === seq) error.value = apiErrorMessage(err, '核对失败，请稍后重试')
  } finally {
    if (current === seq) busy.value = false
  }
}

async function save() {
  if (saving.value || !review.value) return
  saving.value = true
  const current = seq
  try {
    const result = await qiwulabApi.confirmEarChange(target.value.id, {
      ...submitted.value, inspection_id: review.value.inspection_id,
    })
    if (current === seq) visible.value = false
    emit('saved', result)
    window.dispatchEvent(new Event('work-plan-updated'))
    window.dispatchEvent(new Event('breeding-state-updated'))
    ElMessage.success(result.mouse.identity_pending ? '已标记身份待确认' : '耳标记录已保存')
  } catch (err) {
    if (current !== seq) return
    back()
    error.value = apiErrorMessage(err, '未能确认保存结果，请重新打开档案核对')
  } finally {
    saving.value = false
  }
}
</script>

<style scoped>
.ear-body { display:grid; min-width:0; gap:14px; max-height:calc(100dvh - 176px); overflow:auto; overflow-wrap:anywhere; color:#344358; }
.ear-head { display:flex; justify-content:space-between; align-items:center; gap:12px; min-width:0; border-bottom:1px solid #e3e9f0; padding-bottom:12px; }
.ear-head span, .past-event span { color:#66758a; font-size:13px; }
.ear-head strong { display:block; margin-top:4px; color:#172d46; font-size:18px; }
.ear-fields { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:12px; }
.ear-form :deep(.el-form-item) { margin-bottom:14px; min-width:0; }
.ear-form > :deep(.el-form-item:last-child) { margin-bottom:0; }
.reasons { display:flex; flex-wrap:wrap; gap:6px; }
.reasons :deep(.el-radio-button__inner) { border:1px solid var(--el-border-color); border-radius:7px; padding:8px 10px; box-shadow:none; }
.reasons :deep(.is-active .el-radio-button__inner) { background:var(--el-color-primary-light-9); color:var(--el-color-primary); border-color:var(--el-color-primary); }
.guide { font-size:13px; line-height:1.65; background:#f1f6fc; color:#455f7b; border-radius:8px; padding:10px 12px; margin-bottom:14px; }
.guide.caution { background:#fff7e8; color:#805313; }
.guide :deep(.el-checkbox) { height:auto; white-space:normal; margin-bottom:6px; }
.guide :deep(.el-checkbox__label) { line-height:1.5; overflow-wrap:anywhere; }
.review,.past-event { display:grid; gap:9px; line-height:1.65; }
.review p,.past-event p { margin:0; white-space:pre-wrap; }
.change-line { color:#245e9b; background:#f2f7fd; padding:12px 14px; border-radius:8px; display:flex; align-items:center; gap:12px; font-size:17px; }
.change-line span { flex-shrink:0; font-size:14px; }
.prior { margin:0 0 12px; color:#945b08; }
.past summary { cursor:pointer; color:#416080; }
.past-event { padding:10px 0; border-bottom:1px solid #ecf0f5; gap:2px; }
@media(max-width:480px) {
  .ear-fields { grid-template-columns:1fr; gap:0; }
  .ear-head strong { font-size:16px; }
}
</style>
