import test from 'node:test'
import assert from 'node:assert/strict'
import { statusColor } from '../src/utils/mouseStatus.js'

test('custom names never resolve inherited properties as palette entries', () => {
  for (const label of ['特殊观察', 'constructor', '__proto__', 'toString']) {
    assert.equal(statusColor(label), '#64748b')
  }
  assert.notEqual(statusColor('剪尾'), statusColor('特殊观察'))
})
