import {useEffect,useState} from 'react';import {Button,Input,Select,Space,Alert,message,Modal} from 'antd';import GridLayout from 'react-grid-layout';import {api} from './api';import Results from './Results';
type Position = {i:string;x:number;y:number;w:number;h:number};
function cardLayout(cards:{id:string}[],saved:Position[]) {
 const activeIds=new Set(cards.map(card=>card.id));
 const positions=new Map(saved.filter(item=>activeIds.has(item.i)).map(item=>[item.i,item]));
 const nextRow=Math.max(0,...Array.from(positions.values(),item=>item.y+item.h));
 let newIndex=0;
 return cards.map(card=>{
  const position=positions.get(card.id);
  if(position)return position;
  const index=newIndex++;
  return {i:card.id,x:(index%2)*6,y:nextRow+Math.floor(index/2)*9,w:6,h:9};
 });
}

export default function Dashboards({project:p}:any){const [boards,setBoards]=useState<any[]>([]),[id,setId]=useState<string>(),[results,setResults]=useState<any>({}),[busy,setBusy]=useState<any>({});const [snapshotStatus,setSnapshotStatus]=useState<Record<string,'missing'|'unavailable'>>({});
 const b=boards.find(x=>x.id===id);const load=async()=>{const bs=await api('/dashboards?project_id='+p.id);setBoards(bs);if(!id&&bs[0])setId(bs[0].id)};useEffect(()=>{load().catch(e=>message.error(e.message))},[p.id]);useEffect(()=>{
  let current=true;
  const readSnapshot=async (card)=>{
   if(!card.run_id)return;
   try{
    const result=await api('/runs/'+card.run_id+'/result');
    if(current)setResults(old=>({...old,[card.id]:result}));
   }catch(error){
    if(!current)return;
    const missing=error.status===404||error.status===410;
    setSnapshotStatus(old=>({...old,[card.id]:missing?'missing':'unavailable'}));
   }
  };
  b?.cards.forEach(card=>{void readSnapshot(card);});
  return ()=>{current=false;};
 },[id]);const save=async(next)=>{await api('/dashboards/'+next.id,'PUT',next);setBoards(old=>old.map(x=>x.id===next.id?next:x))};const refresh=async(card)=>{setBusy(s=>({...s,[card.id]:true}));try{const run=await api('/runs','POST',{project_id:p.id,mode:'query',sql:card.sql,expected_release_id:card.release_id});const start=Date.now();while(Date.now()-start<190000){const r=await api('/runs/'+run.id);if(r.status==='completed'){setResults(old=>({...old,[card.id]:r.result}));await save({...b,cards:b.cards.map(c=>c.id===card.id?{...c,run_id:r.id}:c)});return}if(['failed','expired','cancelled'].includes(r.status))throw new Error(r.error?.message||r.status);await new Promise(resolve=>setTimeout(resolve,1000))}throw new Error('等待查询结果超时。可到会话历史查看任务状态。')}catch(e){message.error(e.message)}finally{setBusy(s=>({...s,[card.id]:false}))}};return <><div className="toolbar"><Select style={{width:240}} placeholder="选择看板" value={id} options={boards.map(b=>({label:b.name,value:b.id}))} onChange={setId}/><Button onClick={async()=>{const next=await api('/dashboards','POST',{project_id:p.id});setId(next.id);setBoards([...boards,next])}}>新建看板</Button>{b&&<><Button onClick={()=>{let name=b.name;Modal.confirm({title:'看板名称',content:<Input defaultValue={name} onChange={e=>name=e.target.value}/>,onOk:()=>save({...b,name})})}}>重命名</Button><Button danger onClick={()=>Modal.confirm({title:'删除看板？',onOk:async()=>{await api('/dashboards/'+b.id,'DELETE');setBoards(boards.filter(x=>x.id!==b.id));setId(undefined)}})}>删除</Button></>}</div>{b?.cards.length?<GridLayout className="card-grid" cols={12} rowHeight={50} width={1000} draggableHandle=".card-handle" layout={cardLayout(b.cards,b.layout)} onLayoutChange={layout=>{if(JSON.stringify(layout)!==JSON.stringify(b.layout))save({...b,layout}).catch(e=>message.error(e.message))}}>{b.cards.map(c=><div key={c.id} className="dashboard-card"><div className="card-handle">{c.title}</div><Space><Button loading={busy[c.id]} onClick={()=>refresh(c)}>刷新结果</Button><Button danger onClick={()=>save({...b,cards:b.cards.filter(x=>x.id!==c.id),layout:b.layout.filter(x=>x.i!==c.id)})}>移除</Button></Space>{c.release_id!==p.active_release_id&&<Alert type="warning" message="上下文已更新，需确认后使用新版本。" action={<Button onClick={()=>save({...b,cards:b.cards.map(x=>x.id===c.id?{...x,release_id:p.active_release_id}:x)})}>切换到当前版本</Button>}/ >}{results[c.id]?<Results result={results[c.id]} initialChart={c.chart}/>:<><Alert showIcon type="info" message={snapshotStatus[c.id]==='missing'
   ? '上次结果已过期或已删除，点击「刷新结果」重新查询。'
   : snapshotStatus[c.id]==='unavailable'
   ? '暂时无法取回上次结果，可点击「刷新结果」重新查询。'
   : c.run_id ? '正在读取上次结果…' : '点击「刷新结果」查看查询数据。'}/>
   <details><summary>保存的 SQL</summary><pre>{c.sql}</pre></details></>}</div>)}</GridLayout>:<div className="empty">从问答结果中点击“加入看板”，保存查询卡片。</div>}</>}
