function id(v){
 const key=typeof v==='object'&&v ? v.doc_id??v.source??v.id : v
 if(!['string','number'].includes(typeof key)||!String(key).trim())throw Error('Each document needs a source, doc_id or id.')
 return String(key).trim()
}
export function evaluate(input,k){
 if(!Number.isInteger(k)||k<1||k>100)throw Error('Choose a cutoff from 1 to 100.')
 if(!Array.isArray(input)||!input.length)throw Error('Provide a nonempty JSON array.')
 const rows=input.map((q,i)=>{
  if(!Array.isArray(q?.retrieved)||!Array.isArray(q.relevant)||!q.relevant.length)throw Error('Row '+(i+1)+' needs retrieved and nonempty relevant arrays.')
  const expected=new Set(q.relevant.map(id))
  const top=[...new Set(q.retrieved.map(id))].slice(0,k)
  const gains=top.map(d=>expected.has(d)?1:0)
  const hits=gains.reduce((a,b)=>a+b,0)
  const discount=(a,g,j)=>a+g/Math.log2(j+2)
  const best=Array(Math.min(expected.size,k)).fill(1).reduce(discount,0)
  const citations=[...String(q.answer||'').matchAll(/\[([^\]]+)\]/g)].map(m=>m[1].trim())
  const missing=citations.filter(v=>!top.includes(v))
  const quotes=q.quotes??[]
  if(!Array.isArray(quotes))throw Error('Quotes must be an array.')
  const unsupported=quotes.filter(v=>!v?.text||typeof v.text!=='string'||!v.text.trim()||!q.retrieved.some(d=>top.includes(id(d))&&id(d)===String(v.source)&&typeof d.text==='string'&&d.text.includes(v.text)))
  return {question:String(q.question||'Query '+(i+1)),precision:hits/(top.length||1),recall:hits/expected.size,
   rr:hits?1/(gains.indexOf(1)+1):0,ndcg:gains.reduce(discount,0)/best,
   missed:[...expected].filter(v=>!top.includes(v)),citations:citations.length,missing,quotes:quotes.length,unmatched:unsupported.length}
 })
 const mean=key=>rows.reduce((s,row)=>s+row[key],0)/rows.length
 return {rows,precision:mean('precision'),recall:mean('recall'),mrr:mean('rr'),ndcg:mean('ndcg')}
}
