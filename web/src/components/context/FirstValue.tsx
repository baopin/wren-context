import {useRef,useState} from 'react';
import {Alert,Button,Input,Modal,Select} from 'antd';
import {api} from './api';

type Field={name:string;label:string};
type Topic=Field&{dims:Field[];metrics:Field[];times:Field[];links:string[]};
type Options=Record<string,string>;

function defaults(t:Topic):Options{
  return {model:t.name,dimension:t.dims[0]?.name||'',kind:t.metrics.length?'mean':'count',
    metric:t.metrics[0]?.name||'',time:t.times[0]?.name||''};
}

export default function FirstValue({project,detail,available,disabled,onRun}:{
  project:any;detail:Topic[];available:boolean;disabled:boolean;onRun:(run:any)=>void;
}){
  const topics=detail.filter(t=>t.dims.length);
  const [form,setForm]=useState<Options>(()=>topics.length?defaults(topics[0]):{});
  const [open,setOpen]=useState(false);
  const [pending,setPending]=useState(false);
  const [error,setError]=useState('');
  const [draft,setDraft]=useState<any>();
  const locked=useRef(false);
  const t=topics.find(m=>m.name===form.model);
  const reset=()=>{setError('');setDraft(undefined);};
  const change=(k:string,v:string)=>{
    reset();
    if(k==='model')setForm(defaults(topics.find(m=>m.name===v)!));
    else if(k==='kind'&&t)setForm({...defaults(t),dimension:form.dimension,kind:v});
    else setForm({...form,[k]:v});
  };
  const field=(key:string,label:string,items?:Field[],optional=false,type='text')=>
    <label style={{display:'block',marginBottom:12}}>{label}
      {items?<Select style={{width:'100%'}} aria-label={label} disabled={pending} value={form[key]||undefined}
        onChange={v=>change(key,v||'')} allowClear={optional} placeholder="请选择"
        options={items.map(x=>({value:x.name,label:x.label===x.name?x.name:x.label+' · '+x.name}))}/>:
        <Input type={type} maxLength={250} disabled={pending} value={form[key]||''} onChange={e=>change(key,e.target.value)}/>}
    </label>;
  async function proceed(){
    if(locked.current||disabled)return;
    locked.current=true;setPending(true);setError('');
    const action=draft?'run':'preview';
    try{
      const result=await api('/projects/'+project.id+'/first/'+action,'POST',
        {options:form,release:project.active_release_id,ticket:draft?.ticket},AbortSignal.timeout(10000));
      if(action==='preview')setDraft(result);
      else{setOpen(false);onRun(result);}
    }catch(e:any){
      if(e.status===409)setDraft(undefined);
      setError(e.name==='TimeoutError'?'请求超时，请核对历史记录。':e.message);
    }finally{locked.current=false;setPending(false);}
  }
  const kinds=[{value:'count',label:'记录数分布'},{value:'rate',label:'已标注命中率与全量占比'}];
  if(t?.metrics.length)kinds.unshift({value:'mean',label:'分组均值与有效样本量'});
  if(t?.times.length)kinds.push({value:'period',label:'两个完整月的记录数变化与贡献'});
  return <div className="explore-details">
    {!available&&<p>尚无可用推理模型，生成式提问暂不可用。仍可查看结构和运行固定分析。</p>}
    {t?<><Button disabled={disabled} onClick={()=>{reset();setOpen(true);}}>按字段分析</Button>
      <span>　{t.times.length?'核对完整周期变化或比较分组，定位值得跟进的差异。':'比较分组和样本量。缺少日期，暂不判断趋势。'}</span>
      <Modal title="按字段分析" open={open} onCancel={()=>!pending&&setOpen(false)} maskClosable={false}
        okText={draft?'批准并运行':'预览分析计划'} onOk={proceed} confirmLoading={pending}
        cancelText="取消" okButtonProps={{disabled:disabled}} destroyOnClose>
        <p>单表分析 · 1 条只读查询 · 本地计算 · 不向模型发送数据</p>
        {draft?<><h4>{draft.plan.question}</h4><p>{draft.plan.scope}</p>
          <pre style={{whiteSpace:'pre-wrap',overflowWrap:'anywhere'}}>{draft.plan.sql}</pre>
          <p>请确认字段定义、记录粒度与筛选条件。计划 10 分钟内有效。</p>
          <Button disabled={pending} onClick={reset}>调整条件</Button></>:<>
          {field('model','数据主题',topics)}
          <p>{t.links.length?'仅对当前模型统计。跨表前需核实键和关联方向。':'没有确认的关联键和基数，仅使用当前表。'}</p>
          <label>分析方式<Select style={{width:'100%',marginBottom:12}} aria-label="分析方式" disabled={pending}
            options={kinds} value={form.kind} onChange={v=>change('kind',v)}/></label>
          {field('dimension','分组字段',t.dims)}
          {t.dims.length>1&&field('second','第二分组（可选）',t.dims.filter(v=>v.name!==form.dimension),true)}
          {field('expected','预期首列分组（可选，多个值用 | 分隔）')}
          {form.kind==='mean'&&<>
            {t.metrics.length>1&&<p>多个数值字段可能代表不同口径。请选择准确的原始字段，业务定义不明时请先核实。</p>}
            {field('metric','数值字段',t.metrics)}
            {field('filter','排除规则字段（可选）',t.dims,true)}
            {form.filter&&field('excluded','要排除的分类值')}
          </>}
          {form.kind==='period'&&<>
            <p>请确认时间字段按项目时区记录，两个自然月均已完整同步。未满月可改用分组比较。</p>
            {field('time','业务时间',t.times)}
            {field('month','对比月份（与前一个月比较）',undefined,false,'month')}
            {field('watermark','数据已完整同步至（含当天）',undefined,false,'date')}
          </>}
          {form.kind==='rate'&&<>
            {field('flag','标注字段',t.dims)}
            {field('positive','命中值')}{field('negative','未命中值')}
            <p>其他值及空值均计为未知。合并命中率按每条已标注记录计算，组均值给每个有标注的组相同权重。结果同时列出两种算法及全量占比。</p>
          </>}
        </>}
        {error&&<Alert type="error" message={error} showIcon/>}
      </Modal></>:<p>当前模型缺少可分组字段。请选择其他主题，或请管理员确认分类字段。</p>}
  </div>;
}
