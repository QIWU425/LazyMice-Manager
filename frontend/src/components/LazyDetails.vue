<template>
  <details ref="panel" :open="initialOpen" :class="{ 'panel-details': panelStyle }" @toggle="onToggle">
    <summary @click="mounted = true"><slot name="summary" /></summary>
    <div v-if="mounted" class="details-body"><slot /></div>
  </details>
</template>

<script setup>
import { ref } from 'vue'

const props = defineProps({ initialOpen: Boolean, panelStyle: Boolean })
const panel = ref(null)
// Native disclosure changes layout once. Keep the expensive slot after its first visit.
const mounted = ref(props.initialOpen)
function onToggle(event) {
  if (event.currentTarget.open) mounted.value = true
}
function expand() {
  mounted.value = true
  panel.value.open = true
}
defineExpose({ expand })
</script>

<style scoped>
summary { cursor: pointer; }
summary:focus-visible { outline: 2px solid #2563eb; outline-offset: 2px; border-radius: 4px; }
.panel-details > summary {
  display: flex;
  align-items: center;
  justify-content: space-between;
  min-height: 32px;
  list-style: none;
  color: #1e293b;
  font-size: 14px;
  font-weight: 600;
}
.panel-details > summary::-webkit-details-marker { display: none; }
.panel-details > summary::after {
  content: '';
  width: 7px;
  height: 7px;
  margin-right: 8px;
  border: solid #64748b;
  border-width: 1.5px 1.5px 0 0;
  transform: rotate(45deg);
}
.panel-details[open] > summary::after { transform: rotate(135deg); }
.panel-details > .details-body { padding-top: 8px; }
@media (prefers-reduced-motion: no-preference) {
  .panel-details > summary::after { transition: transform .14s ease-out; }
  details[open] > .details-body { animation: reveal .14s ease-out; }
}
@keyframes reveal { from { opacity: .45; transform: translateY(-3px); } to { opacity: 1; transform: none; } }
</style>
