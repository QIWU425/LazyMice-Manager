// Shared palette for treatment status tags and coloured notes.
export const STATUS_KINDS = ['剪尾', '分笼', '离乳', '交配', '待用', 'HFD', 'HCD', 'PL+HFD', '停用高脂', '胆固醇饮食', 'BMT', '转移', '保种', '带出', '安乐死', '死亡']
export const FATE_KINDS = ['安乐死', '带出', '死亡']
// Special diets are the most important information, so they render as solid tags.
export const DIET_KINDS = ['HFD', 'HCD', 'PL+HFD', '胆固醇饮食']
const STATUS_COLORS = {
  剪尾: '#2563eb', 分笼: '#6d49c7', 离乳: '#0891b2', 交配: '#db2777', 待用: '#16a34a', HFD: '#ea580c', HCD: '#c2410c',
  'PL+HFD': '#ea580c', 停用高脂: '#0f766e', 胆固醇饮食: '#b45309', BMT: '#7c3aed', 转移: '#4f46e5', 带出: '#475569', 安乐死: '#dc2626', 死亡: '#7f1d1d', 保种: '#059669',
}

export function statusColor(kind) {
  return Object.hasOwn(STATUS_COLORS, kind) ? STATUS_COLORS[kind] : '#64748b'
}

export function statusTagStyle(kind) {
  const color = statusColor(kind)
  return DIET_KINDS.includes(kind)
    ? { background: color, color: '#fff', borderColor: color }
    : { background: `${color}14`, color, borderColor: `${color}55` }
}

export const NOTE_COLORS = [
  { value: '', label: '普通', color: '#94a3b8' },
  { value: 'red', label: '重要', color: '#dc2626' },
  { value: 'orange', label: '提醒', color: '#ea580c' },
  { value: 'green', label: '已完成', color: '#16a34a' },
  { value: 'blue', label: '信息', color: '#2563eb' },
  { value: 'purple', label: '实验', color: '#7c3aed' },
]

export function noteColor(value) {
  if (/^#[0-9a-f]{6}$/i.test(value || '')) return value
  return (NOTE_COLORS.find(c => c.value === (value || '')) || NOTE_COLORS[0]).color
}
