import { test } from 'node:test'
import assert from 'node:assert/strict'
import { expandEarTags, earTagProblem } from '../src/utils/earTags.js'

test('actual identities include every code in the typed ranges', () => {
  const tags = expandEarTags('K27， K28-K37')
  assert.deepEqual(tags, Array.from({ length: 11 }, (_, i) => 'K' + (27 + i)))
  assert.deepEqual(expandEarTags('K27\nK28 – K37'), tags)
  assert.equal(earTagProblem(tags), '')
  assert.deepEqual(expandEarTags('A098-102、a100'), ['A098', 'A099', 'A100', 'A101', 'A102', 'a100'])
  assert.equal(expandEarTags('M1-M201').length, 201)
})

test('conflicting, malformed and mixed-prefix tags are rejected before saving', () => {
  for (const text of ['K01 K1', 'K28-K37 K032', 'K1-k3', 'K5-K2', 'K1-F3', 'K', 'K9-']) {
    assert.ok(earTagProblem(expandEarTags(text)), text)
  }
  assert.equal(earTagProblem(expandEarTags('K1，k01')), '')
})
