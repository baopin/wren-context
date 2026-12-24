import {useEffect,useState} from 'react';
import {Alert,Button,Checkbox,Collapse,Input,Spin,Table} from 'antd';
import {ArrowLeftOutlined,SearchOutlined} from '@ant-design/icons';
import {getColumnTypeIcon} from '@/utils/columnType';
import {api} from './api';
import {displayName} from './diagram';
import {completeRelation,RelationInputs,type RelationDraft} from './ModelingForms';

export type ModelingRoute='modeling'|'recommend-semantics'|'recommend-relationships';
const assistantDoc='https://docs.getwren.ai/cp/guide/modeling/modeling-ai-assistant';
const examples=[
  ['大学','此数据集用于追踪学生选课、成绩与 GPA 计算，以监控学业表现，并找出需要加强学生辅导的方面。'],
  ['电子商务','此数据集包含历史价格信息、折扣率与促销活动，可支持动态定价策略、促销成效分析与竞争定价评估。'],
  ['人力资源','此数据集追踪职位发布、应聘者资料、面试流程与录用结果，可支持招聘策略优化、到岗时间分析与人才来源成效评估。'],
];
type Suggestion={key:string;description?:string;columns:Record<string,string>};
type Props={project:any;admin:boolean;canEdit:boolean;route:ModelingRoute;back:()=>void;reload:()=>Promise<void>};

function LearnMore({title}:{title:string}){
  return <span>了解更多：<a href={assistantDoc} target="_blank" rel="noreferrer">建模 AI 助理 / {title}</a></span>;
}

function Semantics({project,back,reload}:Props){
  const [step,setStep]=useState(0),[search,setSearch]=useState('');
  const [selected,setSelected]=useState<string[]>([]);
  const [prompt,setPrompt]=useState(''),[examplesOpen,setExamplesOpen]=useState(true);
  const [results,setResults]=useState<Suggestion[]>([]),[expanded,setExpanded]=useState<string[]>([]);
  const [generating,setGenerating]=useState(false),[saving,setSaving]=useState(false),[error,setError]=useState('');
  const [revision,setRevision]=useState(project.draft_revision);
  const visible=project.models.filter(m=>(m.key+' '+displayName(m.definition)).toLowerCase().includes(search.trim().toLowerCase()));
  const visibleKeys=visible.map(m=>m.key);
  const selectedVisible=visibleKeys.filter(key=>selected.includes(key));
  const endpoint='/projects/'+project.id+'/modeling/recommend-semantics';

  async function generate(){
    setGenerating(true);setError('');
    const keys=project.models.filter(m=>selected.includes(m.key)).map(m=>m.key);
    const next:Suggestion[]=[];
    try{
      // Limit concurrent provider calls on a multi-model selection.
      for(let i=0;i<keys.length;i+=2){
        const received=await Promise.allSettled(keys.slice(i,i+2).map(model=>api(endpoint,'POST',{model,prompt,base_revision:revision})));
        const failure=received.find(value=>value.status==='rejected');
        if(failure?.status==='rejected')throw failure.reason;
        for(const request of received)if(request.status==='fulfilled')next.push(request.value);
      }
      setResults(next);setExpanded(keys);setExamplesOpen(false);
    }catch(e){setError(e.message);}finally{setGenerating(false);}
  }

  function edit(key:string,description:string,column?:string){
    setResults(current=>current.map(item=>item.key!==key?item:column?
      {...item,columns:{...item.columns,[column]:description}}:{...item,description}));
  }

  async function save(){
    setSaving(true);setError('');
    try{await api(endpoint,'PUT',{models:results,base_revision:revision});await reload();back();}
    catch(e){setError(e.message);}finally{setSaving(false);}
  }

  return <section className="modeling-recommend-card">
    <div className="modeling-recommend-content">
      <h1>{step?'生成语义':'选择模型'}</h1>
      {error&&<Alert showIcon type="error" message={error}/>}
      {!step?<>
        <p>良好的语义能提升 AI 理解与查询数据的能力。选择要用 AI 生成语义的模型。建模 AI 助理将协助你创建语义，提升 AI 理解与查询数据的能力。<br/><LearnMore title="生成语义"/></p>
        <div className="modeling-recommend-search"><Input aria-label="在此搜索" placeholder="在此搜索" allowClear
          prefix={<SearchOutlined/>} value={search} onChange={event=>setSearch(event.target.value)}/>
          <span>{selected.length}/{project.models.length} 个模型</span></div>
        <Table size="middle" rowKey="key" dataSource={visible} pagination={false}
          rowSelection={{selectedRowKeys:selected,preserveSelectedRowKeys:true,onChange:keys=>setSelected(keys as string[]),
            columnTitle:<Checkbox aria-label="选择所有模型" checked={Boolean(visible.length)&&selectedVisible.length===visible.length}
              indeterminate={selectedVisible.length>0&&selectedVisible.length<visible.length} disabled={!visible.length}
              onChange={event=>setSelected(event.target.checked?Array.from(new Set([...selected,...visibleKeys])):
                selected.filter(key=>!visibleKeys.includes(key)))}/>,
            getCheckboxProps:m=>({name:m.key,'aria-label':displayName(m.definition)})}}
          columns={[{title:'模型名称',render:(_,m)=>displayName(m.definition)}]}/>
      </>:<>
        <label htmlFor="modeling-purpose">用户提示词</label>
        <p>请提供一段简短描述说明你的数据集用途，帮助 AI 更好地理解你的数据。建模 AI 助理会利用这些信息生成更贴切的语义。</p>
        <form className="modeling-purpose-row" onSubmit={event=>{event.preventDefault();if(prompt.trim()&&!generating)void generate();}}>
          <Input id="modeling-purpose" placeholder="这个数据集用于……" maxLength={4000} value={prompt}
            onChange={event=>setPrompt(event.target.value)}/>
          <Button type={results.length?'default':'primary'} htmlType="submit" loading={generating} disabled={!prompt.trim()||saving}>
            {results.length?'重新生成':'生成'}</Button>
        </form>
        <Collapse activeKey={examplesOpen?['examples']:[]} onChange={keys=>setExamplesOpen(keys.includes('examples'))}>
          <Collapse.Panel key="examples" header="示例提示词">
            <p>以下是我们根据一些真实数据集提供的示例提示词。</p>
            <div className="modeling-examples">{examples.map(([title,value])=><button type="button" key={title} onClick={()=>setPrompt(value)}>
              <strong>{title}</strong><span>{value}</span></button>)}</div>
          </Collapse.Panel>
        </Collapse>
        {results.length>0&&<section aria-label="已生成的语义" className="modeling-suggestion">
          <header><h2>已生成的语义</h2><Button type="link" onClick={()=>setExpanded(expanded.length?[]:results.map(item=>item.key))}>
            {expanded.length?'全部收起':'全部展开'}</Button></header>
          <p>请检视 AI 生成的语义。</p>
          <div className="modeling-suggestion-label"><span>模型名称</span><span>列</span></div>
          <Collapse activeKey={expanded} onChange={keys=>setExpanded(Array.isArray(keys)?keys:[keys])}>
            {results.map(item=>{
              const model=project.models.find(m=>m.key===item.key)?.definition;
              const columns=(model?.columns||[]).filter(c=>!c.relationship);
              return <Collapse.Panel key={item.key} header={displayName(model)||item.key} extra={columns.length+' 列'}>
                <dl className="modeling-metadata-pair"><div><dt>名称</dt><dd>{item.key}</dd></div><div><dt>别名</dt><dd>{displayName(model)}</dd></div></dl>
                <label>描述<Input.TextArea aria-label={item.key+' 描述'} autoSize maxLength={6000}
                  value={item.description??model?.properties?.description??''} onChange={event=>edit(item.key,event.target.value)}/></label>
                <h4>列 {columns.length}</h4>
                <Table size="small" rowKey="name" pagination={false} dataSource={columns} columns={[
                  {title:'名称',dataIndex:'name',ellipsis:true,width:'22%'},{title:'别名',width:'22%',ellipsis:true,render:(_,c)=>displayName(c)},
                  {title:'类型',width:'18%',render:(_,c)=><>{getColumnTypeIcon({type:c.type})} {c.type}</>},
                  {title:'描述',render:(_,c)=><Input.TextArea aria-label={c.name+' 描述'} autoSize maxLength={6000}
                    value={item.columns[c.name]??c.properties?.description??''} onChange={event=>edit(item.key,event.target.value,c.name)}/>},
                ]}/>
              </Collapse.Panel>;
            })}
          </Collapse>
        </section>}
      </>}
    </div>
    <footer>{step?<><Button icon={<ArrowLeftOutlined/>} onClick={()=>setStep(0)} disabled={saving||generating}>返回</Button>
      <Button type="primary" disabled={!results.length||generating} loading={saving} onClick={save}>保存</Button></>:
      <Button type="primary" disabled={!selected.length} onClick={()=>{setRevision(project.draft_revision);setResults([]);setError('');setStep(1);}}>下一步</Button>}</footer>
  </section>;
}

function Relationships({project,back,reload}:Props){
  const revision=project.draft_revision;
  const [suggestions,setSuggestions]=useState<RelationDraft[]>([]);
  const [selected,setSelected]=useState<number[]>([]);
  const [loading,setLoading]=useState(true),[saving,setSaving]=useState(false),[error,setError]=useState('');
  const [attempt,setAttempt]=useState(0);
  useEffect(()=>{
    let active=true;
    setLoading(true);setError('');
    api('/projects/'+project.id+'/modeling/recommend-relationships','POST',{base_revision:revision})
      .then(({relationships})=>{if(active){setSuggestions(relationships);setSelected(relationships.map((_,i)=>i));}})
      .catch(e=>{if(active)setError(e.message);}).finally(()=>{if(active)setLoading(false);});
    return ()=>{active=false;};
  },[project.id,revision,attempt]);
  async function save(){
    setSaving(true);setError('');
    try{
      await api('/projects/'+project.id+'/modeling/relationships','PUT',{base_revision:revision,
        relationships:selected.map(i=>suggestions[i])});await reload();back();
    }catch(e){setError(e.message);}finally{setSaving(false);}
  }
  return <section className="modeling-recommend-card">
    <div className="modeling-recommend-content">
      <h1>生成关系</h1>
      <p>建模 AI 助理将使用 AI 找出模型之间可能存在的关系。<br/>
        请检视建议的关系，并在保存到数据模型前进行调整。<br/><LearnMore title="生成关系"/></p>
      {loading?<div className="modeling-recommend-loading"><Spin aria-label="正在生成关系"/></div>:
        error?<Alert showIcon type="error" message={error} action={!suggestions.length&&<Button onClick={()=>setAttempt(n=>n+1)}>重新生成</Button>}/>:
        !suggestions.length?<Alert showIcon type="info" message="没有其他推荐的关系" description="目前没有推荐任何关系。"/>:null}
      <div className="modeling-relationship-suggestions">{suggestions.map((item,index)=><section key={index}>
        <Checkbox checked={selected.includes(index)} onChange={event=>setSelected(current=>event.target.checked?[...current,index]:current.filter(i=>i!==index))}>
          {item.from_model} → {item.to_model}</Checkbox>
        <RelationInputs models={project.models} value={item} onChange={value=>setSuggestions(current=>current.map((row,i)=>i===index?value:row))}/>
      </section>)}</div>
    </div>
    <footer><Button onClick={back}>取消并返回</Button><Button type="primary" loading={saving}
      disabled={!selected.length||selected.some(index=>!completeRelation(suggestions[index]))} onClick={save}>保存</Button></footer>
  </section>;
}

export default function ModelingRecommendations(props:Props){
  return <div className="modeling-recommend"><div className="modeling-recommend-inner">
    <Button type="link" icon={<ArrowLeftOutlined/>} onClick={props.back}>返回建模页面</Button>
    {props.route==='recommend-semantics'&&props.canEdit?<Semantics {...props}/>:
      props.route==='recommend-relationships'&&props.admin?<Relationships {...props}/>:
        <Alert showIcon type="info" message="当前角色无法使用此建模操作。"/>}
  </div></div>;
}
