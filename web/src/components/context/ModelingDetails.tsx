import {useEffect,useRef,useState} from 'react';
import {Alert,Button,Drawer,Input,Modal,Radio,Table} from 'antd';
import {CloseOutlined,EditOutlined,ReloadOutlined,SearchOutlined} from '@ant-design/icons';
import {getColumnTypeIcon} from '@/utils/columnType';
import {api} from './api';
import {displayName,relationFields} from './diagram';
import {relationTypes} from './ModelingForms';

export type ModelSelection={key:string;kind:'models'|'views';field?:string};
const showText=(value:any)=>value==null?'':typeof value==='object'?JSON.stringify(value):String(value);

function useDataPreview(project:any,selection:ModelSelection,enabled:boolean){
  const [preview,setPreview]=useState<any>({});
  const [refresh,setRefresh]=useState(0);
  useEffect(()=>{
    if(!enabled||!project.active_release_id)return;
    let active=true;
    let timer:ReturnType<typeof setTimeout>;
    const pull=async()=>{
      setPreview(current=>({...current,error:undefined,loading:true}));
      try{
        const table='"'+selection.key.replace(/"/g,'""')+'"';
        const run=await api('/runs','POST',{project_id:project.id,
          mode:'query',sql:'SELECT * FROM '+table+' LIMIT 100',expected_release_id:project.active_release_id});
        const deadline=Date.now()+Math.min((run.budget?.queue_seconds||30)+(run.budget?.active_seconds||180)+5,905)*1000;
        const poll=async()=>{
          if(!active)return;
          try{
            const status=await api('/runs/'+run.id);
            if(!active)return;
            if(status.status==='completed'){
              setPreview({result:status.result,received:Date.now()});return;
            }
            if(['failed','cancelled','expired'].includes(status.status))throw new Error(status.error?.message||'预览未完成');
            if(Date.now()>deadline)throw new Error('数据预览等待超时');
            timer=setTimeout(poll,500);
          }catch(e){if(active)setPreview({error:e.message});}
        };
        await poll();
      }catch(e){if(active)setPreview({error:e.message});}
    };
    void pull();
    return ()=>{active=false;clearTimeout(timer);};
  },[project.id,project.active_release_id,selection.key,enabled,refresh]);
  return {preview,reload:()=>setRefresh(n=>n+1)};
}

export function MetadataDialog({item,labels,save,close}:any){
  const [definition,setDefinition]=useState(item.definition);
  const [busy,setBusy]=useState(false),[error,setError]=useState('');
  const props=definition.properties||{};
  const changeProperties=(properties,key,value)=>({...properties,[key]:value,
    ...(key==='display_name'&&'displayName' in properties?{displayName:value}:{})});
  const editColumn=(name,key,value)=>setDefinition({...definition,columns:definition.columns.map(column=>column.name===name?
    {...column,properties:changeProperties(column.properties||{},key,value)}:column)});
  return <Modal centered open title="编辑元数据" width={880} okText="提交" cancelText="取消" onCancel={close}
    confirmLoading={busy} onOk={async()=>{
      setBusy(true);setError('');
      try{await save(definition);}catch(e){setError(e.message);}finally{setBusy(false);}
    }}>
    {error&&<Alert showIcon type="error" message={error}/>}
    <div className="modeling-metadata-edit">
      <div className="modeling-metadata-pair">
        <label>名称<Input value={definition.name} readOnly/></label>
        <label>别名<Input value={props.display_name??props.displayName??''} onChange={e=>
          setDefinition({...definition,properties:changeProperties(props,'display_name',e.target.value)})}/></label>
      </div>
      <label>描述<Input.TextArea value={props.description||''} autoSize={{minRows:2,maxRows:5}} onChange={e=>
        setDefinition({...definition,properties:changeProperties(props,'description',e.target.value)})}/></label>
      <Table size="small" rowKey="name" pagination={false} dataSource={definition.columns||[]}
        columns={[
          {title:'名称',dataIndex:'name',ellipsis:true,width:'24%'},
          {title:'别名',width:'25%',render:(_,c)=><Input aria-label={c.name+' 别名'} value={c.properties?.display_name??c.properties?.displayName??labels?.find(field=>field.name===c.name)?.properties?.display_name??''}
            onChange={e=>editColumn(c.name,'display_name',e.target.value)}/>},
          {title:'类型',dataIndex:'type',width:'16%'},
          {title:'描述',render:(_,c)=><Input.TextArea aria-label={c.name+' 描述'} value={c.properties?.description||''} autoSize
            onChange={e=>editColumn(c.name,'description',e.target.value)}/>},
        ]}/>
    </div>
  </Modal>;
}

export default function ModelingDetails({project,item,selection,onClose,onEdit}:{
  project:any;item:any;selection:ModelSelection;onClose:()=>void;onEdit?:()=>void;
}){
  const [tab,setTab]=useState<'metadata'|'data'>('metadata');
  const [openRows,setOpenRows]=useState<string[]>(selection.field?[selection.field]:[]);
  const [name,setName]=useState(''),[alias,setAlias]=useState('');
  const selectedField=useRef(selection.field);
  if(selectedField.current!==selection.field){
    selectedField.current=selection.field;
    setOpenRows(selection.field?[selection.field]:[]);
  }
  const {preview,reload}=useDataPreview(project,selection,tab==='data');
  const definition=item.definition;
  const label=displayName(definition);
  const columns=(definition.columns||[]).filter(c=>!c.relationship);
  const related=project.relationships.filter(row=>row.models?.includes(item.key));
  const modelLabel=(key:string)=>displayName(project.models.find(m=>m.key===key)?.definition)||key;
  const fieldFilter=(column:any)=>column.name.toLowerCase().includes(name.trim().toLowerCase())&&displayName(column).toLowerCase().includes(alias.trim().toLowerCase());
  return <Drawer className="modeling-detail-drawer" width="min(720px, 94vw)" mask={false} closable={false}
    title={label} open onClose={onClose} extra={<div className="modeling-detail-actions">
      {onEdit&&<Button onClick={onEdit} icon={<EditOutlined/>}>编辑</Button>}
      <Button type="text" aria-label="关闭模型详情" onClick={onClose} icon={<CloseOutlined/>}/>
    </div>}>
    <div className="modeling-details">
      <Radio.Group buttonStyle="solid" value={tab} onChange={event=>setTab(event.target.value)} aria-label="模型详情">
        <Radio.Button value="metadata">元数据</Radio.Button><Radio.Button value="data">数据预览</Radio.Button>
      </Radio.Group>
      {tab==='metadata'?<>
        <dl className="modeling-metadata-pair"><div><dt>名称</dt><dd>{definition.name}</dd></div>
          <div><dt>别名</dt><dd>{label}</dd></div></dl>
        <dl><dt>描述</dt><dd>{definition.properties?.description||'—'}</dd></dl>
        {selection.kind==='views'?<pre className="modeling-sql">{definition.statement}</pre>:<>
          <h4>列 <span>{columns.length}</span></h4>
          <Table size="small" rowKey="name" dataSource={columns.filter(fieldFilter)} pagination={false}
            expandable={{expandedRowKeys:openRows,onExpand:(expanded,row)=>setOpenRows(current=>expanded?[...current,row.name]:current.filter(key=>key!==row.name)),
              expandedRowRender:column=><dl className="modeling-row-description"><dt>描述</dt><dd>{column.properties?.description||'—'}</dd></dl>}}
            columns={[
              {title:<Input aria-label="搜索列名称" size="small" prefix={<SearchOutlined/>} placeholder="名称" value={name} onChange={e=>setName(e.target.value)}/>,
                dataIndex:'name',ellipsis:true,width:'25%'},
              {title:<Input aria-label="搜索列别名" size="small" prefix={<SearchOutlined/>} placeholder="别名" value={alias} onChange={e=>setAlias(e.target.value)}/>,
                render:(_,c)=>displayName(c),ellipsis:true,width:'25%'},
              {title:'类型',ellipsis:true,width:'22%',render:(_,c)=><>{getColumnTypeIcon({type:c.type})} {c.type}</>},
              {title:'描述',render:(_,c)=>c.properties?.description||'—',ellipsis:true},
            ]}/>
          <h4>关系 <span>{related.length}</span></h4>
          <Table size="small" rowKey="name" dataSource={related} pagination={false}
            expandable={{expandedRowRender:r=><dl className="modeling-row-description"><dt>条件</dt><dd>{r.condition}</dd></dl>}}
            columns={[
              {title:'名称',render:(_,r)=>modelLabel(r.models.find(key=>key!==item.key)||item.key),ellipsis:true},
              {title:'从',render:(_,r)=>modelLabel(r.models[0])+'.'+(relationFields(r)[0]||''),ellipsis:true},
              {title:'到',render:(_,r)=>modelLabel(r.models[1])+'.'+(relationFields(r)[1]||''),ellipsis:true},
              {title:'类型',render:(_,r)=>relationTypes[r.join_type]||r.join_type,ellipsis:true},
              {title:'描述',render:(_,r)=>r.properties?.description||r.description||'—',ellipsis:true},
            ]}/>
        </>}
      </>:<>
        <div className="modeling-preview-toolbar"><span>前 100 行{preview.received?' · '+new Date(preview.received).toLocaleTimeString()+' 获取':''}</span>
          <Button icon={<ReloadOutlined/>} loading={preview.loading} disabled={!project.active_release_id} onClick={reload}>刷新</Button></div>
        {!project.active_release_id?<Alert type="info" message="发布项目后可预览数据。"/>:
          preview.error?<Alert showIcon type="error" message={preview.error}/>:
          <Table size="small" rowKey="id" loading={preview.loading} pagination={false} scroll={{x:'max-content'}}
            locale={preview.loading?{emptyText:null}:undefined}
            columns={(preview.result?.columns||[]).map((c,i)=>({title:<span title={c.name}>{getColumnTypeIcon({type:c.type})} {c.name}</span>,dataIndex:i,key:c.id||i,ellipsis:true}))}
            dataSource={(preview.result?.rows||[]).map((cells,id)=>({id,...Object.fromEntries(cells.map((cell,i)=>[i,showText(cell)]))}))}/>}
      </>}
    </div>
  </Drawer>;
}
