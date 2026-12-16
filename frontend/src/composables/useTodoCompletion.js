import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { todosApi } from '@/api'

// Selection is deliberately local. Only the separate completion button saves it.
export function useTodoCompletion(todos, reload) {
  const selectedTodoIds = ref([])
  const completingTodos = ref(false)
  const selectedTodoCount = computed(() => selectedTodoIds.value.length)

  watch(() => todos.value.map(todo => todo.id), ids => {
    selectedTodoIds.value = selectedTodoIds.value.filter(id => ids.includes(id))
  })

  function selectTodo(id, checked) {
    if (completingTodos.value) return
    selectedTodoIds.value = checked
      ? [...new Set([...selectedTodoIds.value, id])]
      : selectedTodoIds.value.filter(value => value !== id)
  }

  async function completeSelectedTodos() {
    if (completingTodos.value || !selectedTodoCount.value) return
    const ids = selectedTodoIds.value.filter(id => todos.value.some(todo => todo.id === id))
    if (!ids.length) return
    completingTodos.value = true
    let completed = 0
    try {
      for (const id of ids) {
        await todosApi.updateTodo(id, { status: 'completed' })
        selectedTodoIds.value = selectedTodoIds.value.filter(value => value !== id)
        completed += 1
      }
      ElMessage.success(`已确认完成 ${completed} 条待办`)
    } catch (error) {
      ElMessage.error(`已完成 ${completed} 条，其余未完成：${error.response?.data?.detail || '保存失败，请重试'}`)
    } finally {
      await reload()
      if (completed) window.dispatchEvent(new Event('todos-updated'))
      completingTodos.value = false
    }
  }

  return { selectedTodoIds, selectedTodoCount, completingTodos, selectTodo, completeSelectedTodos }
}
