import {useEffect,useState} from 'react';
import {Alert,Button,Dropdown,Form,Input,Modal,Select,Transfer} from 'antd';
import {DownOutlined,LinkOutlined} from '@ant-design/icons';
import {api} from './api';
import {displayName} from './diagram';

export const relationTypes={
  ONE_TO_ONE:'一对一',ONE_TO_MANY:'一对多',MANY_TO_ONE:'多对一',MANY_TO_MANY:'多对多',
};
export type RelationDraft={
  name?:string;from_model?:string;from_column?:string;to_model?:string;to_column?:string;join_type?:string;
};
const typeOptions=Object.entries(relationTypes).map(([value,label])=>({value,label}));
const fieldOptions=(model:any)=>(model?.definition?.columns||[]).filter(c=>!c.relationship&&!c.is_calculated)
  .map(c=>({value:c.name,label:displayName(c)}));

export function RelationInputs({models,value,onChange,lockSource=false}:{
  models:any[];value:RelationDraft;onChange:(value:RelationDraft)=>void;lockSource?:boolean;
}){
  const modelOptions=models.map(m=>({value:m.key,label:displayName(m.definition)}));
  return <div className="modeling-structured-form">
    <div role="group" aria-label="从"><div className="modeling-field-label">从</div><div className="modeling-relation-row">
      <Select aria-label="来源模型" disabled={lockSource} placeholder="模型" value={value.from_model} options={modelOptions}
        onChange={from_model=>onChange({...value,from_model,from_column:undefined,
          ...(from_model===value.to_model?{to_model:undefined,to_column:undefined}:{})})}/>
      <Select aria-label="来源字段" autoFocus={lockSource} placeholder="字段" value={value.from_column}
        options={fieldOptions(models.find(m=>m.key===value.from_model))}
        onChange={from_column=>onChange({...value,from_column})}/>
    </div></div>
    <div role="group" aria-label="到"><div className="modeling-field-label">到</div><div className="modeling-relation-row">
      <Select aria-label="目标模型" placeholder="模型" value={value.to_model}
        options={modelOptions.filter(m=>m.value!==value.from_model)}
        onChange={to_model=>onChange({...value,to_model,to_column:undefined})}/>
      <Select aria-label="目标字段" disabled={!value.to_model} placeholder="字段" value={value.to_column}
        options={fieldOptions(models.find(m=>m.key===value.to_model))}
        onChange={to_column=>onChange({...value,to_column})}/>
    </div></div>
    <div><div className="modeling-field-label">类型</div><Select aria-label="关系类型" placeholder="选择关系类型"
      value={value.join_type} options={typeOptions} onChange={join_type=>onChange({...value,join_type})}/></div>
  </div>;
}
export const completeRelation=(row:RelationDraft)=>Boolean(row.from_model&&row.from_column&&row.to_model&&row.to_column&&row.join_type);
export function RelationDialog({project,initial,save,close}:any){
  const [value,setValue]=useState<RelationDraft>(initial);
  const [busy,setBusy]=useState(false),[error,setError]=useState('');
  return <Modal centered width={680} open title={value.name?'编辑关系':'新建关系'} okText="提交" cancelText="取消"
    okButtonProps={{disabled:!completeRelation(value)}} confirmLoading={busy} onCancel={close}
    onOk={async()=>{
      setBusy(true);setError('');
      try{await save(value);}catch(e){setError(e.message);}finally{setBusy(false);}
    }}>
    {error&&<Alert showIcon type="error" message={error}/>}
    <RelationInputs models={project.models} value={value} onChange={setValue} lockSource={!value.name}/>
  </Modal>;
}

const expressionGroups=[
  {label:'聚合函数',items:[
    ['avg','平均值','返回该列所有值的平均值。'],
    ['count','计数','返回该列非空值的数量。'],
    ['max','最大值','返回该列的最大值。'],
    ['min','最小值','返回该列的最小值。'],
    ['sum','求和','返回该列所有值的总和。'],
  ]},
  {label:'数学函数',items:[
    ['abs','绝对值','返回数值的绝对值。'],
    ['cbrt','立方根','返回数值的立方根。'],
    ['ceil','向上取整','返回大于或等于该值的最小整数。'],
    ['exp','指数','返回自然常数 e 的指定次幂。'],
    ['floor','向下取整','返回小于或等于该值的最大整数。'],
    ['ln','自然对数','返回数值的自然对数。'],
  ]},
];
const functions=expressionGroups.flatMap(group=>group.items);
const sqlName=(name:string)=>'"'+name.replace(/"/g,'""')+'"';
const numeric=/^(u?(?:tiny|small|big|huge)?int(?:eger|[248])?|smallserial|serial|bigserial|decimal|numeric|real|double( precision)?|float[48]?)(?:\s*\(|$)/i;
export function CalculatedDialog({item,existing,save,close}:any){
  const columns=(item.definition.columns||[]).filter(c=>!c.is_calculated&&!c.relationship);
  const parsed=existing?.expression?.match(/^([A-Za-z]+)\("((?:[^"]|"")+)"\)$/);
  const [method,setMethod]=useState(parsed&&functions.some(([id])=>id===parsed[1])?parsed[1]:'');
  const [column,setColumn]=useState(parsed?.[2]?.replace(/""/g,'"'));
  const [name,setName]=useState(existing?.name||''),[hovered,setHovered]=useState(method||'avg');
  const [raw,setRaw]=useState(!parsed||!method?existing?.expression||'':'');
  const [type,setType]=useState(existing?.type||'decimal');
  const [open,setOpen]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState('');
  const chosen=functions.find(([id])=>id===method);
  const preview=functions.find(([id])=>id===hovered);
  const candidates=columns.filter(c=>['min','max','count'].includes(method)||numeric.test(c.type));
  const selected=candidates.find(c=>c.name===column);
  const expression=chosen&&selected?method+'('+sqlName(selected.name)+')':raw.trim();
  async function submit(){
      setBusy(true);setError('');
      try{
        const cleanName=name.trim();
        if(!/^[A-Za-z_][A-Za-z0-9_]{0,79}$/.test(cleanName))throw new Error('名称须以字母或下划线开头，可包含数字。');
        if((item.definition.columns||[]).some(c=>c!==existing&&c.name===cleanName))throw new Error('字段名称已存在。');
        const actualType=selected?(method==='count'?'bigint':['min','max','abs','sum'].includes(method)?selected.type:'double'):type;
        await save({...existing,name:cleanName,type:actualType,is_calculated:true,expression});
      }catch(e){setError(e.message);}finally{setBusy(false);}
  }
  return <Modal centered width={680} open title={existing?'编辑计算字段':'新建计算字段'} onCancel={close}
    footer={<div className="modeling-calculated-footer">
      <a href="https://docs.getwren.ai/cp/guide/modeling/model_metadata" target="_blank" rel="noreferrer">
        <LinkOutlined/> 如何在模型中设置主键。
      </a><div><Button onClick={close}>取消</Button>
        <Button type="primary" loading={busy} disabled={!name.trim()||!expression} onClick={submit}>保存</Button></div>
    </div>}>
    {error&&<Alert showIcon type="error" message={error}/>}
    <div className="modeling-structured-form">
      <label>名称<Input autoFocus value={name} readOnly={Boolean(existing)} onChange={e=>setName(e.target.value)}/></label>
      <div><div className="modeling-field-label">选择表达式</div>
        <Dropdown trigger={['click']} open={open} onOpenChange={setOpen} placement="topLeft" dropdownRender={()=>
          <div className="modeling-expression-popup" role="group" aria-label="表达式函数">
            <div>{expressionGroups.map(group=><section key={group.label} aria-label={group.label}>
              <div className="modeling-expression-group">{group.label}</div>
              {group.items.map(([id,label])=><Button key={id} type="text" onMouseEnter={()=>setHovered(id)} onFocus={()=>setHovered(id)}
                onClick={()=>{setMethod(id);setColumn(undefined);setRaw('');setOpen(false);}}>{label}</Button>)}
            </section>)}</div>
            <div className="modeling-expression-preview"><strong>{preview[1]}</strong><p>{preview[2]}</p><code>{preview[0]}(column)</code></div>
          </div>}>
          <Button aria-expanded={open} className="modeling-expression-trigger">{chosen?.[1]||'选择表达式'}<DownOutlined/></Button>
        </Dropdown>
      </div>
      {chosen&&<div><div className="modeling-field-label">字段</div><Select aria-label="计算字段来源" placeholder="字段" value={column}
        options={candidates.map(c=>({value:c.name,label:displayName(c)}))} onChange={setColumn}/></div>}
      {existing&&(!chosen||!selected)&&<><label>SQL 表达式<Input value={raw} onChange={e=>setRaw(e.target.value)}/></label>
        <label>类型<Input value={type} onChange={e=>setType(e.target.value)}/></label></>}
    </div>
  </Modal>;
}

const tableKey=(table:any)=>[table.catalog,table.schema,table.table].join('.');
const sameTable=(table:any,ref:any)=>table.schema===ref?.schema&&table.table===ref?.table&&(!ref.catalog||table.catalog===ref.catalog);
export const tableFields=(table:any)=>table.columns.map(c=>{
  const precise=/^(?:decimal|numeric)\s*\(/i.test(c.type);
  const properties={...(c.description?{description:c.description}:{}),...(precise?{source_type:c.type}:{})};
  return {name:c.name,type:precise?'decimal':c.type,...(Object.keys(properties).length?{properties}:{})};
});
export function TableModelDialog({project,item,save,close}:any){
  const [tables,setTables]=useState<any[]>([]),[loading,setLoading]=useState(true);
  const [key,setKey]=useState(''),[columns,setColumns]=useState<string[]>([]),[primary,setPrimary]=useState<string[]>([]);
  const [busy,setBusy]=useState(false),[error,setError]=useState('');
  const table=tables.find(t=>tableKey(t)===key);
  useEffect(()=>{
    let active=true;
    api('/projects/'+project.id+'/connection/tables').then(rows=>{
      if(!active)return;
      setTables(rows);
      if(!item)return;
      const reference=rows.find(t=>sameTable(t,item.definition.table_reference));
      if(!reference){setError('在当前数据源找不到模型的来源表。');return;}
      setKey(tableKey(reference));
      const available=new Set(reference.columns.map(c=>c.name));
      setColumns(item.definition.columns.filter(c=>available.has(c.name)&&!c.is_calculated&&!c.relationship).map(c=>c.name));
      const original=item.definition.primary_key;
      setPrimary((Array.isArray(original)?original:original?[original]:[]).filter(name=>available.has(name)));
    }).catch(e=>{if(active)setError(e.message);}).finally(()=>{if(active)setLoading(false);});
    return ()=>{active=false;};
  },[project.id,item]);
  const occupied=new Set(project.models.map(m=>m.key));
  return <Modal open centered title={item?'更新列':'创建数据模型'} width={700} okText="保存" cancelText="取消" onCancel={close}
    okButtonProps={{disabled:loading||!table||!columns.length}} confirmLoading={busy} onOk={async()=>{
      setBusy(true);setError('');
      try{
        const existing=item?.definition;
        const fields=tableFields(table).filter(c=>columns.includes(c.name)).map(c=>{
          const before=existing?.columns?.find(o=>o.name===c.name);
          if(!before)return c;
          const properties={...before.properties,...(c.properties?.source_type?{source_type:c.properties.source_type}:{})};
          if(!c.properties?.source_type)delete properties.source_type;
          return {...before,type:c.type,properties};
        });
        const change={
          ...(existing||{name:table.table,table_reference:{schema:table.schema,table:table.table,...(project.data_source==='duckdb'?{catalog:table.catalog}:{})},
            ...(table.description?{properties:{description:table.description}}:{})}),
          columns:[...fields,...(existing?.columns||[]).filter(c=>c.is_calculated||c.relationship)],
          primary_key:primary.length===1?primary[0]:primary.length?primary:undefined,
        };
        await save(change,tableKey(table));
      }catch(e){setError(e.message);}finally{setBusy(false);}
    }}>
    {error&&<Alert showIcon type="error" message={error}/>}
    <Form layout="vertical">
      <Form.Item label="来源表"><Select aria-label="来源表" disabled={Boolean(item)} loading={loading}
        value={key||undefined} showSearch optionFilterProp="label" options={tables.filter(t=>item?sameTable(t,item.definition.table_reference):!occupied.has(t.table))
          .map(t=>({value:tableKey(t),label:tableKey(t)}))} onChange={value=>{
          const next=tables.find(t=>tableKey(t)===value);
          setKey(value);setColumns(next.columns.map(c=>c.name));setPrimary(next.primary_keys);
        }}/></Form.Item>
      {table&&<><Transfer dataSource={table.columns.map(c=>({key:c.name,title:c.name}))}
        targetKeys={columns} render={c=>c.title} titles={['可选列','已选列']} onChange={(values:string[])=>{
          setColumns(values);setPrimary(primary.filter(name=>values.includes(name)));
        }} listStyle={{width:'46%',height:210}}/>
        <Form.Item label="主键"><Select aria-label="主键" mode="multiple" value={primary} onChange={setPrimary}
          options={columns.map(value=>({value}))}/></Form.Item></>}
    </Form>
  </Modal>;
}
