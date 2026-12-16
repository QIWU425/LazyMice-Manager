<template>
  <div :id="listId" class="mouse-code-list" :class="{ expanded }">
    <span v-for="n in blockCount" :key="n" v-memo="[codes]" class="code-block" :class="{ extra: n > 1 }">
      <button
        v-for="(code, i) in block(n)"
        :key="i"
        type="button"
        class="code"
        title="点击查看小鼠完整档案与系谱"
        @click="emit('open', code)"
      >{{ code }}</button>
    </span>
  </div>
  <el-button
    v-if="codes.length > previewSize"
    link type="primary" size="small"
    :aria-expanded="expanded" :aria-controls="listId"
    @click="expanded = !expanded"
  >
    {{ expanded ? '收起' : '展开其余 ' + (codes.length - previewSize) + ' 只' }}
  </el-button>
</template>

<script setup>
import { ref, watch } from 'vue'

const props = defineProps({ codes: { type: Array, required: true }, listId: String })
const emit = defineEmits(['open'])
const previewSize = 8
const blockSize = 80
const blockCount = ref(1)
const expanded = ref(false)

function block(n) {
  if (n === 1) return props.codes.slice(0, previewSize)
  const start = previewSize + (n - 2) * blockSize
  return props.codes.slice(start, start + blockSize)
}

watch(() => props.codes, () => {
  expanded.value = false
  blockCount.value = 1
})

// Render one screen immediately and append the rest without blocking the table.
// Retain completed blocks for repeated toggles, selection and copying.
watch(expanded, (open, _, onCleanup) => {
  if (!open) return
  let frame
  const total = 1 + Math.ceil((props.codes.length - previewSize) / blockSize)
  function append() {
    if (blockCount.value < total) blockCount.value++
    if (blockCount.value < total) frame = requestAnimationFrame(append)
  }
  append()
  onCleanup(() => cancelAnimationFrame(frame))
})
</script>

<style scoped>
.mouse-code-list { display: flex; flex-wrap: wrap; gap: 4px; max-height: 180px; overflow-y: auto; }
.code-block { display: contents; }
.mouse-code-list:not(.expanded) .extra { display: none; }
.code {
  cursor: pointer;
  user-select: text;
  color: #1d4ed8;
  font: 700 12px/1.45 ui-monospace, monospace;
  padding: 2px 8px;
  background: #eff6ff;
  border: 1px solid #bfdbfe;
  border-radius: 4px;
}
.code:hover { background: #dbeafe; }
.code:focus-visible { outline: 2px solid #2563eb; outline-offset: -2px; }
@media (prefers-reduced-motion: no-preference) {
  .mouse-code-list.expanded { animation: reveal .12s ease-out; }
}
@keyframes reveal { from { opacity: .65; transform: translateY(-2px); } to { opacity: 1; transform: none; } }
</style>
