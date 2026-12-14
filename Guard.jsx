import React,{useEffect,useState} from 'react'
import {usd} from './Lab'
const newId=()=> 'lens-'+crypto.randomUUID().slice(0,12)
export default function Guard({inspect}){
 const [id,reset]=useState(newId),[data,set]=useState({}),[busy,wait]=useState(false),[reply,show]=useState(''),[sent,mark]=useState(false)
 async function load(){
  try{const res=await fetch('/api/guard');set(await res.json())}catch{set({detail:'Gateway unavailable'})}
 }
 useEffect(()=>{load();const t=setInterval(load,4000);return()=>clearInterval(t)},[])
 async function submit(e){
  e.preventDefault()
  const {model,prompt,...limits}=Object.fromEntries(new FormData(e.target))
  wait(true);show('')
  try{
   const res=await fetch('/guard/v1/chat/completions',{method:'POST',headers:{'Content-Type':'application/json','X-ContextLens':'guard'},body:JSON.stringify({model,messages:[{role:'user',content:prompt}],tokenguard:{run_id:id,...limits}})})
   const d=await res.json()
   show(res.ok?d.choices[0].message.content||'Tool request returned':d.error?.message||JSON.stringify(d.detail))
   mark(true);load()
  }catch{show('Could not reach ContextLens.')}finally{wait(false)}
 }
 const current=data.runs?.find(r=>r.run_id===id)
 return <div className="lab"><h2>Guardrails</h2><p>Calls here share a TokenGuard budget until you start a new run. Other tabs use their own providers.</p>
 <div className="columns"><form className="pane" onSubmit={submit}><div className="row variant"><section><h3>Run limits</h3></section><button type="button" disabled={busy} onClick={()=>{reset(newId());mark(false);show('')}}>New run</button></div>
 <fieldset disabled={busy}><div className="pair">{[['max_steps','Steps',3],['max_tokens','Total tokens',4096],['max_cost_usd','Budget (USD)',.05]].map(([name,title,value])=><label key={name}>{title}<input name={name} defaultValue={value} type="number" required readOnly={sent} min={name==='max_cost_usd' ? .000001:1} step={name==='max_cost_usd'?'any':1}/></label>)}<label>Gateway model<input required name="model" readOnly={sent} defaultValue="mock-small"/></label></div></fieldset>
 <label>Prompt<textarea required name="prompt" defaultValue="Summarize the current deployment status."/></label>
 <p>Mock models are for testing. The gateway controls routing, storage and billing.</p>
 <button className="primary" disabled={busy||!data.enabled}>{busy?'Checking…':'Send guarded request'}</button></form>
 <div className="pane"><h3>{data.enabled?'TokenGuard connected':data.detail|| (data.runs?'Protection disabled':'Connecting…')}</h3><p>{id}</p>
 {current&&[['Steps',current.steps,current.limits.max_steps],['Tokens',current.tokens_in+current.tokens_out,current.limits.max_tokens],['USD',current.cost_usd,current.limits.max_cost_usd]].map(([k,n,max])=><div key={k}><div className="kv">{k}<b>{k==='USD'?usd(n):n} / {max??'Unlimited'}</b></div><progress style={{width:'100%',accentColor:'var(--green)'}} value={n} max={max||1}/></div>)}
 {reply&&<pre>{reply}</pre>}{sent&&<button onClick={()=>inspect('guard-'+id)}>Inspect trace →</button>}</div></div>
 <div className="pane breakdown"><h3>Recent gateway runs</h3><div style={{overflow:'auto'}}><table><thead><tr>{['Run','Status','Steps','Tokens','Cost'].map(n=><th key={n}>{n}</th>)}</tr></thead><tbody>{data.runs?.map(r=><tr key={r.run_id}><td>{r.run_id}</td><td>{r.tripped_reason||r.status}</td><td>{r.steps}</td><td>{r.tokens_in+r.tokens_out}</td><td>{usd(r.cost_usd)}</td></tr>)}</tbody></table></div></div></div>
}
