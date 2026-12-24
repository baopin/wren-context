import {useRef,useState} from 'react';
import {Alert,Button,Input,Modal,Select,Space,Divider} from 'antd';
import {api} from './api';

const types:Record<string,string>={count:'记录数',mean:'分组均值',sum:'总额与扣减',period:'两个完整月',rate:'命中率'};
const statuses:Record<string,string>={draft:'待审批',approved:'已批准',superseded:'已替换',completed:'已完成',
  hit:'达到阈值',resolved:'回补后解除',expired:'已过期',cooldown:'冷却中',delayed:'同步待核实',normal:'未达阈值',
  queued:'等待复核',ready:'可回看',cancelled:'已取消',unconfirmed:'待核实',insufficient:'样本不足'};
const empty={definitions:[],findings:[],queue:[],actions:[],shares:[],incoming:[]};
type Field={name:string;label:string};
type Topic=Field&{dims:Field[];metrics:Field[];times:Field[]};
export default function Review({project,topics,onRun}:{project:any;topics:Topic[];onRun:(r:any)=>void}){
  const [open,show]=useState(false),[busy,lock]=useState(false),locked=useRef(false);
  const [state,set]=useState<any>(empty),[history,setHistory]=useState<any[]>([]);
  const [form,edit]=useState<Record<string,string>>({kind:'count'});
  const [error,fail]=useState(''),[info,tell]=useState(''),[preview,plan]=useState<any>(),[result,view]=useState<any>();
  const [tab,select]=useState('指标');
  const topic=topics.find(x=>x.name===form.model);
  const post=(a:string,b:any={})=>api('/projects/'+project.id+'/review/'+a,'POST',b,AbortSignal.timeout(12000));
  const change=(key:string,v:string)=>{edit(old=>key==='model'?{model:v,kind:'count'}:{...old,[key]:v});plan(undefined);fail('');};
  const field=(key:string,label:string,opts?:Field[],type='text')=>
    <label style={{display:'block',marginBottom:10}}>{label}
      {opts?<Select style={{width:'100%'}} aria-label={label} value={form[key]||undefined} allowClear disabled={busy}
        showSearch optionFilterProp="label" placeholder="请选择" onChange={v=>change(key,v||'')}
        options={opts.map(x=>({value:x.name,label:x.label||x.name}))}/>:
        <Input type={type} value={form[key]||''} disabled={busy} onChange={e=>change(key,e.target.value)}/>}</label>;
  const start=(name:string)=>{select(name);view(undefined);plan(undefined);fail('');tell('');};
  async function act(a:string,b:any={}){
    if(locked.current)return;
    locked.current=true;lock(true);fail('');tell('');view(undefined);plan(undefined);
    try{
      const out=a==='refresh'?null:await post(a,b);
      if(a==='preview'){plan({...out,body:b});return;}
      if(a==='run'){const run=await api('/runs/'+out.id);show(false);onRun(run);return;}
      if(a==='read'||a==='sources'||a==='review')view(out);
      else if(a==='cause')tell(out.reason);
      else if(a==='propose'){start('指标');tell('已提交草稿，批准前沿用原定义。');}
      else if(out)tell('已记录。'+(statuses[out.status]||''));
      const next=await post('state');
      set(next);setHistory((await post('history')).reverse());
    }catch(e:any){fail(e.message);if([403,404].includes(e.status)){set(empty);setHistory([]);}}
    finally{locked.current=false;lock(false);}
  }
  const current=state.definitions.filter((x:any)=>x.state==='approved');
  const propose=()=>{
    const options:any={kind:form.kind,model:form.model,dimension:form.dimension};
    const keys:Record<string,string[]>={count:[],period:['month','time','watermark'],mean:['metric','filter','excluded'],
      sum:['metric','deduct','filter','excluded'],rate:['flag','positive','negative','paired']};
    for(const k of [...(keys[form.kind]||[]),'where_field','where_value'])if(form[k])options[k]=form[k];
    const base=current.find((x:any)=>x.key===form.name?.trim().toLowerCase());
    act('propose',{name:form.name,aliases:(form.aliases||'').split(/[,，]/).map(s=>s.trim()).filter(Boolean),
      base:base?.id,reason:form.reason,unit:form.unit,options,release:project.active_release_id,source:form.source});
  };
  const useRun=(x:any)=>{edit({run:x.id,term:x.plan.metric_name,model:x.plan.selection.model,kind:x.plan.kind});start('复核');};
  const all=topics.filter(t=>t.dims.length);
  const btn=(label:string,fn:()=>void)=><Button disabled={busy} onClick={fn}>{label}</Button>;
  return <>
    <Button type="link" onClick={()=>{show(true);start('指标');act('refresh');}}>指标与复核</Button>
    <Modal title="指标与复核" open={open} width={720} onCancel={()=>!busy&&show(false)} footer={null} destroyOnClose>
      <Space wrap>{['指标','提议口径','历史','复核','关注'].map(x=><Button key={x} disabled={busy}
        type={x===tab?'primary':'default'} onClick={()=>{start(x);if(x==='提议口径')edit({kind:'count'});}}>{x}</Button>)}
        {btn('刷新',()=>act('refresh'))}</Space>
      <Divider/>
      {error&&<Alert type="error" showIcon message={error}/>}
      {info&&<Alert type="info" message={info}/>}
      {preview?<section>
        <h3>{preview.plan.metric_name} · v{preview.plan.revision}</h3>
        {preview.plan.previous&&<p>原范围　{preview.plan.previous}</p>}
        <p>本次范围　{preview.plan.scope}</p>
        <p>只读查询 1 次 · 本轮剩余 {preview.plan.remaining} 次（含本次）</p>
        <pre style={{whiteSpace:'pre-wrap',overflowWrap:'anywhere'}}>{preview.plan.sql}</pre>
        <Space>{btn('返回调整',()=>plan(undefined))}
          <Button type="primary" loading={busy} onClick={()=>act('run',{...preview.body,ticket:preview.ticket})}>批准并运行</Button></Space>
      </section>:<>
      {tab==='指标'&&<>
        {!state.definitions.length&&<p>暂无批准的指标。从“提议口径”选择字段和计算方式，请项目负责人复核。</p>}
        {state.definitions.map((x:any)=>{
          const old=current.find((i:any)=>i.key===x.key);
          return <section key={x.id} style={{marginTop:12}}>
            <strong>{x.name} · v{x.number} · {statuses[x.state]}</strong>
            <p>{x.description} · {x.unit}</p><p>依据　{x.reason} · 别名　{x.terms.join('、')}</p>
            {old&&x.state!=='approved'&&<p>当前批准版　{old.description} · {old.unit}</p>}
            {x.state==='approved'?<Space wrap>
              {btn('预览分析',()=>act('preview',{term:x.name}))}
              {x.options.kind==='rate'&&btn('仅看记录数前十组',()=>act('preview',{term:x.name,top:'10'}))}
              {btn('修订口径',()=>{start('提议口径');edit({...x.options,name:x.name,unit:x.unit,aliases:x.terms.filter((s:string)=>s!==x.key).join(',')});})}
            </Space>:state.owner&&btn(x.state==='draft'?'批准定义':'恢复此版',()=>act(x.state==='draft'?'approve':'rollback',{id:x.id,base:old?.id}))}
          </section>;
        })}
        <Divider/>{field('term','按批准名称或同义词查找')}{btn('查看口径和计划',()=>act('preview',{term:form.term}))}
        {state.owner&&<><Divider/>{field('target','候选项目 ID')}{btn('检查换源影响',()=>act('sources',{target:form.target}))}</>}
      </>}
      {tab==='提议口径'&&<>
        <p>仅使用当前发布的单表。每一行按一条记录计算。修改原指标时保留名称。</p>
        {field('model','分析对象',all)}{topic&&<>
          {field('dimension','分组',topic.dims)}
          {field('kind','计算方式',Object.keys(types).filter(k=>k==='count'||k==='rate'||(k==='period'?topic.times.length:topic.metrics.length)).map(name=>({name,label:types[name]})))}
          {['mean','sum'].includes(form.kind)&&<>{field('metric','数值',topic.metrics)}
            {form.kind==='sum'&&field('deduct','逐行扣减（可选，同单位、同周期）',topic.metrics)}
            {field('filter','排除字段（可选）',topic.dims)}{form.filter&&field('excluded','排除值')}</>}
          {form.kind==='period'&&<>{field('time','业务日期',topic.times)}{field('month','完整月',undefined,'month')}
            {field('watermark','完整同步至',undefined,'date')}</>}
          {form.kind==='rate'&&<>{field('flag','标签',topic.dims)}{field('positive','命中')}{field('negative','未命中')}
            {!!topic.metrics.length&&field('paired','同时比较均值（可选，单位填数值字段单位）',topic.metrics)}</>}
          {field('where_field','限定范围（可选）',topic.dims)}{form.where_field&&field('where_value','仅保留该值')}
          {field('name','指标名称')}{field('unit','单位')}{field('aliases','同义词（可选，逗号分隔）')}
          {field('reason','定义或纠错依据')}<Button type="primary" disabled={busy} onClick={propose}>提交草稿</Button>
        </>}
      </>}
      {tab==='历史'&&<>
        <p>历史保留当时定义。重新计算需再次批准，底层数据可能已经变化。</p>
        {history.map(x=><section key={x.id}>
          <h4>{x.plan.metric_name} · v{x.plan.revision} · {statuses[x.status]||x.status} {x.stale?' · 旧版':''}</h4>
          <p>{x.plan.scope}</p><Space wrap>
            {x.available&&btn('查看原结果',async()=>{try{const r=await api('/runs/'+x.id);show(false);onRun(r);}catch(e:any){fail(e.message);}})}
            {btn('按当前版重算',()=>act('preview',{term:x.plan.metric_name}))}
            {!x.stale&&x.available&&btn('跟进此结果',()=>useRun(x))}
          </Space><Divider/></section>)}
      </>}
      {tab==='复核'&&(!form.run?<p>请先在历史中选择一条已完成的分析。</p>:<>
        <h4>{form.term}</h4>
        {field('second','沿用范围，新增维度',topic?.dims||[])}{btn('预览拆分',()=>act('preview',{term:form.term,parent:form.run,second:form.second}))}
        {field('field','验证假设需要的字段')}{btn('核对现有证据',()=>act('cause',{run:form.run,field:form.field}))}
        <Divider/>{btn('纠正本次口径',()=>{const x=current.find((d:any)=>d.name===form.term);if(x){start('提议口径');edit({...x.options,name:x.name,unit:x.unit,source:form.run,aliases:x.terms.filter((a:string)=>a!==x.key).join(',')});}})}
        {field('recipient','接收人账号')}{btn('站内共享一天',()=>act('share',{run:form.run,recipient:form.recipient}))}
        {field('delay','提醒间隔（秒，最多一天）',undefined,'number')}{btn('安排站内复核',()=>act('queue',{run:form.run,delay:Number(form.delay)}))}
        {form.kind==='period'&&<>
          <Divider/>{field('month','新的复核月份',undefined,'month')}{field('watermark','同步至',undefined,'date')}
          {btn('预览新周期',()=>act('preview',{term:form.term,month:form.month,watermark:form.watermark}))}
          {state.owner&&<details><summary>配置并核对变化</summary>
            {field('direction','方向',[{name:'up',label:'增加'},{name:'down',label:'减少'}])}
            {['绝对变化下限','相对变化下限（%）','最小基数','有效秒数','冷却秒数'].map((x,i)=>
              <div key={x}>{field(['absolute','percent','minimum','ttl','cooldown'][i],x,undefined,'number')}</div>)}
            {btn('保存阈值',()=>act('rule',{term:form.term,direction:form.direction,absolute:Number(form.absolute),percent:Number(form.percent),
              minimum:Number(form.minimum),ttl:Number(form.ttl),cooldown:Number(form.cooldown)}))}
            {field('through','当前确认同步至',undefined,'date')}{btn('检查本次结果',()=>act('observe',{run:form.run,through:form.through}))}
          </details>}
          <details><summary>行动与回看</summary>
            {field('who','责任人')}{field('measure','措施')}{field('date','复核日',undefined,'date')}
            {btn('记录措施',()=>act('assign',{run:form.run,who:form.who,measure:form.measure,date:form.date}))}
            {field('external','外部干扰因素')}{state.actions.map((x:any)=><div key={x.id}>{btn('对比措施前后 · '+x.measure,()=>act('review',{id:x.id,run:form.run,external:form.external}))}</div>)}
          </details>
        </>}
      </>)}
      {tab==='关注'&&<>
        <p>站内提醒到期时自动复核权限与有效期。只读取已批准的结果，不重新查询数据源或向外发送。</p>
        {state.policy&&<details><summary>本组织新分析结果保留期 · {state.policy.days} 天</summary>
          <p>适用于本组织所有项目的新试点分析。已有结果按原到期时间清理。平台上限为 {state.policy.maximum} 天。</p>
          {field('days','保留天数',undefined,'number')}
          {btn('保存组织保留期',()=>act('retention',{days:Number(form.days)}))}
        </details>}
        {state.findings.map((f:any)=><p key={f.run}>{f.month} · {statuses[f.status]} · 同步至 {f.through} · {f.previous} → {f.current} · {f.history.length} 次检查记录</p>)}
        {state.actions.map((x:any)=><p key={x.id}>{x.who} · {x.measure} · {x.date}</p>)}
        {state.queue.map((x:any)=><p key={x.id}>{statuses[x.status]} {x.reason} {x.status==='queued'&&btn('取消提醒',()=>act('cancel',{id:x.id}))}</p>)}
        {state.shares.filter((x:any)=>!x.revoked).map((x:any)=><div key={x.id}>{btn('撤销共享 '+x.id.slice(-6),()=>act('revoke',{share:x.id}))}</div>)}
        {state.incoming.map((id:string)=><div key={id}>{btn('查看共享 '+id.slice(-6),()=>act('read',{share:id}))}</div>)}
      </>}
      {result?.impacts&&<><p>仅预览，不切换连接。</p>{result.impacts.map((x:any)=><p key={x.metric}>{x.metric} · {x.status} · {x.reports} 条历史</p>)}</>}
      {result?.note&&<p>{result.before} → {result.after} · 变化 {result.delta} · {result.external} · {result.note}</p>}
      {result?.rows&&<div style={{overflowX:'auto'}}><p>{result.plan.scope}</p><table><thead><tr>{result.columns.map((x:string,i:number)=><th key={i}>{x}</th>)}</tr></thead>
        <tbody>{result.rows.map((r:any[],i:number)=><tr key={i}>{r.map((x,j)=><td key={j}>{x??'—'}</td>)}</tr>)}</tbody></table>{result.notes.map((s:string)=><p key={s}>{s}</p>)}</div>}
      </>}
    </Modal>
  </>;
}
