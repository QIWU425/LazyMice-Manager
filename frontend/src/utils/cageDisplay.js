/**
 * Unified cage type classification and color tokens shared across
 * Mouse List filtering, Housing Racks, and Work Plan selectors.
 *
 * Color spec:
 * - breeding (繁育笼): yellow
 * - male     (雄性笼): blue
 * - female   (雌性笼): pink
 * - mixed    (混合笼, non-breeding temporary M/F): white
 */

export const CAGE_COLOR_LEGEND = [
  { key: 'male', label: '雄性笼', short: '雄笼', bg: '#DBEAFE', border: '#60A5FA', text: '#1E40AF', dot: '#3B82F6' },
  { key: 'female', label: '雌性笼', short: '雌笼', bg: '#FCE7F3', border: '#F472B6', text: '#9D174D', dot: '#EC4899' },
  { key: 'breeding', label: '繁育笼', short: '繁育', bg: '#FEF9C3', border: '#EAB308', text: '#854D0E', dot: '#EAB308' },
  { key: 'mixed', label: '混合笼', short: '混合', bg: '#FFFFFF', border: '#94A3B8', text: '#1E293B', dot: '#FFFFFF', dotBorder: '#64748B' },
]

export const HOUSING_COLOR_DEFAULTS = [
  { key: 'male', label: '雄性笼', short: '雄笼', bg: '#DBEAFE', border: '#60A5FA', text: '#1E40AF', enabled: true },
  { key: 'female', label: '雌性笼', short: '雌笼', bg: '#FCE7F3', border: '#F472B6', text: '#9D174D', enabled: true },
  { key: 'breeding', label: '繁育笼', short: '繁育', bg: '#FEF9C3', border: '#EAB308', text: '#854D0E', enabled: true },
  { key: 'mixed', label: '混合笼', short: '混合', bg: '#FFFFFF', border: '#94A3B8', text: '#1E293B', enabled: true },
  { key: 'hfd', label: '高脂喂养', short: '高脂', bg: '#FFEDD5', border: '#F97316', text: '#9A3412', enabled: true },
  { key: 'special', label: '特殊处理', short: '特处', bg: '#EDE9FE', border: '#8B5CF6', text: '#5B21B6', enabled: true },
]

export const PALETTE_SWATCHES = ['#DBEAFE', '#FCE7F3', '#FEF9C3', '#FFFFFF', '#FFEDD5', '#EDE9FE', '#DCFCE7', '#CCFBF1', '#FEE2E2', '#E2E8F0']

const NEUTRAL_STYLE = { bg: '#F8FAFC', border: '#CBD5E1', text: '#334155' }

export function deriveColorsFromBg(hex, fallbackBorder = '#94A3B8', fallbackText = '#0F172A') {
  if (!/^#[0-9a-fA-F]{6}$/.test(hex || '')) return { bg: hex || '#F8FAFC', border: fallbackBorder, text: fallbackText }
  const r = parseInt(hex.slice(1, 3), 16)
  const g = parseInt(hex.slice(3, 5), 16)
  const b = parseInt(hex.slice(5, 7), 16)
  const lum = (0.299 * r + 0.587 * g + 0.114 * b) / 255
  const darken = (v, factor) => Math.max(0, Math.min(255, Math.round(v * factor)))
  const toHex = v => v.toString(16).padStart(2, '0')
  const border = `#${toHex(darken(r, 0.72))}${toHex(darken(g, 0.72))}${toHex(darken(b, 0.72))}`
  const text = lum > 0.62 ? '#0F172A' : '#FFFFFF'
  return { bg: hex, border, text }
}

export function resolveHousingCardStyle(cage, paletteConfig) {
  if (!cage) return NEUTRAL_STYLE
  const hfdCfg = paletteConfig?.hfd
  const specialCfg = paletteConfig?.special
  if (cage.has_hfd && hfdCfg?.enabled) {
    return hfdCfg.custom ? deriveColorsFromBg(hfdCfg.bg) : { bg: hfdCfg.bg, border: hfdCfg.border, text: hfdCfg.text }
  }
  if (cage.has_special_treatment && specialCfg?.enabled) {
    return specialCfg.custom ? deriveColorsFromBg(specialCfg.bg) : { bg: specialCfg.bg, border: specialCfg.border, text: specialCfg.text }
  }
  const baseKey = inferCageColorKind(cage)
  const baseCfg = paletteConfig?.[baseKey]
  if (!baseCfg || !baseCfg.enabled) return NEUTRAL_STYLE
  return baseCfg.custom ? deriveColorsFromBg(baseCfg.bg) : { bg: baseCfg.bg, border: baseCfg.border, text: baseCfg.text }
}

const STYLE_MAP = Object.fromEntries(CAGE_COLOR_LEGEND.map(item => [item.key, item]))
const UNKNOWN_STYLE = { key: 'unknown', label: '未定性', short: '未定', bg: '#F1F5F9', border: '#CBD5E1', text: '#475569', dot: '#94A3B8' }

export function inferCageColorKind(cage) {
  if (!cage) return 'unknown'
  if (cage.cage_color_kind && STYLE_MAP[cage.cage_color_kind]) return cage.cage_color_kind
  if (cage.kind === '繁育笼') return 'breeding'
  if (cage.kind === '混合笼') return 'mixed'
  const sexes = new Set((cage.mice || []).map(m => m.gender).filter(g => g === 'M' || g === 'F'))
  if (sexes.size === 2) return 'mixed'
  if (sexes.has('M')) return 'male'
  if (sexes.has('F')) return 'female'
  if (cage.gender === 'M') return 'male'
  if (cage.gender === 'F') return 'female'
  if (cage.gender === 'M/F' || cage.gender === '混合') return 'mixed'
  return 'unknown'
}

export function cageTypeLabel(cage) {
  if (!cage) return ''
  if (cage.cage_type_label) return cage.cage_type_label
  return (STYLE_MAP[inferCageColorKind(cage)] || UNKNOWN_STYLE).label
}

export function cageStyleFor(kindOrCage) {
  const key = typeof kindOrCage === 'string' ? kindOrCage : inferCageColorKind(kindOrCage)
  return STYLE_MAP[key] || UNKNOWN_STYLE
}

export function cageBadgeStyle(kindOrCage) {
  const s = cageStyleFor(kindOrCage)
  return {
    backgroundColor: s.bg,
    borderColor: s.border,
    color: s.text,
  }
}

export function formatCageSelectLabel(cage, racks = []) {
  if (!cage) return ''
  const type = cageTypeLabel(cage)
  const r = racks.find(x => x.id === cage.rack_id)
  const loc = r && cage.position !== null && cage.position !== undefined
    ? `${r.name} ${r.rows - Math.floor(cage.position / r.columns)}${String.fromCharCode(65 + cage.position % r.columns)}`
    : `${cage.room || ''}`
  const extra = ['特殊喂食', '特殊处理'].includes(cage.kind) ? ` · ${cage.kind}` : ''
  const count = cage.mouse_count != null ? ` · ${cage.mouse_count}只` : ''
  return `${cage.cage_code} [${type}${extra}] · ${loc}${count}`
}
