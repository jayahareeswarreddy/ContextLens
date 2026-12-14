import React,{useState} from 'react'
import {evaluate} from './metrics.mjs'
const example=[{question:'Can I return a defective item after 30 days?',retrieved:[{source:'returns.md',text:'Standard returns are accepted within 30 days.'},{source:'exceptions.md',text:'Defective items are covered for 90 days.'}],relevant:['exceptions.md'],answer:'Defective items are covered for 90 days [exceptions.md].',quotes:[{source:'exceptions.md',text:'covered for 90 days'}]},
 {question:'When will my package arrive?',retrieved:['shipping.md','returns.md'],relevant:['shipping.md','express.md'],answer:'Within two days [express.md].'}]
const json=x=>JSON.stringify(x,null,2)
const percent=x=>Math.round(x*100)+'%'
export default function Rag({runs}){
 const [value,set]=useState(json(example)),[k,limit]=useState(3),[name,choose]=useState('Example dataset')
 const sources=runs.flatMap(r=>r.filter(s=>s.kind==='retrieval'&&Array.isArray(s.output)).map(s=>({label:s.agent+' · '+s.name+' · '+s.run.slice(0,8),
  row:{question:typeof s.input==='string'?s.input:s.name,retrieved:s.output,relevant:[],answer:r.filter(x=>x.kind==='llm'&&typeof x.output==='string').at(-1)?.output||''}})))
 let result,err
 try{result=evaluate(JSON.parse(value),+k)}catch(e){err=e.message}
 function download(){
  const a=document.createElement('a')
  a.href=URL.createObjectURL(new Blob([json({k:+k,...result})],{type:'application/json'}))
  a.download='retrieval-report.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)
 }
 return <div className="lab"><h2>RAG evaluation</h2><p>Score ranked documents against your labels. Evaluation stays in this browser.</p>
 <div className="columns"><section className="pane"><label>Load a retrieval step<select value="" onChange={e=>{const n=+e.target.value;set(json(n<0?example:[sources[n].row]));choose(n<0?'Example dataset':sources[n].label)}}>
 <option disabled value="">Choose a trace or sample</option><option value="-1">Example dataset</option>{sources.map((s,i)=><option key={i} value={i}>{s.label}</option>)}</select></label>
 <small>{name}</small><p>Enter the expected document IDs in <code>relevant</code>. Rank order follows the retrieved array. You can paste multiple questions.</p>
 <label>Dataset JSON<textarea style={{height:320,fontFamily:'monospace'}} spellCheck="false" value={value} onChange={e=>set(e.target.value)}/></label>
 <label>Top K<input type="number" min="1" max="100" value={k} onChange={e=>limit(e.target.value)}/></label></section>
 <section className="pane">{err?<p className="alert">{err}</p>:<>
 <div className="numbers">{[['Recall',percent(result.recall)],['Precision',percent(result.precision)],['MRR',result.mrr.toFixed(3)],['nDCG',result.ndcg.toFixed(3)]].map(([n,v])=><section key={n}><small>{n}@{k}</small><h2>{v}</h2></section>)}</div>
 <p>Mean over {result.rows.length} queries. Duplicate document IDs count once. Precision uses the number returned up to K.</p>
 <button onClick={download}>Download report ↓</button>
 {result.rows.map((r,i)=><div key={i}><hr/><b>{r.question}</b><p>Recall {percent(r.recall)} · First relevant rank {r.rr?Math.round(1/r.rr):'outside cutoff'}</p>
 <p>Missing relevant IDs · {r.missed.join(', ')||'None'}</p>
 <p className={r.missing.length?'alert':''}>{r.citations?'Citations outside top K · '+(r.missing.join(', ')||'None'):'No bracketed citations'}</p>
 {r.quotes>0&&<p>Exact quotes matched · {r.quotes-r.unmatched}/{r.quotes}</p>}</div>)}
 <hr/><small>Citation IDs and exact quotes check source presence. They cannot establish whether an answer is true.</small></>}</section></div></div>
}
