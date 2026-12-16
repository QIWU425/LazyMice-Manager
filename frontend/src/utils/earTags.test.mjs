import assert from 'node:assert/strict'
import {expandEarTags,earPrefixOptions} from './earTags.js'
assert.deepEqual(expandEarTags('f096-f103'),['f096','f097','f098','f099','f100','f101','f102','f103'])
assert.deepEqual(expandEarTags('F96 F97 f96'),['F96','F97','f96'])
assert.deepEqual(expandEarTags('f096-F103'),['f096-F103'])
assert.deepEqual(expandEarTags('f096-98'),['f096','f097','f098'])
assert.deepEqual(expandEarTags('f103-f096'),['f103-f096'])
assert.deepEqual(earPrefixOptions(['F','f'],'f'),['f'])
assert.deepEqual(earPrefixOptions(['F'],'f'),['f'])
assert.deepEqual(earPrefixOptions(['F','f'],'F'),['F'])
assert.deepEqual(earPrefixOptions(['F','f'],''),['F','f'])
console.log('earTags parser and prefix choices: 9 cases passed')
