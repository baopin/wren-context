import {samples} from './SampleDatasets';
import DatabaseFields,{databaseChoices,SourceForm} from './DatabaseFields';
import {useEffect,useRef,useState} from 'react';
import {Alert,Button,Form,Input,Modal,Select,Steps,Switch,Table,Tag} from 'antd';
import {ArrowLeftOutlined,CheckCircleFilled,ClockCircleOutlined,DeleteOutlined,ExperimentOutlined,
  FileOutlined,PlusOutlined,SearchOutlined,UploadOutlined} from '@ant-design/icons';
import {api} from './api';
import {completeRelation,RelationInputs,relationTypes,type RelationDraft} from './ModelingForms';

const MAX_FILE_BYTES=100_000_000;
const databaseIcons:Record<string,string>={
  doris:'doris.ico',starrocks:'starrocks.png',bigquery:'bigQuery.svg',postgres:'postgreSql.svg',mysql:'mysql.svg',oracle:'oracle.svg',
  mssql:'sqlserver.svg',clickhouse:'clickhouse.svg',trino:'trino.svg',snowflake:'snowflake.svg',
  athena:'athena.svg',redshift:'redshift.svg',databricks:'databricks.svg',
  'emr-spark':'emr-spark.png','athena-spark':'athena.svg',spark:'spark.png',
};
function DatabaseIcon(){
  return <svg width="1em" height="1em" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
    <ellipse cx="12" cy="5" rx="9" ry="3"/>
    <path d="M3 5v14a9 3 0 0 0 18 0V5M3 12a9 3 0 0 0 18 0"/>
  </svg>;
}
function SourceLogo({source}:{source:string}){
  return <span className="source-logo"><img src={'/datasources/'+databaseIcons[source]} width="20" height="20" alt=""/></span>;
}
const methods=[
  ['database','连接数据库','BigQuery、Snowflake、PostgreSQL 及其他 13 种',DatabaseIcon,'16 种数据源',DatabaseIcon],
  ['csv','上传 CSV','一个或多个文件，每个文件成为一个 model',UploadOutlined,'最多 10 个文件，每个 100 MB',FileOutlined],
  ['sample','试用 sample data','在连接自己的数据前先探索 Wren AI',ExperimentOutlined,'设置约需 10–15 秒',ClockCircleOutlined],
] as const;
type Method=typeof methods[number][0];
type ForeignKey=RelationDraft & {from_key:string;to_key:string};
type TableInfo={catalog:string;schema:string;table:string;columns:{name:string;type:string}[];foreign_keys?:ForeignKey[]};
function pairKey(item:RelationDraft){
  return JSON.stringify([[item.from_model,item.from_column],[item.to_model,item.to_column]].sort());
}
type Upload={id:string;name:string;size:number;status:'uploading'|'ready'|'error';error?:string};
type Props={
  project:{id:string;draft_revision:string;last_reset_id?:string;active_release_id?:string};
  route:'connection'|'upload-csv';go:(route:'connection'|'upload-csv')=>void;onSettings:()=>void;
  onComplete:()=>Promise<void>;
};
const tableKey=(row:TableInfo)=>[row.catalog,row.schema,row.table].join('.');
const tableLabel=(row:TableInfo)=>[row.schema,row.table].filter(Boolean).join('.');
const newId=()=>Array.from(crypto.getRandomValues(new Uint8Array(16)),byte=>byte.toString(16).padStart(2,'0')).join('');

export default function DataConnectionSetup({project,route,go,onSettings,onComplete}:Props){
  const [method,setMethod]=useState<Method>();
  const [mode,setMode]=useState<'choice'|'credentials'|'tables'|'relationships'>('choice');
  const [source,setSource]=useState(''),[sample,setSample]=useState('');
  const [caps,setCaps]=useState<{forms?:Record<string,SourceForm>;samples?:Record<string,boolean>}>({});
  const [category,setCategory]=useState('全部'),[search,setSearch]=useState(''),[tableSearch,setTableSearch]=useState('');
  const [connection,setConnection]=useState<Record<string,any>>();
  const [tables,setTables]=useState<TableInfo[]>([]),[selected,setSelected]=useState<string[]>([]);
  const [relations,setRelations]=useState<RelationDraft[]>([]),[relation,setRelation]=useState<RelationDraft>();
  const [removed,setRemoved]=useState<ForeignKey[]>([]);
  const [uploads,setUploads]=useState<Upload[]>([]),[removing,setRemoving]=useState<string>();
  const [busy,setBusy]=useState(false),[error,setError]=useState('');
  const input=useRef<HTMLInputElement>(null);
  const base='/projects/'+project.id+'/setup';
  const revision={base_revision:project.draft_revision,reset_id:project.last_reset_id||null};
  const csv=route==='upload-csv';
  const uploadBusy=uploads.some(row=>row.status==='uploading');
  const filesReady=uploads.length>0&&uploads.every(row=>row.status==='ready');
  const databaseName=databaseChoices.find(([key])=>key===source)?.[1]||'';
  const selectedTables=tables.filter(row=>selected.includes(tableKey(row)));
  const relationModels=selectedTables.map(row=>({key:row.table,definition:{name:row.table,columns:row.columns}}));
  const discovered=selectedTables.flatMap(row=>row.foreign_keys||[])
    .filter(item=>selected.includes(item.to_key)&&!removed.includes(item));
  const manual=relations.filter(item=>[item.from_model,item.to_model].every(id=>selectedTables.some(t=>t.table===id)));
  const reviewed=[...discovered.filter(item=>!manual.some(other=>pairKey(item)===pairKey(other))),...manual];
  function removeRelation(item:RelationDraft){
    const key=discovered.find(row=>pairKey(row)===pairKey(item));
    if(key)setRemoved(current=>[...current,key]);
    setRelations(current=>current.filter(value=>value!==item));
  }

  useEffect(()=>{
    let current=true;
    api(base).then(data=>{if(current)setCaps(data);}).catch(e=>{if(current)setError(e.message);});
    return ()=>{current=false;};
  },[base]);

  useEffect(()=>{
    if(csv)setMethod('csv');
  },[csv]);

  async function run(task:()=>Promise<void>){
    setBusy(true);setError('');
    try{await task();}catch(e){setError(e.message);}finally{setBusy(false);}
  }
  async function finish(path:string,body:any){
    await api(base+path,'POST',{...revision,...body});
    await onComplete();
  }
  function changeMethod(value:Method){
    if(busy)return;
    setMethod(value);setError('');
  }
  function next(){
    if(method==='csv'){setMode('choice');go('upload-csv');}
    if(method==='database'){setMode('credentials');setError('');}
    if(method==='sample')void run(()=>finish('/sample',{dataset:sample}));
  }
  function addUploads(files:FileList){
    if(uploadBusy||removing||busy)return;
    setError('');
    if(files.length+uploads.length>10){setError('最多上传 10 个 CSV 文件。');return;}
    const entries=Array.from(files,file=>({file,row:{name:file.name,size:file.size,id:newId(),status:'uploading'} as Upload}));
    if(!entries.length)return;
    setUploads(current=>[...current,...entries.map(({row})=>row)]);
    void (async()=>{
      for(const {file,row} of entries){
        const patch=(status:Upload['status'],error?:string)=>setUploads(current=>current.map(item=>item.id===row.id?{...item,status,error}:item));
        try{
          if(!/\.csv$/i.test(file.name))throw Error('请选择 CSV 文件。');
          if(file.size>MAX_FILE_BYTES)throw Error('单个 CSV 文件最多 100 MB。');
          const {csrf}=await api('/auth/me');
          const query=new URLSearchParams({revision:revision.base_revision,...(revision.reset_id?{reset_id:revision.reset_id}:{})});
          const response=await fetch('/api'+base+'/csv/'+row.id+'?'+query,{
            method:'PUT',headers:{'X-CSRF-Token':csrf,'X-CSV-Name':encodeURIComponent(file.name),'Content-Type':'text/csv'},body:file,
          });
          const payload=await response.json().catch(()=>undefined);
          if(!response.ok)throw Error(payload?.error?.message||'上传失败（HTTP '+response.status+'）');
          patch('ready');
        }catch(e){patch('error',e.message);}
      }
    })();
  }
  async function removeUpload(entry:Upload){
    setRemoving(entry.id);setError('');
    try{
      if(entry.status==='ready')await api(base+'/csv/'+entry.id,'DELETE',revision);
      setUploads(current=>current.filter(row=>row.id!==entry.id));
    }catch(e){setError(e.message);}finally{setRemoving(undefined);}
  }

  const step=mode==='relationships'?2:mode==='tables'?1:0;
  const isAvailable=(key:string)=>Boolean(caps.forms?.[key]?.available);
  function finishRemote(){
    void run(()=>finish('/database',{source,connection,display_name:connection?.display_name,tables:selected,relationships:reviewed}));
  }

  return <div className="source-setup">
    <div className="source-setup-layout">
      <aside className="source-setup-steps">
        <Button type="text" icon={<ArrowLeftOutlined/>} onClick={onSettings}>数据连接</Button>
        <Steps direction="vertical" current={step} items={[
          {title:'连接',description:csv?'上传一个或多个 CSV 文件':'选择数据源并登录'},
          {title:'选择数据表',disabled:csv,description:csv?'每个文件就是一个 model':'挑选要建成 model 的 tables'},
          {title:'完成',description:'确认 models，开始提问'},
        ]}/>
        <div className="source-setup-help">
          <h3>{csv?'CSV 格式':'开始之前'}</h3>
          {csv?<p>UTF-8 编码，逗号分隔，第一行为列名。</p>:<ul>
            <li>Wren AI 需要一个能读取你要建模之 tables 的用户。各数据源的设置指南列出所需的权限。</li>
            <li>还没准备好？ sample dataset 10–15 秒就能设置完成，之后再连接你自己的数据。</li>
          </ul>}
          {csv&&<p>最多 10 个文件，每个 100 MB。</p>}
        </div>
      </aside>
      <section className="source-setup-card" aria-label="数据接入向导">
        <div className="source-setup-content">
          {error&&<Alert type="error" showIcon message={error}/>}
          {csv?<>
            <h1>上传 CSV 文件</h1>
            <p>每个文件会成为一个 model。请移除上传失败的文件，再导入其余文件。</p>
            <div className="source-setup-drop" onDragOver={event=>event.preventDefault()} onDrop={event=>{
              event.preventDefault();addUploads(event.dataTransfer.files);
            }}>
              <UploadOutlined/>
              <span>将 CSV 文件拖放到这里，或 <Button type="link" disabled={uploadBusy||busy||Boolean(removing)} onClick={()=>input.current?.click()}>浏览</Button></span>
              <small>CSV · UTF-8 · 逗号分隔 · 最多 10 个文件，每个 100 MB</small>
              <input type="file" ref={input} hidden accept=".csv,text/csv" multiple onChange={event=>{
                if(event.target.files)addUploads(event.target.files);
                event.target.value='';
              }}/>
            </div>
            {uploads.length>0&&<ul className="source-setup-files">{uploads.map(entry=><li key={entry.id}>
              <FileOutlined/><div><strong>{entry.name}</strong><small>{(entry.size/1000).toFixed(1)} KB{entry.error?' · '+entry.error:''}</small></div>
              <Tag color={entry.status==='error'?'error':entry.status==='ready'?'success':'processing'}>
                {entry.status==='ready'?'已上传':entry.status==='error'?'上传失败':'上传中'}
              </Tag>
              <Button type="text" aria-label={'移除 '+entry.name} icon={<DeleteOutlined/>} disabled={uploadBusy||busy||Boolean(removing)}
                loading={removing===entry.id} onClick={()=>removeUpload(entry)}/>
            </li>)}</ul>}
          </>:mode==='choice'?<>
            <h1>连接你的数据</h1>
            <p>选择你的数据所在之处。之后可以再为这个项目加入更多来源。</p>
            <div className="source-setup-grid source-setup-grid--methods">
              {methods.map(([key,label,description,Icon,detail,DetailIcon])=><button type="button" className="source-setup-choice"
                key={key} aria-pressed={method===key} onClick={()=>changeMethod(key)}>
                <span className="source-method-icon"><Icon/></span>
                <strong>{label}</strong><small>{description}</small>
                <small className="source-method-detail"><DetailIcon/>{detail}</small>
                {method===key&&<CheckCircleFilled className="source-check" aria-hidden="true"/>}
              </button>)}
            </div>
            {method==='database'&&<>
              <h2>选择数据库</h2>
              <div className="source-setup-search">
                <Input placeholder="搜索数据源" aria-label="搜索数据源" value={search} allowClear prefix={<SearchOutlined/>} onChange={event=>setSearch(event.target.value)}/>
                <div>{['全部','数据仓库','数据库','查询引擎'].map(name=>
                  <Button key={name} type={name===category?'primary':'default'} size="small" aria-pressed={name===category} onClick={()=>setCategory(name)}>
                    {name} {databaseChoices.filter(row=>name==='全部'||row[2]===name).length}
                  </Button>)}</div>
              </div>
              <div className="source-setup-grid source-setup-grid--databases">
                {databaseChoices.filter(([,label,kind])=>(category==='全部'||category===kind)&&label.toLowerCase().includes(search.trim().toLowerCase())).map(([key,label,kind])=>
                  <button className="source-setup-choice source-setup-choice--small" type="button" key={key} aria-pressed={source===key}
                    title={isAvailable(key)?label:label+" · 当前部署不可用"} disabled={!isAvailable(key)} onClick={()=>{setSource(key);setConnection(undefined);}}>
                    <SourceLogo source={key}/><strong>{label}</strong><small>{kind}</small>
                    {source===key&&<CheckCircleFilled className="source-check" aria-hidden="true"/>}
                  </button>)}
              </div>
              <Alert type="info" showIcon message={<>
                <a href="https://docs.getwren.ai/cp/guide/cli/cli-dbt" target="_blank" rel="noreferrer">dbt 集成</a>支持 PostgreSQL、MySQL、BigQuery、Redshift 与 Snowflake（适用于 Essential 方案及以上）。<br/>
                <a href="https://github.com/Canner/WrenAI/issues/new/choose" target="_blank" rel="noreferrer">联系我们</a>以建议新的数据源。
              </>}/>
            </>}
            {method==='csv'&&<Alert showIcon type="info" message="接下来请放入你的文件。Wren AI 会把第一行当成列名，每个文件建成一个 model。"/>}
            {method==='sample'&&<>
              <h2>挑选 sample dataset</h2><p>每一个都会载入含 models 与关联的现成项目。</p>
              <div className="source-setup-grid source-setup-grid--two">
                {samples.map(({id:key,label,description,Icon})=><button className="source-setup-choice source-setup-choice--small"
                  key={key} type="button" aria-pressed={sample===key} disabled={!caps.samples?.[key]||busy} onClick={()=>setSample(key)}>
                  <Icon/><strong>{label}</strong><small>{description}</small>
                  {sample===key&&<CheckCircleFilled className="source-check" aria-hidden="true"/>}
                </button>)}
              </div>
            </>}
          </>:mode==='credentials'?<>
            <h1 className="source-form-title"><SourceLogo source={source}/>连接 {databaseName}</h1>
            <p>填写数据库连接信息。测试成功后可以选择数据表。</p>
            <Form id="source-database-form" layout="vertical" className="source-setup-form"
              initialValues={connection||{}}
              onFinish={values=>run(async()=>{
                const response=await api(base+'/database/test','POST',{...revision,source,connection:values});
                setConnection(values);setTables(response.tables);setSelected([]);setRelations([]);setRemoved([]);setMode('tables');
              })}>
              <Form.Item name="display_name" label="显示名称" rules={[{required:true,message:'请输入显示名称'}]}><Input autoComplete="off"/></Form.Item>
              <DatabaseFields definition={caps.forms?.[source]}/>
            </Form>
          </>:mode==='tables'?<>
            <h1>选择数据表</h1>
            <p>将所选表创建为数据模型。</p>
            <Input placeholder="搜索数据表" aria-label="搜索数据表" value={tableSearch} allowClear prefix={<SearchOutlined/>} onChange={event=>setTableSearch(event.target.value)}/>
            <Table size="small" rowKey={tableKey} dataSource={tables.filter(row=>tableLabel(row).toLowerCase().includes(tableSearch.trim().toLowerCase()))}
              pagination={false} scroll={{y:365}} locale={{emptyText:'没有匹配的数据表'}}
              rowSelection={{selectedRowKeys:selected,preserveSelectedRowKeys:true,onChange:keys=>setSelected(keys.map(String))}}
              columns={[{title:'表名',render:(_,row)=>tableLabel(row)}]}/>
          </>:<>
            <h1>定义关系</h1>
            <p>添加所选数据表之间的关系，或跳过此步骤。</p>
            {selectedTables.map(row=><div key={tableKey(row)} className="source-setup-relationship">
              <div><strong>{tableLabel(row)}</strong><Button aria-label={'添加关系 '+tableLabel(row)} icon={<PlusOutlined/>} disabled={selectedTables.length<2}
                onClick={()=>setRelation({from_model:row.table})}>添加</Button></div>
              <Table size="small" pagination={false} rowKey={item=>JSON.stringify(item)}
                dataSource={reviewed.filter(item=>item.from_model===row.table)} columns={[
                  {title:'从',render:(_,item)=>item.from_model+'.'+item.from_column},
                  {title:'到',render:(_,item)=>item.to_model+'.'+item.to_column},
                  {title:'类型',render:(_,item)=>relationTypes[item.join_type]||item.join_type},
                  {title:'',render:(_,item)=><Button type="text" aria-label="移除关系" icon={<DeleteOutlined/>}
                    onClick={()=>removeRelation(item)}/>},
                ]}/>
            </div>)}
          </>}
        </div>
        <footer className="source-setup-footer">
          <span>{csv?(uploads.length?uploads.filter(row=>row.status==='ready').length+' 个文件已就绪':'尚无文件'):
            mode==='tables'?selected.length+'/'+tables.length+' 张表':mode==='choice'&&!method?'请选择导入数据的方式':
            method==='database'?(mode==='choice'?(databaseName?'已选择 '+databaseName:'请选择数据库'):databaseName):
            method==='csv'?'第 1 步，共 3 步 · 上传 CSV':sample?samples.find(row=>row.id===sample)?.label+' sample · 10–15 秒':''}</span>
          <div>
            {csv?<>
              <Button icon={<ArrowLeftOutlined/>} disabled={busy||uploadBusy||Boolean(removing)} onClick={()=>go('connection')}>返回</Button>
              <Button type="primary" loading={busy} disabled={!filesReady||Boolean(removing)}
                onClick={()=>run(()=>finish('/csv',{files:uploads.map(row=>row.id)}))}>{filesReady?'导入 '+uploads.length+' 个文件':'导入文件'}</Button>
            </>:mode==='choice'?<Button type="primary" loading={busy} onClick={next} disabled={!method||method==='sample'&&!sample||method==='database'&&!source}>
              {method==='sample'?'使用 sample 开始':'继续'}
            </Button>:<>
              <Button icon={<ArrowLeftOutlined/>} disabled={busy} onClick={()=>{
                setError('');setMode(mode==='credentials'?'choice':mode==='tables'?'credentials':'tables');
              }}>返回</Button>
              {mode==='credentials'?<Button type="primary" htmlType="submit" form="source-database-form" loading={busy}>测试并连接</Button>:
                mode==='tables'?<Button type="primary" disabled={!selected.length} onClick={()=>setMode('relationships')}>下一步</Button>:
                  <><Button type="text" disabled={busy} onClick={()=>run(()=>finish('/database',{source,connection,display_name:connection?.display_name,tables:selected,relationships:discovered}))}>跳过此步骤</Button>
                    <Button type="primary" loading={busy} onClick={finishRemote}>完成</Button></>}
            </>}
          </div>
        </footer>
      </section>
    </div>
    {relation&&<Modal open title="新建关系" onCancel={()=>setRelation(undefined)} cancelText="取消" okText="添加"
      okButtonProps={{disabled:!completeRelation(relation)}} onOk={()=>{setRelations(current=>[...current.filter(row=>pairKey(row)!==pairKey(relation)),relation]);setRelation(undefined);}}>
      <RelationInputs models={relationModels} value={relation} onChange={setRelation} lockSource/>
    </Modal>}
  </div>;
}
