export function isClaimedOutOfCage(mouse) {
  return Boolean(mouse && !mouse.cage_id && !mouse.cage_code)
}

export function mouseStatusLabel(mouse) {
  return mouse?.status || (isClaimedOutOfCage(mouse) ? '出笼' : '在笼')
}

const pendingGenotypeValues = new Set(['', '/', '-', '无', 'None', 'nan', '待检验', '待鉴定', '待测', '未测', '未鉴定', '未检测'])

export function archivedGenes(record) {
  if (!record?.notes?.trimStart().startsWith('{')) return null
  try {
    const data = JSON.parse(record.notes)
    if (data?.batch_id && data.genes && typeof data.genes === 'object' && !Array.isArray(data.genes)
      && Object.values(data.genes).some(value => !pendingGenotypeValues.has(String(value ?? '').trim()))) return data.genes
  } catch { /* A legacy note can contain ordinary text. */ }
  return null
}

export function hasGenotypeResult(record) {
  if (archivedGenes(record)) return true
  return ['genotype_1', 'genotype_2', 'genotype_3'].some(
    field => !pendingGenotypeValues.has(String(record?.[field] ?? '').trim())
  )
}

export function mouseGenotypeLabel(mouse) {
  if (mouse?.status === '待鉴定') return '待鉴定'
  const result = mouse?.genotypes?.find(hasGenotypeResult) || mouse
  if (!hasGenotypeResult(result)) return '待鉴定'
  return hasGenotypeResult({ genotype_1: result.genotype_1 }) ? result.genotype_1 : '已鉴定'
}
