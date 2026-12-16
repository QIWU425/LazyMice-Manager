import assert from 'node:assert/strict'
import { webcrypto } from 'node:crypto'
import test from 'node:test'
import { createClientId } from '../src/utils/clientId.js'

test('uses native UUID with the correct Crypto receiver when available', () => {
  const provider = {
    randomUUID() { assert.equal(this, provider); return 'native-uuid' },
    getRandomValues() { assert.fail('fallback must not run') },
  }
  assert.equal(createClientId(provider), 'native-uuid')
})

test('HTTP fallback sets UUID v4 version and variant while preserving random bytes', () => {
  const provider = {
    getRandomValues(bytes) {
      assert.equal(this, provider)
      assert.equal(bytes.length, 16)
      return bytes.fill(0xff)
    },
  }
  assert.equal(createClientId(provider), 'ffffffff-ffff-4fff-bfff-ffffffffffff')
})

test('HTTP fallback generates distinct valid identifiers for pages and samples', () => {
  const provider = { getRandomValues: bytes => webcrypto.getRandomValues(bytes) }
  const ids = Array.from({ length: 2000 }, () => createClientId(provider))
  assert.equal(new Set(ids).size, ids.length)
  for (const id of ids) {
    assert.match(id, /^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/)
  }
})

test('fails explicitly if secure randomness is unavailable', () => {
  assert.throws(() => createClientId({}), /不支持安全随机编号/)
})
