import test from 'node:test'
import assert from 'node:assert/strict'
import { acceptsImagePaste, clipboardImages, pastedName } from '../src/utils/gelClipboard.js'

const screenshot = { name: 'image.png', type: 'image/png' }
const named = { name: '原图-2.jpeg', type: 'image/jpeg' }
const item = file => ({ kind: 'file', getAsFile: () => file })

test('clipboard files take precedence over the duplicate item list and retain order', () => {
  const files = [screenshot, named, { name: '图.WEBP', type: '' }]
  const result = clipboardImages({ files, items: files.map(item) })
  assert.deepEqual(result, { images: files, unsupported: 0 })
  assert.equal(result.images[0], screenshot)
  assert.equal(result.images[1], named)
})

test('item-only clipboard accepts screenshots, ignores text and reports unsupported images', () => {
  const entries = [
    { kind: 'string', type: 'text/html' }, item(null), item(screenshot),
    item({ name: 'a.png', type: 'text/plain' }), item({ name: 'image.gif', type: 'image/gif' }),
  ]
  assert.deepEqual(clipboardImages({ files: [], items: entries }), { images: [screenshot], unsupported: 1 })
  assert.deepEqual(clipboardImages({ items: [entries[0]] }), { images: [], unsupported: 0 })
  assert.deepEqual(clipboardImages(null), { images: [], unsupported: 0 })
})

test('generic screenshot names are distinguished while named files are unchanged', () => {
  assert.equal(pastedName(screenshot, 2), '粘贴胶图-02.png')
  assert.equal(pastedName({ type: 'image/jpeg', name: '' }, 12), '粘贴胶图-12.jpg')
  assert.equal(pastedName({ type: 'image/webp', name: 'blob' }, 3), '粘贴胶图-03.webp')
  assert.equal(pastedName(named, 4), named.name)
})

test('image paste yields to fields and dialogs', () => {
  assert.equal(acceptsImagePaste({ isContentEditable: true }), false)
  assert.equal(acceptsImagePaste({ closest: () => ({}) }), false)
  assert.equal(acceptsImagePaste({ closest: () => null }), true)
})
