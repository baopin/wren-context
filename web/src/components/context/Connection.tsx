import {useEffect,useRef,useState} from 'react';
import {Alert,Button,Form,Space,Table,message} from 'antd';
import DatabaseFields,{SourceForm} from './DatabaseFields';
import {api} from './api';

type Column={name:string;type:string;description?:string};
type SourceTable={catalog:string;schema:string;table:string;columns:Column[];primary_keys:string[]};
type Props={
  project:{id:string;data_source?:string;connection_configured?:boolean;active_release_id?:string;draft_revision?:string};
  reload:()=>Promise<void>;
  admin:boolean;
};
type Action='save'|'upload'|'test'|'discover'|'import';
const tableKey=(table:SourceTable)=>[table.catalog,table.schema,table.table].join('.');

export default function Connection({project,reload,admin}:Props){
  const [form]=Form.useForm();
  const [tables,setTables]=useState<SourceTable[]>();
  const [selected,setSelected]=useState<string[]>([]);
  const [pending,setPending]=useState<Action>();
  const [error,setError]=useState('');
  const fileInput=useRef<HTMLInputElement>(null);
  const remote=project.data_source!=='duckdb';
  const [definition,setDefinition]=useState<SourceForm>();
  const base='/projects/'+project.id+'/connection';

  useEffect(()=>{
    if(!admin||!remote)return;
    let active=true;
    Promise.all([api(base),api('/projects/'+project.id+'/setup')]).then(([{fields},{forms}])=>{
      if(active){form.resetFields();form.setFieldsValue(fields);setDefinition(forms[project.data_source||'postgres']);}
    })
      .catch(e=>{if(active)setError(e.message);});
    return ()=>{active=false;};
  },[admin,remote,base,form,project.data_source]);

  async function perform(action:Action,task:()=>Promise<void>){
    if(pending)return;
    setPending(action);
    setError('');
    try{await task();}
    catch(e){setError(e.message);}
    finally{setPending(undefined);}
  }
  function clearTables(){setTables(undefined);setSelected([]);}
  function upload(file:File){
    return perform('upload',async()=>{
      const {csrf}=await api('/auth/me');
      const response=await fetch('/api'+base+'/duckdb',{method:'PUT',headers:{
        'X-CSRF-Token':csrf,'Content-Type':'application/octet-stream',
      },body:file});
      const value=await response.json().catch(()=>undefined);
      if(!response.ok)throw new Error(value?.error?.message||'上传失败（HTTP '+response.status+'）');
      clearTables();
      await reload();
      message.success('数据文件已导入');
    });
  }

  if(!admin)return <p>数据连接由项目所有者管理。</p>;
  return <>
    {error&&<Alert className="mb-3" type="error" showIcon message={error}/>}
    {remote?<Form form={form} layout="vertical" onFinish={values=>perform('save',async()=>{
      let saved;
      try{saved=await api(base,'PUT',values);}
      catch(error){
        for(const name of Object.keys(values))if(/pass|secret|key|token|credential/i.test(name))form.resetFields([name]);
        throw error;
      }
      const {fields}=saved;
      form.resetFields();form.setFieldsValue(fields);
      clearTables();
      await reload();
      message.success('连接配置已保存');
    })}>
      <DatabaseFields definition={definition} editing={project.connection_configured}/>
      <Button htmlType="submit" type="primary" disabled={!definition?.available||Boolean(pending)} loading={pending==='save'}>保存配置</Button>
    </Form>:project.active_release_id?<p>如要导入另一份 DuckDB 文件，请新建 DuckDB 项目。</p>:
      <>
        <input ref={fileInput} type="file" accept=".duckdb" hidden onChange={event=>{
          const file=event.currentTarget.files?.[0];
          event.currentTarget.value='';
          if(file)void upload(file);
        }}/>
        <Button disabled={Boolean(pending)} loading={pending==='upload'} onClick={()=>fileInput.current?.click()}>
          上传 DuckDB 文件（最大 10 MiB）
        </Button>
      </>}
    <Space style={{marginTop:16}}>
      <Button disabled={Boolean(pending)||!project.connection_configured} loading={pending==='test'}
        onClick={()=>perform('test',async()=>{
          await api(base+'/test','POST',{});
          await reload();
          message.success('连接成功');
        })}>测试连接</Button>
      <Button disabled={Boolean(pending)||!project.connection_configured} loading={pending==='discover'}
        onClick={()=>perform('discover',async()=>{
          const rows=await api(base+'/tables');
          setTables(rows);
          setSelected([]);
        })}>读取表结构</Button>
    </Space>
    {tables&&<Table style={{marginTop:20}} rowKey={tableKey} dataSource={tables}
      locale={{emptyText:'当前连接没有可读取的表'}}
      rowSelection={{selectedRowKeys:selected,onChange:keys=>setSelected(keys.map(String))}}
      expandable={{expandedRowRender:table=><Table size="small" pagination={false} rowKey="name" dataSource={table.columns}
        columns={[
          {title:'字段',dataIndex:'name'},{title:'类型',dataIndex:'type'},
          {title:'主键',render:(_,column)=>table.primary_keys.includes(column.name)?'是':'—'},
          {title:'注释',dataIndex:'description'},
        ]}/>}}
      columns={[
        {title:'数据库',dataIndex:'catalog'},{title:'Schema',dataIndex:'schema'},
        {title:'表',dataIndex:'table'},{title:'字段数',render:(_,row)=>row.columns.length},
      ]}/>}
    {Boolean(tables?.length)&&<Button disabled={!selected.length||Boolean(pending)} loading={pending==='import'}
      onClick={()=>perform('import',async()=>{
        await api(base+'/import','POST',{tables:selected,base_revision:project.draft_revision});
        setSelected([]);
        await reload();
        message.success('已导入模型草稿');
      })}>将所选表导入为模型</Button>}
  </>;
}
