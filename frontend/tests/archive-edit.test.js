import test from 'node:test'
import assert from 'node:assert/strict'
import { archiveChanges, genotypePayload } from '../src/utils/archiveEdit.js'

test('archive edit skips immutable records, empty drafts and unchanged legacy summaries', () => {
  const expected = genotypePayload({genotype_1: 'WT'})
  const rows = [
    { id: 9, archived: true, notes: 'history' },
    { id: 10, expected, genotype_1: 'WT', notes: '' },
    { id: null, expected, genotype_1: 'WT' },
    { id: null, notes: '' },
  ]
  assert.deepEqual(archiveChanges(rows), [])
})

test('edits include the original snapshot and distinguish clearing a value from no edit', () => {
  const expected = genotypePayload({genotype_1: 'WT'})
  const changes = archiveChanges([{ id: 1, expected, genotype_1: '' }, { id: null, genotype_3: 'HET' }])
  assert.equal(changes.length, 2)
  assert.equal(changes[0].values.genotype_1, null)
  assert.equal(changes[0].expected.genotype_1, 'WT')
  assert.equal(changes[1].values.genotype_3, 'HET')
})
