import React,{useState,useEffect} from 'react'
import {motion} from 'motion/react'
import {Copy,Play,Square,RefreshCw} from 'lucide-react'
import {Settings,Result,defaults,useRun,useProviders,usd} from './Lab'

function Difference({a,b}){
 if(!a.done||!b.done||a.error||b.error)return null
 const measures=[['Latency',a.ms,b.ms,x=>Math.round(x)+' ms'],
  ['Input tokens',a.prompt,b.prompt,String],['Output tokens',a.completion,b.completion,String],
  ['Estimated cost',a.cost,b.cost,usd]]
 return <div className="pane breakdown"><h3>Last comparison</h3>
 <div style={{overflowX:'auto'}}><table><thead><tr><th>Metric</th><th>A</th><th>B</th><th>B minus A</th></tr></thead>
 <tbody>{measures.map(([title,x,y,format])=><tr key={title}><td>{title}</td><td>{x==null?'—':format(x)}</td><td>{y==null?'—':format(y)}</td>
 <td>{x==null||y==null?'—':(y>x?'+':y<x?'−':'')+format(Math.abs(y-x))}</td></tr>)}</tbody></table></div>
 <p>One run per variant. Concurrent requests may queue on the same model. Missing values mean usage or pricing was unavailable.</p></div>
}

export default function Compare({inspect}){
 const providers=useProviders()
 const [a,setA]=useState(defaults)
 const [b,setB]=useState({...defaults,prompt:'Explain vector search using a short example for a beginner.'})
 const left=useRun(),right=useRun()
 const active=left.result.active||right.result.active
 useEffect(()=>{
  if(providers.models.length)for(const update of [setA,setB])
   update(c=>c.provider==='Ollama'&&!c.model?{...c,model:providers.models[0]}:c)
 },[providers.models])
 const unavailable=[a,b].some(c=>c.provider==='Ollama'?!providers.models.includes(c.model):!providers.ready.includes(c.provider))
 return <motion.div className="lab" initial={{opacity:.5}} animate={{opacity:1}}>
 <div className="row"><section><h2>Compare prompts</h2><p>Test two prompts or models in parallel. Each variant makes a separate request.</p></section>
 <button disabled={active} onClick={providers.refresh}><RefreshCw size={15}/> Refresh models</button></div>
 <form onSubmit={e=>{e.preventDefault();if(!active&&!unavailable){left.run(a);right.run(b)}}}>
 <div className="columns">{[[a,setA],[b,setB]].map(([cfg,set],i)=><div className="pane" key={i}>
 <div className="row variant"><section><h3>Variant {i?'B':'A'}</h3></section>
 {i===1&&<button type="button" disabled={active} onClick={()=>setB({...a})}><Copy size={14}/> Copy A</button>}</div>
 <Settings {...{cfg,set,providers}} disabled={active}/></div>)}</div>
 <div className="row launch"><section><p>{[a,b].some(c=>c.provider!=='Ollama')?'Cloud calls may incur charges. ':'Using the configured Ollama server. '}{a.capture||b.capture?'Text capture enabled for selected variants.':'Trace text capture is off.'}</p></section>
 {active?<button key="stop" type="button" className="primary" onClick={()=>{left.stop();right.stop()}}><Square size={14}/> Stop both</button>:<button key="submit" className="primary" disabled={unavailable}><Play size={14}/> Run both</button>}</div>
 </form>
 {(left.result.config||right.result.config)&&<><div className="columns">{[left,right].map(({result:r,stop},i)=><section className="variantResult" key={i}>
 <div className="row variant"><section><h3>{i?'B':'A'} · {r.config?.provider}</h3></section>{r.active&&<button onClick={stop}>Stop {i?'B':'A'}</button>}</div>
 <details><summary>Submitted prompt</summary><pre>{r.config?.prompt}</pre></details><Result r={r} inspect={inspect}/></section>)}</div>
 <Difference a={left.result} b={right.result}/></>}
 </motion.div>
}
