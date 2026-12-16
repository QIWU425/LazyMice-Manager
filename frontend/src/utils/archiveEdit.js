function hasGenotypeContent(record) {
  return Boolean(
    record.id || record.test_date || record.genotype_1 || record.genotype_2 ||
    record.genotype_3 || record.op_record || record.notes
  )
}

export function genotypePayload(record) {
  return {
    test_date: record.test_date || null,
    genotype_1: record.genotype_1 || null,
    genotype_2: record.genotype_2 || null,
    genotype_3: record.genotype_3 || null,
    op_record: record.op_record || null,
    notes: record.notes || null
  }
}

// Leave untouched history alone, including the editor's legacy summary placeholder.
export function archiveChanges(records) {
  const changes = []
  for (const record of records) {
    if (record.archived || !hasGenotypeContent(record)) continue
    const values = genotypePayload(record)
    if (record.expected && Object.keys(values).every(k => values[k] === record.expected[k])) continue
    changes.push({ id: record.id, expected: record.expected, values })
  }
  return changes
}
