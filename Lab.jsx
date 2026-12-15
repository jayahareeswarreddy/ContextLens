import React,{useState,useEffect,useRef} from 'react'
import {motion} from 'motion/react'
import {Play,Square,ArrowUpRight,RefreshCw} from 'lucide-react'
import './lab.css'

export const usd=n=>n==null?'—':'$'+Number(n.toFixed(8)).toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:8})
export const defaults={provider:'Ollama',model:'',prompt:'Explain vector search in two sentences.',limit:512,input_rate:'',output_rate:'',capture:false}
export function useProviders(){
 const [data,set]=useState({models:[],ready:[],keys:{},loading:true})
 function refresh(){
  fetch('/api/providers').then(r=>r.json()).then(set).catch(()=>set({...data,loading:false,failed:true}))
 }
 useEffect(()=>{refresh()},[])
 return {...data,refresh}
}
export function useRun(){
 const [result,set]=useState({})
 const current=useRef()
 useEffect(()=>()=>current.current?.abort(),[])
 async function run(config){
  const ctrl=new AbortController()
  current.current=ctrl
  const start=performance.now()
  let first=null,timedOut=false
  const expire=()=>{timedOut=true;ctrl.abort()}
  let deadline=setTimeout(expire,90000)
  set({active:true,text:'',config,start})
  try{
   const res=await fetch('/api/generate',{method:'POST',signal:ctrl.signal,
    headers:{'Content-Type':'application/json','X-ContextLens':'playground'},
    body:JSON.stringify({...config,input_rate:config.input_rate===''?null:+config.input_rate,output_rate:config.output_rate===''?null:+config.output_rate})})
   if(!res.ok){const msg=await res.json();throw Error(typeof msg.detail==='string'?msg.detail:'Check your prompt, model and limits.')}
   const reader=res.body.pipeThrough(new TextDecoderStream()).getReader()
   let buf='',done=false
   while(true){
    const part=await reader.read()
    if(part.done)break
    const rows=(buf+part.value).split('\n')
    buf=rows.pop()
    for(const row of rows){
     if(!row)continue
     const d=JSON.parse(row)
     if(d.text){
      first??=performance.now()-start
      clearTimeout(deadline)
      deadline=setTimeout(expire,45000)
     }
     if(d.done)done=true
     set(old=>({...old,...d,first,text:old.text+(d.text||'')}))
    }
   }
   if(!done)throw Error('Stream interrupted')
  }catch(e){set(old=>({...old,error:timedOut?(first==null?'No reply after 90 seconds. Check the provider or try a smaller model.':'Response stalled for 45 seconds. Retry with a shorter prompt.'):ctrl.signal.aborted?'Stopped':e.message}))}
  finally{clearTimeout(deadline);set(old=>({...old,active:false}))}
 }
 return {result,run,stop:()=>current.current?.abort()}
}
export function Settings({cfg,set,providers,disabled}){
 const local=cfg.provider==='Ollama'
 const bind=k=>({value:cfg[k],onChange:e=>set({...cfg,[k]:e.target.value})})
 return <fieldset disabled={disabled}>
 <div className="pair"><label>Provider<select value={cfg.provider} onChange={e=>set({...cfg,provider:e.target.value,model:e.target.value==='Ollama'?providers.models[0]||'':'',input_rate:'',output_rate:''})}>{['Ollama','OpenAI','Anthropic','Gemini'].map(x=><option key={x}>{x}</option>)}</select></label>
 <label>Model{local?<select required {...bind('model')}><option value="">Choose model</option>{providers.models.map(m=><option key={m}>{m}</option>)}</select>:<input required placeholder="Model ID" {...bind('model')}/>}</label></div>
 {!providers.loading&&(local?!providers.models.length:!providers.ready.includes(cfg.provider))&&<p className="alert">{local?'Start Ollama with a local model, then refresh.':'Set '+providers.keys[cfg.provider]+' on the server and restart.'}</p>}
 <label>Prompt<textarea maxLength={24000} required {...bind('prompt')}/></label>
 <div className="pair"><label>Max output tokens<input type="number" required min={1} max={4096} {...bind('limit')}/></label>
 <label className="check"><input type="checkbox" checked={cfg.capture} onChange={e=>set({...cfg,capture:e.target.checked})}/> Save text in trace</label></div>
 <details><summary>Optional pricing · USD per million tokens</summary><div className="pair">{['input_rate','output_rate'].map(k=><label key={k}>{k==='input_rate'?'Input':'Output'}<input type="number" min="0" step="any" max="100000" placeholder="Unknown" {...bind(k)}/></label>)}</div></details>
 </fieldset>
}
function Progress({start,streaming}){
 const [elapsed,tick]=useState(0)
 useEffect(()=>{
  const timer=setInterval(()=>tick(Math.floor((performance.now()-start)/1000)),1000)
  return()=>clearInterval(timer)
 },[start])
 return <small className="green" role="status">{streaming?'Streaming':'Waiting for first token'} · {elapsed}s</small>
}
export function Result({r,inspect}){
 return <section className="pane"><div className="row"><section><h3>Response</h3></section>{r.active?<Progress start={r.start} streaming={!!r.text}/>:r.run&&<button onClick={()=>inspect(r.run)}>View trace <ArrowUpRight size={15}/></button>}</div>
 <p>{r.config?.model}{r.first!=null?' · First token '+(r.first/1000).toFixed(2)+'s':''}{r.speed?' · '+r.speed+' tokens/s':''}</p>
 <div className="answer">{r.active&&!r.text&&r.config.provider==='Ollama'&&<small>Ollama may need to load the model into memory before it can answer.</small>}{r.text||(!r.active&&!r.error?'Run a prompt to see the response here.':'')}{r.active&&<motion.i animate={{opacity:[.3,1,.3]}} transition={{repeat:Infinity,duration:1}}/>}</div>
 {r.error&&<p className="alert">{r.error}</p>}
 <div className="numbers">{[['Latency',r.ms==null?'—':Math.round(r.ms)+' ms'],['Input',r.prompt??'—'],['Output',r.completion??'—'],['Est. cost',usd(r.cost)]].map(([label,value])=><section key={label}><small>{label}</small><b>{value}</b></section>)}</div></section>
}
export function Playground({inspect}){
 const providers=useProviders(),{result,run,stop}=useRun()
 const [cfg,set]=useState(defaults)
 useEffect(()=>{if(providers.models.length)set(c=>c.provider==='Ollama'&&!c.model?{...c,model:providers.models[0]}:c)},[providers.models])
 return <motion.div className="lab" initial={{opacity:.4}} animate={{opacity:1}}><div className="row"><section><h2>AI playground</h2><p>Stream a response and inspect the recorded trace.</p></section><button onClick={providers.refresh}><RefreshCw size={15}/> Refresh models</button></div>
 <div className="columns"><form className="pane" onSubmit={e=>{e.preventDefault();run(cfg)}}>
 <Settings {...{cfg,set,providers}} disabled={result.active}/>
 <p>{cfg.provider==='Ollama'?'Sent to the configured Ollama server.':'Sent to '+cfg.provider+'. Provider charges may apply.'} {cfg.capture?'Text will be stored locally.':'Only metadata is stored.'}</p>
 {result.active?<button key="stop" type="button" className="primary" onClick={stop}><Square size={14}/> Stop</button>:<button key="submit" disabled={cfg.provider!=='Ollama'&&!providers.ready.includes(cfg.provider)} className="primary"><Play size={15}/> Run prompt</button>}
 </form><Result r={result} inspect={inspect}/></div></motion.div>
}
