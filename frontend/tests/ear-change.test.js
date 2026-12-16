import test from 'node:test'
import assert from 'node:assert/strict'
import { archiveName, tagAtRecord, earChangeRequest, earChangeError, sameEarNumber } from '../src/utils/earChange.js'

const mouse = { id:7, mouse_code:'QZ032', updated_at:'2026-12-14T04:03:21' }
const actual = { reason:'耳标脱落', new_code:' QZ068 ', on_date:'2026-12-16', note:' 已核实 ', release_old:true }

test('archive title never changes the identifier submitted to the server', () => {
  const item = { ...mouse, former_codes:['QZ01','QZ012','QZ01'] }
  assert.equal(archiveName(item),'QZ032（曾用名：QZ01、QZ012）')
  assert.equal(archiveName(mouse),'QZ032')
  assert.equal(tagAtRecord('QZ01', 'QZ032'), 'QZ01（现 QZ032）')
  assert.equal(tagAtRecord('QZ01', 'QZ01'), 'QZ01')
  assert.deepEqual(earChangeRequest(item, actual), {
    old_code:'QZ032', new_code:'QZ068', expected_updated_at:mouse.updated_at, on_date:actual.on_date,
    reason:'耳标脱落', release_old:false, note:'已核实',
  })
})

test('only explicit correction of a different number can release a tag', () => {
  const correction = {...actual, reason:'原始录入错误'}
  assert.equal(earChangeRequest(mouse, correction).release_old, true)
  assert.equal(earChangeRequest(mouse, {...correction, release_old:false}).release_old, false)
  assert.equal(earChangeRequest(mouse, {...correction, new_code:'QZ0032'}).release_old, false)
  assert.equal(sameEarNumber('QZ 00032', 'QZ032'), true)
  assert.equal(sameEarNumber('qz00032', 'QZ032'), false)
  assert.match(earChangeError(earChangeRequest(mouse, {...actual, new_code:'QZ0032'})), /补零/)
  assert.equal(earChangeError(earChangeRequest(mouse, {...correction, new_code:'QZ0032'})), '')
})

test('uncertain identities can be left unassigned and clearing the flag cannot reuse a stale candidate', () => {
  const pending = earChangeRequest(mouse, {...actual, reason:'身份待确认', new_code:''})
  assert.equal(earChangeError(pending), '')
  assert.equal(pending.release_old, false)
  const restore = earChangeRequest(mouse, {...actual, reason:'确认原耳标'})
  assert.equal(restore.new_code, '')
  assert.equal(restore.release_old, false)
  assert.equal(earChangeError(restore), '')
  assert.match(earChangeError(earChangeRequest(mouse, {...actual, reason:'其他换标', note:''})), /原因/)
})
