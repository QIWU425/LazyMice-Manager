// Colour by genotype result type (WT / HE / HO …), never by gene, so every gene column reads the same way.
export const GENOTYPE_TYPES = [
  { key: 'wt', label: 'WT 野生型', color: '#475569', bg: '#e2e8f0' },
  { key: 'he', label: 'HE 杂合', color: '#92400e', bg: '#fde68a' },
  { key: 'ho', label: 'HO 纯合', color: '#14532d', bg: '#bbf7d0' },
  { key: 'pos', label: '阳性', color: '#5b21b6', bg: '#ddd6fe' },
  { key: 'neg', label: '阴性', color: '#475569', bg: '#f1f5f9' },
  { key: 'other', label: '其他结果', color: '#155e75', bg: '#cffafe' },
]
const UNKNOWN = /^(|-|—|\?|？|\/|未鉴定|未检测|未检|待测|待鉴定|未知|未记录)$/

export function genotypeType(value) {
  const text = String(value ?? '').trim()
  if (UNKNOWN.test(text) || text.includes('?') || text.includes('？')) return null
  const upper = text.toUpperCase()
  if (/^(WT|WILD)/.test(upper) || text.startsWith('野生')) return 'wt'
  if (/^(HET|HE)\b|^HE/.test(upper) || text.startsWith('杂合')) return 'he'
  if (/^(HOM|HO)\b|^HO/.test(upper) || text.startsWith('纯合')) return 'ho'
  if (/^(POS|\+$)/.test(upper) || text.startsWith('阳性')) return 'pos'
  if (/^(NEG|-$)/.test(upper) || text.startsWith('阴性')) return 'neg'
  return 'other'
}

export function genotypeStyle(value) {
  const t = GENOTYPE_TYPES.find(x => x.key === genotypeType(value))
  return t ? { background: t.bg, color: t.color } : null
}
