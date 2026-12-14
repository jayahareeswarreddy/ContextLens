import React,{useState as state,useEffect} from 'react'
import {createRoot} from 'react-dom/client'
import {ReactFlow,Background,Controls,useReactFlow} from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import {Layers,BrainCircuit,Database,Terminal,Play,Pause,Search,CheckCircle2,AlertTriangle,Copy,BookOpen,Workflow,Clock,Coins,Hash} from 'lucide-react'
import './style.css'

const kinds={agent:Workflow,llm:BrainCircuit,tool:Terminal,retrieval:Database}
const names={agent:'Agent',llm:'LLM',retrieval:'Retrieval',tool:'Tool'}
function demo(agent,id,rows){
 return rows.map(([kind,name,input,output,ms,prompt=0,completion=0,cost=0,error='',loop=false],i)=>({kind,name,input,output,ms,prompt,completion,cost,error,loop,agent,id:String(i),parent:i?String(i-1):'',run:id,sample:true,model:kind==='llm'?'gpt-4o-mini':''}))
}
const ask='Can I return a product after 30 days?'
const first=['agent','Receive question',ask,{intent:'return_policy'},24]
const rag=['retrieval','Search knowledge base',ask,[{source:'returns.md',score:0.96,text:'Standard returns are accepted within 30 days of delivery.'},{source:'exceptions.md',score:0.84,text:'Defective items are covered for 90 days.'}],178]
const think=['llm','Plan response','Use the return policy to answer the question. Check for exceptions before replying.','Check the order status and delivery date before confirming eligibility.',832,1324,86,.00025]
const tool=['tool','Lookup order',{order_id:'ORD-8291'},{days_since_delivery:36,status:'Delivered'},247]
const fail=['tool','Lookup order',{order_id:'ORD-8291'},null,3000,0,0,0,'Order service timed out after 3000 ms']
const samples=[
 demo('Support assistant','a91f04c8',[first,rag,think,tool,['llm','Generate answer',ask,'Your order is outside the standard return window. If the product is defective, you may still qualify for a replacement.',1152,1840,125,.00035]]),
 demo('Order lookup','e204bc8f',[first,think,fail]),
 demo('Returns agent','b1438d0f',[first,tool,think,tool,think,[...tool,0,0,0,'',true]]),
 demo('Policy search','c961ebac',[first,rag]),
 demo('Email assistant','71bbe31d',[['agent','Read message','Please cancel tomorrow’s meeting.','Cancel meeting',22],['llm','Draft email','Write a brief cancellation.','Tomorrow’s meeting has been cancelled. I’ll follow up with a new date.',690,324,36,.00007]])
]
import {motion,MotionConfig,useReducedMotion} from 'motion/react'
import {ChevronLeft,ChevronRight,Activity,Radio,ArrowRight,Check,X} from 'lucide-react'
const status=r=>r.some(s=>s.running)?'Running':r.some(s=>s.error)?'Failed':r.some(s=>s.loop)?'Loop':'Success'
const ms=n=>n>=1000?(n/1000).toFixed(2)+' s':n>0&&n<1?n.toFixed(2)+' ms':Math.round(n)+' ms'
const sum=(r,k)=>r.reduce((n,s)=>n+s[k],0)
const money=n=>'$'+n.toFixed(6).replace(/0{1,4}$/,'')
const pretty=v=>v==null?'No data recorded':typeof v==='string'?v:JSON.stringify(v,null,2)
function Refit(){
 const {fitView}=useReactFlow()
 useEffect(()=>{
  let timer
  const observer=new ResizeObserver(()=>{
   clearTimeout(timer)
   timer=setTimeout(()=>fitView({padding:.11,maxZoom:1.18}),120)
  })
  observer.observe(document.querySelector('.graph'))
  return ()=>{observer.disconnect();clearTimeout(timer)}
 },[fitView])
 return null
}
import Debug from './Debug'
import Rag from './Rag'
import Guard from './Guard'
import Compare from './Compare'
import {Analytics} from './Analytics'
import {Playground} from './Lab'
function App(){
 const [page,go]=state('Traces')
 function inspect(runId){open([{run:runId}]);go('Traces')}
 const [live,set]=state([]),[online,connect]=state(false),[id,select]=state(''),[picked,pick]=state(''),[q,search]=state(''),[filter,change]=state('All'),[playing,play]=state(false),[frame,seek]=state(null),[copied,copy]=state(''),[panel,tab]=state('Trace'),[err,error]=state(''),[pending,busy]=state(false)
 const reduced=useReducedMotion()
 const dialog=React.useRef(),query=React.useRef()
 useEffect(()=>{
  const stream=new EventSource('/api/events')
  let seq=0
  stream.onmessage=async()=>{
   const ticket=++seq
   try{const res=await fetch('/api/runs',{cache:'no-store'});if(!res.ok) throw Error()
    const data=await res.json()
    if(ticket===seq){set(data);connect(true)}
   }catch{connect(false)}
  }
  stream.onerror=()=>connect(false)
  const key=e=>{if(e.key==='/'&&document.querySelector('main').offsetWidth&&!dialog.current.open&&e.target.tagName!=='INPUT'){e.preventDefault();tab('Runs');requestAnimationFrame(()=>query.current.focus())}}
  window.addEventListener('keydown',key)
  return()=>{stream.close();window.removeEventListener('keydown',key)}
 },[])
 const runs=[...live,...samples],run=runs.find(r=>r[0].run===id)||runs[0],head=run[0]
 const focus=Math.min(run.length-1,frame??(picked?Math.max(0,run.findIndex(a=>a.id===picked)):head.sample?Math.max(0,run.findIndex(a=>a.error||a.loop||a.kind==='llm')):run.length-1))
 const s=run[focus],Icon=kinds[s.kind],total=sum(run,'ms'),elapsed=sum(run.slice(0,focus+1),'ms')
 useEffect(()=>{if(playing){const t=setTimeout(()=>{if(focus>=run.length-1){play(false);seek(null);pick(s.id)}else seek(focus+1)},1050);return()=>clearTimeout(t)}},[playing,focus,run.length])
 function open(r,node='',view='Trace'){select(r[0].run);pick(node);play(false);seek(null);copy('');tab(view)}
 async function analyze(e){
  e.preventDefault();busy(true);error('')
  try{
   const res=await fetch('/api/analyze',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({question:e.target.elements.question.value})})
   if(!res.ok)throw Error()
   const data=await res.json()
   open([{run:data.run}]);change('All');search('');dialog.current.close()
  }catch{error('Could not start analysis. Check the local server.')}finally{busy(false)}
 }
 const nodes=run.map((a,i)=>{
 const I=kinds[a.kind],warn=a.loop||a.error
 return {id:a.id,position:{x:0,y:i*100},selected:focus===i,className:frame!=null&&i>focus?'dim':'',data:{label:<motion.div initial={{opacity:0,y:5}} animate={{opacity:1,y:0}} className="row node"><em className="index">{String(i+1).padStart(2,'0')}</em><span className={a.kind}><I size={18}/></span><section><b title={a.name}>{a.name}</b><small>{names[a.kind]} {a.model&&' · '+a.model}</small></section><em>{a.running?'Running':ms(a.ms)}</em>{warn?<AlertTriangle color="#ff946b" size={16}/>:a.running?<Activity size={16}/>:<Check size={16} color="#60ddbc"/>}</motion.div>}}
 })
 const edges=run.filter(a=>a.parent&&run.some(b=>b.id===a.parent)).map(a=>({id:a.id,source:a.parent,target:a.id,animated:!reduced&&a.id===s.id,style:{stroke:a.id===s.id?'#62d9bd':'#546171',strokeWidth:2}}))
 const shown=runs.filter(r=>(filter==='All'||filter===status(r)||(filter==='Loop'&&r.some(x=>x.loop)))&&(r[0].agent+' '+r[0].run).toLowerCase().includes(q.toLowerCase()))
 return <><header><Layers/><strong>ContextLens</strong><div className="workspace">{['Traces','Playground','Analytics','Compare','Guardrails','RAG eval','Debug'].map(k=><button key={k} className={k===page?'on':''} onClick={()=>go(k)}>{k}</button>)}</div><section/><small className={online?'green':''}>{online?'● Live':'Reconnecting…'}</small><a href="/docs" target="_blank"><BookOpen size={15}/> API docs</a></header>
 {page==='Debug'&&<Debug runs={runs} run={run} inspect={inspect}/>}
 <div hidden={page!=='RAG eval'}><Rag runs={runs}/></div>
 {page==='Guardrails'&&<Guard inspect={inspect}/>}
 {page==='Analytics'&&<Analytics live={live}/>}
 <div hidden={page!=='Compare'}><Compare inspect={inspect}/></div>
 <div hidden={page!=='Playground'}><Playground inspect={inspect}/></div>
 <div hidden={page!=='Traces'}><nav>{['Runs','Trace','Inspector'].map(k=><button key={k} className={panel===k?'on':''} onClick={()=>tab(k)}>{k}</button>)}</nav>
 <main className={panel}><aside className="list"><div className="row"><h3>Runs</h3><small>{runs.length}</small><section/><button className={'follow '+(!id?'green':'')} onClick={()=>open([{run:''}])} title="Follow newest run"><Radio size={15}/> Follow</button></div>
 <label><Search size={16}/><input ref={query} placeholder="Search runs" value={q} onChange={e=>search(e.target.value)}/><em>/</em></label>
 <div className="filters">{['All','Success','Failed','Loop'].map(k=><button key={k} className={k===filter?'on':''} onClick={()=>change(k)}>{k}</button>)}</div>
 {shown.map(r=>{const a=r[0];return <motion.button layout="position" className={'run '+(a.run===head.run?'active':'')} key={a.run} onClick={()=>open(r)}><i className={status(r)}/><section><b>{a.agent}</b><small>{a.sample?'Demo':new Date(a.stamp*1000).toLocaleTimeString()} · {r.length} steps</small></section><em>{status(r)==='Success'?ms(sum(r,'ms')):status(r)}</em></motion.button>})}
 {!shown.length&&<p>No matching runs</p>}</aside>
 <article><div className="top"><div className="row"><section><h2>{head.agent}</h2><em>#{head.run.slice(0,10)}</em></section>
 <button className="analyze" onClick={()=>dialog.current.showModal()}><Activity size={16}/> Analyze</button>
 <button className="primary" onClick={()=>{select(head.run);if(!playing&&frame===null)seek(0);play(!playing)}}>{playing?<Pause size={14}/>:<Play size={14}/>}{playing?'Pause':frame===null?'Replay':'Resume'}</button></div>
 <div className="totals">{ms(total)} summed　 ·　 {(sum(run,'prompt')+sum(run,'completion')).toLocaleString()} tokens　 ·　 {run.some(a=>a.kind==='llm'&&!a.cost_known&&!a.cost)?'Cost incomplete':money(sum(run,'cost'))}</div></div>
 <div className="graph"><ReactFlow key={head.run+':'+run.length+panel} nodes={nodes} edges={edges} fitView fitViewOptions={{padding:.11,maxZoom:1.18}} minZoom={.05} nodesDraggable={false} nodesConnectable={false} onNodeClick={(_,n)=>open(run,n.id,'Inspector')}><Refit/><Background gap={20} color="#39444f"/><Controls showInteractive={false}/></ReactFlow></div>
 <footer><div className="row"><section><b>Step durations</b></section><em>{ms(elapsed)} / {ms(total)}</em></div>
 <div className="track">{run.map((a,i)=><button className={a.kind} aria-label={'Inspect '+a.name} title={a.name+' · '+ms(a.ms)} key={a.id} style={{flex:total?a.ms:1,opacity:i===focus?1:.42}} onClick={()=>open(run,a.id)} />)}
 <motion.div className="cursor" animate={{left:100*(total?elapsed/total:(focus+1)/run.length)+'%'}} transition={{duration:reduced?0:.28}}/></div>
 <div className="row"><section className="green">{focus+1}. {s.name}</section><small>{total?Math.round(100*s.ms/total)+'% of step time':'Awaiting timings'}</small></div></footer></article>
 <aside className="detail"><div className="row"><section><h3>Inspector</h3></section><small>{focus+1} of {run.length}</small>{[-1,1].map(d=><button key={d} aria-label={d===1?'Next step':'Previous step'} disabled={!run[focus+d]} onClick={()=>open(run,run[focus+d].id,'Inspector')}>{d===1?<ChevronRight/>:<ChevronLeft/>}</button>)}</div>
 <motion.div key={head.run+s.id} initial={{opacity:.35,x:8}} animate={{opacity:1,x:0}} transition={{duration:.17}}><h2><span className={s.kind}><Icon size={19}/></span>{s.name}</h2>
 {s.loop&&<p className="alert">Repeated tool sequence detected three times. Check the stop condition.</p>}
 {s.error&&<p className="alert">{s.error}</p>}
 {Object.entries({Type:names[s.kind],Model:s.model,Duration:s.running?'Running':ms(s.ms),'Input tokens':s.prompt,'Output tokens':s.completion,'Cost (USD)':s.cost?money(s.cost):''}).map(([k,v])=>v?<div className="kv" key={k}>{k}<b>{v}</b></div>:null)}
 {[[s.kind==='llm'?'Prompt':'Input',s.input],[s.kind==='retrieval'?'Retrieved documents':'Output',s.output]].map(([k,v])=><div key={k}><h4>{k}</h4><pre>{pretty(v)}</pre></div>)}
 <button className="analyze" onClick={()=>{select(head.run);go('Debug')}}>Diagnose this run</button>
 <button className="copy" onClick={async()=>{try{await navigator.clipboard.writeText(JSON.stringify(s,null,2));copy('Copied')}catch{copy('Clipboard unavailable')}setTimeout(()=>copy(''),1600)}}><Copy size={14}/>{copied||'Copy span JSON'}</button></motion.div></aside>
 </main>
 <dialog ref={dialog}><form onSubmit={analyze}><div className="row"><section><h3>Analyze recorded spans</h3></section><button type="button" aria-label="Close" onClick={()=>dialog.current.close()}><X/></button></div><p>Search the last 2,000 stored steps by agent, tool or status. This local analysis excludes browser demos. Results appear as a new trace.</p>
 <label><Search size={16}/><input name="question" required maxLength={300} defaultValue="failed" placeholder="Agent, tool or status"/></label>
 {err}<button disabled={pending} className="primary">Run analysis <ArrowRight size={16}/></button></form></dialog></div></>
}
createRoot(document.querySelector('#root')).render(<MotionConfig reducedMotion="user"><App/></MotionConfig>)


