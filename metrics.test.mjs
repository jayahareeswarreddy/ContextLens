import test from 'node:test'
import assert from 'node:assert/strict'
import {evaluate} from './metrics.mjs'
test('unique ranking with missing references',()=>{
 const s=evaluate([{retrieved:['a','a','b'],relevant:['b','c'],answer:'[b] [c]'}],2)
 assert.equal(s.recall,.5)
 assert.equal(s.precision,.5)
 assert.equal(s.mrr,.5)
 assert.ok(Math.abs(s.ndcg-.38685)<.0001)
 assert.deepEqual(s.rows[0].missing,['c'])
})
test('empty retrieval and invalid labels',()=>{
 assert.equal(evaluate([{retrieved:[],relevant:['a']}],1).recall,0)
 assert.throws(()=>evaluate([{retrieved:['x'],relevant:[]}],1))
})
test('quotes must exist in the attributed document',()=>{
 const s=evaluate([{retrieved:[{id:5,text:'blue sky'}],relevant:['5'],quotes:[{source:5,text:'blue'},{source:6,text:'blue'}]}],1)
 assert.equal(s.rows[0].unmatched,1)
})
