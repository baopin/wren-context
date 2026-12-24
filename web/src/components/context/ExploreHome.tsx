import {useEffect,useRef,useState} from 'react';
import {Button,Select,Spin} from 'antd';
import {ArrowRightOutlined,ReloadOutlined,DeploymentUnitOutlined} from '@ant-design/icons';
import {api} from './api';
import FirstValue from './FirstValue';
import Review from './Review';

type Field={name:string;label:string};
type Detail=Field & {times:Field[];dims:Field[];metrics:Field[];links:string[]};
type Card={kind:string;question:string;why:string;fields:string[];model:string;related?:string};
type Summary={count:number;metrics:number;dims:number;links:number;topics:Field[];detail:Detail[];questions:Card[];fixed_analysis?:boolean;review_lab?:boolean};

export default function ExploreHome({project,sample,enabled,ask,review,modelAvailable,fixedBusy,onFixed}:{
  modelAvailable:boolean;fixedBusy:boolean;onFixed:(run:any)=>void;
  project:any;sample?:string;enabled:boolean;ask:(q:string)=>void;review:boolean
}){
  const heading=useRef<HTMLHeadingElement>(null);
  const returnFocus=useRef(false);
  const [topic,setTopic]=useState('');
  const [summary,setSummary]=useState<Summary>();
  const [kind,setKind]=useState('全部');
  const [page,setPage]=useState(0);
  const [attempt,reload]=useState(0);
  const [error,setError]=useState('');
  const [loading,setLoading]=useState(true);
  const [expanded,expand]=useState(false);
  const [slow,setSlow]=useState(false);
  useEffect(()=>{
    let active=true;
    setLoading(true);setError('');setSlow(false);setSummary(undefined);
    const controller=new AbortController();
    const warn=setTimeout(()=>setSlow(true),5000);
    const stop=setTimeout(()=>{
      active=false;controller.abort();setLoading(false);setError('概览加载超过 10 秒，已停止等待。请检查连接或手动重试。');
    },10000);
    const clear=()=>{clearTimeout(warn);clearTimeout(stop);};
    api('/projects/'+project.id+'/explore?release='+encodeURIComponent(project.active_release_id)+'&topic='+encodeURIComponent(topic),'GET',undefined,controller.signal)
      .then(value=>{if(active)setSummary(value);})
      .catch(e=>{if(active)setError(e.message||'无法读取已发布结构');})
      .finally(()=>{clear();if(active)setLoading(false);});
    return ()=>{active=false;clear();controller.abort();};
  },[project.id,project.active_release_id,project.connection_revision,topic,attempt]);
  useEffect(()=>{
    if(!loading&&returnFocus.current&&heading.current){
      heading.current.focus({preventScroll:true});
      returnFocus.current=false;
    }
  },[loading,summary]);
  if(error)return <div role="alert">{error} {topic&&<Button onClick={()=>{setTopic('');setPage(0);setKind('全部');expand(false);}}>全部主题</Button>} <Button onClick={()=>reload(attempt+1)}>重新读取</Button></div>;
  if(!summary)return <div className="explore-wait" role="status"><Spin size="small"/> {slow?'正在等待概览，可先使用上方输入框，或检查数据连接。':'正在读取可见模型'}</div>;
  const filtered=summary.questions.filter(q=>kind==='全部'||q.kind===kind);
  const shown=expanded?filtered:filtered.slice(page*3,page*3+3);
  const label=(t:Field)=>t.name===t.label?t.label:t.label+' · '+t.name;
  const fields=(values:Field[])=>values.map(t=>t.label).join('、');
  const changeTopic=(name:string)=>{if(topic!==name){returnFocus.current=true;setLoading(true);}setTopic(name);setPage(0);setKind('全部');expand(false);};
  const kinds=['全部',...Array.from(new Set(summary.questions.map(q=>q.kind)))];
  return <section className="explore" aria-label="智能数据探索" aria-busy={loading}>
    <div className="explore-head">
      <div><h3 ref={heading} tabIndex={-1}><DeploymentUnitOutlined/> 数据概览{topic?' · '+(summary.topics.find(t=>t.name===topic)?.label||topic):''}</h3>
        <span>{summary.count} 个可见模型 · {summary.metrics} 个数值字段 · {summary.dims} 个分类字段 · {summary.links} 条关系</span>
      </div>
      <Select aria-label="选择数据主题" showSearch optionFilterProp="label" value={topic} onChange={changeTopic}
        options={[{value:'',label:'全部主题'},...summary.topics.map(t=>({value:t.name,label:label(t)}))]} />
    </div>
    {!loading&&<>
      <div className="explore-topics">
        {topic&&<button type="button" onClick={()=>changeTopic('')} aria-label="全部主题">全部主题</button>}
        {summary.detail.map(t=><button key={t.name} type="button" aria-pressed={t.name===topic} title={t.name}
          onClick={()=>changeTopic(t.name===topic?'':t.name)}>{t.label}</button>)}
      </div>
      <details className="explore-details">
        <summary>查看字段和关联依据{!topic&&summary.count>summary.detail.length?'（主要模型）':''}</summary>
        <p>仅依据当前发布的结构。数据截至时间尚未核实，完整周期需先确认同步日期。</p>
        {summary.detail.map(t=><div key={t.name}><strong>{label(t)}</strong>
          {!!t.metrics.length&&<div>可统计数值　{fields(t.metrics)}</div>}
          {!!t.dims.length&&<div>可按这些字段分组　{fields(t.dims)}</div>}
          {!!t.times.length&&<div>时间　{fields(t.times)}</div>}
          {t.links.map((link,i)=><div key={i}>{link}</div>)}
          {!t.links.length&&<div>未发现可用的已发布关系</div>}
        </div>)}
      </details>
      {summary.fixed_analysis&&<FirstValue key={topic} project={project} detail={summary.detail}
        disabled={fixedBusy} onRun={onFixed} available={modelAvailable}/>}
      {summary.review_lab&&<Review key={[project.id,project.active_release_id,topic].join(':')} project={project} topics={summary.detail} onRun={onFixed}/>}
      {(!summary.fixed_analysis||modelAvailable)&&<>
      <div className="explore-heading">
        <h3>试着问问{sample?' · '+sample+' 示例':''}</h3>
        {filtered.length>3&&!expanded&&<button type="button" onClick={()=>setPage((page+1)%Math.ceil(filtered.length/3))}><ReloadOutlined/> 换一批</button>}
      </div>
      <div className="explore-filter" aria-label="分析方向">{kinds.map(item=>
        <button type="button" key={item} aria-pressed={kind===item} onClick={()=>{setKind(item);setPage(0);expand(false);}}>{item}</button>)}</div>
      {shown.map(q=>{
        const source=q.model+(q.fields.length?' · '+q.fields.join('、'):'');
        const detail=q.question+'（依据模型 '+q.model+(q.fields.length?'，使用字段 '+q.fields.join('、'):'')+'）';
        return <article key={q.model+'-'+detail} className="explore-row">
          <span>{q.kind}</span>
          <div><button type="button" disabled={!enabled} onClick={()=>ask(detail)}>{q.question}</button>
            <div>{q.why}</div>
            <small title={source}>{source}</small>
          </div>
          <button type="button" disabled={!enabled} aria-label={'提问 '+q.question} title={review?'生成待审计划':'开始提问'} onClick={()=>ask(detail)}><ArrowRightOutlined/></button>
        </article>;
      })}
      {!shown.length&&<p>当前范围没有通过结构校验的问题，请检查已发布字段或切换主题。</p>}
      <div className="explore-foot">
        <span>{enabled?(review?'点击生成待审计划':'点击提问'):'请检查模型、任务状态或已选附件和技能'} · 基于已发布结构，未扫描数据</span>
        {filtered.length>3&&<button type="button" onClick={()=>{expand(!expanded);setPage(0);}}>{expanded?'收起':'查看全部 '+filtered.length+' 个问题'}</button>}
      </div>
      </>}
    </>}
    {loading&&<Spin size="small"/>}
  </section>;
}
