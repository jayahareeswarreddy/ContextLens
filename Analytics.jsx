import React,{useState,useEffect} from 'react'
import {motion} from 'motion/react'
import {usd} from './Lab'

function group(rows,key){
 const result=new Map()
 for(const row of rows){
  const k=row[key],g=result.get(k)||{name:k,cost:0,tokens:0,calls:0,unknown:0}
  for(const field of ['cost','tokens','calls','unknown'])g[field]+=row[field]
  result.set(k,g)
 }
 return [...result.values()]
}

export function Analytics({live}){
 const [records,set]=useState(null),[days,range]=useState(7),[agent,choose]=useState(''),[model,pick]=useState(''),[metric,measure]=useState('tokens'),[day,select]=useState(''),[by,segment]=useState('model')
 useEffect(()=>{
  const ctrl=new AbortController()
  const timer=setTimeout(()=>fetch('/api/usage',{signal:ctrl.signal}).then(r=>{if(!r.ok)throw Error();return r.json()}).then(set).catch(()=>{if(!ctrl.signal.aborted)set(false)}),100)
  return()=>{clearTimeout(timer);ctrl.abort()}
 },[live])
 if(!records)return <div className="lab">{records===false?'Could not load usage. Check your server.':'Loading usage…'}</div>
 const dates=Array.from({length:days},(_,i)=>new Date(Date.now()-(days-1-i)*86400000).toISOString().slice(0,10))
 const rows=records.filter(r=>dates.includes(r.day)&&(!model||model===r.model)&&(!agent||agent===r.agent))
 const data=group(rows,'day')
 const filtered=day?rows.filter(r=>r.day===day):rows
 const total=group(filtered,'all')[0]||{cost:0,tokens:0,calls:0,unknown:0}
 const peak=Math.max(0,...data.map(r=>r[metric]))
 const fmt=n=>metric==='cost'?usd(n):n.toLocaleString()
 const setFilter=(f,v)=>{select('');f(v)}
 return <div className="lab"><h2>Cost analytics</h2><p>Completed model calls in stored traces · UTC · Excludes browser demos</p>
 <div className="choices">{[['agent',agent,choose],['model',model,pick]].map(([k,value,f])=><select aria-label={k} key={k} value={value} onChange={e=>setFilter(f,e.target.value)}><option value="">All {k}s</option>{[...new Set(records.map(r=>r[k]))].sort().map(n=><option key={n}>{n}</option>)}</select>)}
 <select aria-label="Range" value={days} onChange={e=>setFilter(range,+e.target.value)}>{[7,14,30,90].map(n=><option key={n} value={n}>Last {n} days</option>)}</select>
 {day&&<button onClick={()=>select('')}>{day} ×</button>}</div>
 <div className="pane"><div className="numbers">{[['Known cost',total.calls===total.unknown?'—':usd(total.cost)],['Reported tokens',total.tokens.toLocaleString()],['Model calls',total.calls],['Unpriced calls',total.unknown]].map(([k,v])=><section key={k}><small>{k}</small><h2>{v}</h2></section>)}</div>
 <hr/><div className="row"><section><h3>Daily usage</h3></section>{['tokens','cost','calls'].map(k=><button key={k} aria-pressed={metric===k} onClick={()=>measure(k)}>{k}</button>)}</div>
 {!peak&&<p>{!rows.length?'No stored model calls in this period. Run a playground prompt to add one.':'No positive values for this metric. Try calls.'}</p>}
 <div className="plot">{dates.map(d=>{
 const r=data.find(a=>a.name===d),v=r?.[metric]||0
 const value=metric==='cost'&&r&&r.calls===r.unknown?'—':fmt(v)
 return <button title={d+' · '+value} aria-label={d+' '+value} key={d} style={{opacity:day&&day!==d ? .36 : 1}} onClick={()=>select(d===day?'':d)}>
 <motion.div initial={{height:0}} animate={{height:peak?155*v/peak:0}}>{v>0&&days<=14&&<em>{value}</em>}</motion.div></button>
 })}</div><div className="row"><section><small>{dates[0]}</small></section><small>{dates.at(-1)}</small></div></div>
 <div className="pane breakdown"><div className="row"><section><h3>Breakdown</h3></section>{['model','agent'].map(k=><button key={k} aria-pressed={by===k} onClick={()=>segment(k)}>By {k}</button>)}</div>
 <div style={{overflowX:'auto'}}><table><thead><tr>{['Name','Calls','Tokens','Unpriced','Known USD'].map(n=><th key={n}>{n}</th>)}</tr></thead><tbody>
 {group(filtered,by).sort((a,b)=>b[metric]-a[metric]).map(g=><tr key={g.name}><td>{g.name}</td><td>{g.calls}</td><td>{g.tokens.toLocaleString()}</td><td>{g.unknown}</td><td>{g.calls===g.unknown?'—':usd(g.cost)}</td></tr>)}</tbody></table></div></div></div>
}
