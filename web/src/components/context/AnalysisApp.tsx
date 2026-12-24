import {useState} from 'react';
import {Button,Input,InputNumber,Select,Space,Switch,Tabs,Typography} from 'antd';
import Results,{ChartPresentation} from './Results';

export type Panel={id:string;title:string;sql:string;planned_sql?:string;kind:string;result?:any};
export type Presentation={title:string;subtitle:string;theme:'light'|'dark';labels:Record<string,string>;charts?:Record<string,ChartPresentation>};
export type Dates={start:string;end:string}|{reset:true};
export default function AnalysisApp({data,id,busy,onFilter,onSave}:{data:{app_title:string;panels:Panel[];filterable:boolean;dates?:{start:string;end:string};presentation?:Presentation};
  id:string;busy:boolean;onFilter:(values:Dates)=>void;onSave:(presentation:Presentation)=>void}) {
  const [start,setStart]=useState(data.dates?.start || '');
  const [end,setEnd]=useState(data.dates?.end || '');
  const defaults=data.presentation || {title:data.app_title,subtitle:'',theme:'light' as const,labels:{}};
  const [saved,setSaved]=useState<Presentation>(defaults);
  const [draft,setDraft]=useState<Presentation>(defaults);
  const [showStyle,setShowStyle]=useState(false);
  const [selected,setSelected]=useState<string>();
  const panel=data.panels.find(item=>item.id===selected);
  const standard={color:'#1677ff',labels:false,limit:250};
  const currentChart=panel ? draft.charts?.[panel.id] || standard : standard;
  const editChart=(values:Partial<ChartPresentation>)=>{
    if(panel)setDraft({...draft,charts:{...draft.charts,[panel.id]:{...currentChart,...values}}});
  };
  return <section aria-label="GenBI 应用预览">
    <div className={'analysis-app-preview'+(draft.theme==='dark'?' analysis-app-dark':'')}>
    <h3>{draft.title}</h3>{draft.subtitle && <p>{draft.subtitle}</p>}
    <Space wrap>
      <Button onClick={()=>setShowStyle(value=>!value)}>样式</Button>
      <Select aria-label="选取应用组件" placeholder="选取组件" allowClear value={selected} onChange={setSelected}
        options={data.panels.map(item=>({value:item.id,label:draft.labels[item.id] || item.title}))}/>
      <Button onClick={()=>setDraft(saved)}>放弃修改</Button>
      <Button disabled={!draft.title.trim() || Boolean(panel && !((draft.labels[panel.id] ?? panel.title).trim()))}
        onClick={()=>{setSaved(draft);setShowStyle(false);setSelected(undefined);}}>保存预览更改</Button>
    </Space>
    {showStyle && <Space wrap>
      <Input aria-label="应用标题" value={draft.title} maxLength={120} onChange={e=>setDraft({...draft,title:e.target.value})}/>
      <Input aria-label="应用说明" value={draft.subtitle} maxLength={200} onChange={e=>setDraft({...draft,subtitle:e.target.value})}/>
      <Select aria-label="应用主题" value={draft.theme} onChange={theme=>setDraft({...draft,theme})}
        options={[{value:'light',label:'浅色'},{value:'dark',label:'深色'}]}/>
    </Space>}
    {panel && <Input aria-label="组件标题" value={draft.labels[panel.id] ?? panel.title} maxLength={120}
      onChange={e=>setDraft({...draft,labels:{...draft.labels,[panel.id]:e.target.value}})}/>}
    {panel && ['bar','line'].includes(panel.kind) && <Space wrap>
      <label>颜色 <Select aria-label="图表颜色" value={currentChart.color} onChange={color=>editChart({color})}
        options={[['#1677ff','蓝色'],['#16876a','绿色'],['#7c3aed','紫色'],['#c45b2d','橙色']].map(([value,label])=>({value,label}))}/></label>
      <label>显示数值 <Switch aria-label="显示图表数值" checked={currentChart.labels} onChange={labels=>editChart({labels})}/></label>
      <label>最多显示 <InputNumber aria-label="图表最大行数" min={1} max={250} precision={0} value={currentChart.limit}
        onChange={limit=>{if(typeof limit==='number')editChart({limit});}}/></label>
    </Space>}

    {data.filterable && <Space wrap>
      <label>起始日期 <Input aria-label="起始日期" type="date" value={start} onChange={e=>setStart(e.target.value)}/></label>
      <label>结束日期（不含） <Input aria-label="结束日期" type="date" value={end} onChange={e=>setEnd(e.target.value)}/></label>
      <Button disabled={busy || !start || !end || end<=start} onClick={()=>onFilter({start,end})}>应用日期筛选</Button>
      <Button disabled={busy || !data.dates} onClick={()=>onFilter({reset:true})}>清除筛选</Button>
    </Space>}
    <Tabs items={[
      {key:'preview',label:'预览',children:data.panels.map((panel,index)=>panel.result && <section key={panel.id} className="panel">
        <h4>{draft.labels[panel.id] || panel.title}</h4>
        {panel.kind==='kpi' && <Typography.Title level={3}>{String(panel.result.rows[0]?.[0] ?? '—')}</Typography.Title>}
        <Results result={panel.result} initialChart={panel.result.chart_suggestion} chartPresentation={draft.charts?.[panel.id]}/>
        <Button href={'/api/runs/'+id+'/export?panel='+index}>导出组件 CSV</Button>
      </section>)},
      {key:'code',label:'组件定义',children:data.panels.map(panel=><details key={panel.id}><summary>{panel.title} · {panel.kind}</summary>
        <pre>{panel.result?.sql || panel.sql}</pre><pre>{panel.result?.planned_sql || panel.planned_sql}</pre>
      </details>)},
    ]}/>
    </div>
    <Space wrap><Button disabled={busy || !draft.title.trim() || Object.values(draft.labels).some(label=>!label.trim())} onClick={()=>onSave(draft)}>保存为产物</Button>
      <Button href={'/api/runs/'+id+'/report'}>下载报告</Button></Space>
  </section>;
}
