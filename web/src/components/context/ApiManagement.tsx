import {useEffect,useState} from 'react';
import {Alert,Button,DatePicker,Empty,Input,Modal,Popover,Table} from 'antd';
import {SearchOutlined} from '@ant-design/icons';
import type {ColumnsType} from 'antd/es/table';
import moment from 'moment';
import type {Moment} from 'moment';
import OrganizationApiKeys from './OrganizationApiKeys';
import {api} from './api';
import ProjectPublishStatus from './ProjectPublishStatus';

import ApiTools from './ApiTools';
import type {NavigationProject} from './WorkspaceNavigation';

const sections={history:'API 历史记录',keys:'项目 API 密钥',docs:'接口文档',debug:'在线调试',examples:'调用示例'};
export type ApiManagementTab=keyof typeof sections;

type Call={
  id:string;created_at:number;api_type:string;status:'success'|'failure';status_code:number;
  question:string;thread_id:string;duration_ms:number;key_name:string;
  input_tokens?:number;output_tokens?:number;
};

const docs='https://docs.getwren.ai/cp/guide/api-access/';
const formatDate=(value:number)=>moment.unix(value).format('YYYY-MM-DD HH:mm:ss');
const statusLabel={success:'成功',failure:'失败'};
const filterIcon=(active:boolean)=><span className={'api-management-filter'+(active?' active':'')} aria-hidden="true"/>;
const empty=<Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无数据"/>;

export default function ApiManagement({workspace,tab,onChange,canManage,publishState}:{
  workspace:NavigationProject;tab:ApiManagementTab;onChange:(tab:ApiManagementTab)=>void;canManage:boolean;
  publishState:Parameters<typeof ProjectPublishStatus>[0]['state'];
}){
  const root='/projects/'+encodeURIComponent(workspace.id);
  return <div className="api-management">
    <aside className="settings-sidebar" aria-label="API 侧栏">
      <nav aria-label="API 导航">
        {(Object.keys(sections) as ApiManagementTab[]).map(key=>
          <button key={key} type="button" aria-current={tab===key?'page':undefined}
            onClick={()=>onChange(key)}>{sections[key]}</button>)}
      </nav>
      <ProjectPublishStatus state={publishState}/>
    </aside>
    <section className="api-management-content" aria-label={sections[tab]}>
      {!canManage
        ? <Alert type="warning" showIcon message="当前项目权限不足"/>
        : tab==='history'
          ? <ApiHistory root={root+'/api-history'}/>
          : tab==='keys'
            ? <OrganizationApiKeys scope="项目" workspace={workspace} projectNumber={workspace.public_id}/>
            : <ApiTools key={tab} tab={tab} workspace={workspace} onChange={onChange}/>}
    </section>
  </div>;
}

function ApiHistory({root}:{root:string}){
  const [range,setRange]=useState<[Moment,Moment]>(()=>[moment().startOf('month'),moment()]);
  const [calendarOpen,setCalendarOpen]=useState(false);
  const [calls,setCalls]=useState<Call[]>();
  const [error,setError]=useState('');
  const [thread,setThread]=useState('');
  const [draftThread,setDraftThread]=useState('');
  const [searchOpen,setSearchOpen]=useState(false);
  const [detail,setDetail]=useState<{id:string;value?:unknown;error?:string}>();
  const start=range[0].clone().startOf('day').unix();
  const end=range[1].clone().startOf('day').add(1,'day').unix();

  useEffect(()=>{
    let active=true;
    setCalls(undefined);
    setError('');
    api(root+'?start='+start+'&end='+end)
      .then(data=>{if(active)setCalls(data);})
      .catch(error=>{if(active)setError(error.message);});
    return ()=>{active=false;};
  },[root,start,end]);

  async function showCall(id:string){
    setDetail({id});
    try{
      const value=await api(root+'/'+encodeURIComponent(id));
      setDetail(current=>current?.id===id?{id,value}:current);
    }catch(error){
      setDetail(current=>current?.id===id?{id,error:error.message}:current);
    }
  }

  const match=thread.trim().toLowerCase();
  const columns:ColumnsType<Call>=[
    {title:'时间戳',dataIndex:'created_at',width:195,render:value=>formatDate(value)},
    {title:'API 类型',dataIndex:'api_type',width:195,ellipsis:true,filterIcon,
      filters:Array.from(new Set(calls?.map(row=>row.api_type))).sort().map(value=>({text:value,value})),
      onFilter:(value,row)=>row.api_type===value},
    {title:'状态',dataIndex:'status',width:128,filterIcon,
      filters:[{text:'成功（状态码 2xx）',value:2},{text:'客户端错误（状态码 4xx）',value:4},{text:'服务器错误（状态码 5xx）',value:5}],
      onFilter:(value,row)=>Math.floor(row.status_code/100)===value,
      render:(value,row)=>statusLabel[value]+' '+row.status_code},
    {title:'问题／SQL',dataIndex:'question',width:336,ellipsis:true,render:value=>value||'—'},
    {title:<span className="api-management-column-title">讨论串 ID
      <Popover trigger="click" placement="bottomLeft" open={searchOpen} onOpenChange={open=>{if(open)setDraftThread(thread);setSearchOpen(open);}}
        content={<form onSubmit={e=>{e.preventDefault();setThread(draftThread.trim());setSearchOpen(false);}}>
          <Input autoFocus allowClear value={draftThread} placeholder="搜索讨论串 ID" aria-label="搜索讨论串 ID"
            onChange={e=>setDraftThread(e.target.value)} onKeyDown={e=>{if(e.key==='Escape')setSearchOpen(false);}}/>
          <div style={{display:'flex',justifyContent:'space-between',marginTop:8}}>
            <Button type="link" size="small" onClick={()=>{setThread('');setDraftThread('');setSearchOpen(false);}}>重置</Button>
            <Button type="primary" size="small" htmlType="submit">搜索</Button>
          </div>
        </form>}>
        <Button size="small" type="text" aria-label="搜索讨论串 ID" aria-expanded={searchOpen}
          className={match?'active':undefined} icon={<SearchOutlined/>}/>
      </Popover>
    </span>,dataIndex:'thread_id',width:240,ellipsis:true,render:value=>value||'—'},
    {title:'耗时（毫秒）',dataIndex:'duration_ms',width:100,align:'right'},
    {title:'密钥',dataIndex:'key_name',width:190,ellipsis:true},
    {title:'输入 TOKENS',dataIndex:'input_tokens',width:145,align:'right',render:value=>value??'—'},
    {title:'输出 TOKENS',dataIndex:'output_tokens',width:145,align:'right',render:value=>value??'—'},
    {title:'费用',key:'cost',width:100,align:'right',render:()=> '—'},
  ];

  return <>
    <h1>API 历史记录</h1>
    <p>你可以在此查看完整的 API 调用记录，包含请求输入、响应内容与执行细节。 <a href={docs+'history'} target="_blank" rel="noreferrer">了解更多。</a></p>
    <div className="api-management-dates">
      <span>筛选条件：</span>
      <DatePicker.RangePicker open={calendarOpen} onOpenChange={setCalendarOpen} value={range} allowClear={false} format="YYYY-MM-DD" popupClassName="api-management-calendar"
        defaultPickerValue={[moment().subtract(1,'month'),moment()]}
        separator="–" disabledDate={day=>day.isAfter(moment(),'day')}
        onChange={values=>{if(values?.[0]&&values?.[1])setRange([values[0],values[1]]);}}
        renderExtraFooter={()=><Button type="link" size="small" onClick={()=>{const now=moment();setRange([now,now]);setCalendarOpen(false);}}>今天</Button>}/>
    </div>
    {error?<Alert type="error" showIcon message={error}/>:<Table<Call>
      className="api-management-table" rowKey="id" size="small" scroll={{x:1774}}
      loading={!calls} pagination={calls&&calls.length>20?{pageSize:20}:false} locale={{emptyText:empty}}
      columns={columns} dataSource={calls?.filter(row=>row.thread_id.toLowerCase().includes(match))}
      onRow={row=>({tabIndex:0,onClick:()=>void showCall(row.id),onKeyDown:event=>{
        if(event.key==='Enter'||event.key===' '){event.preventDefault();void showCall(row.id);}
      }})}/>}
    <Modal title="API 调用详情" open={!!detail} width={740} centered footer={null} onCancel={()=>setDetail(undefined)}>
      {detail?.error?<Alert showIcon type="error" message={detail.error}/>:detail?.value
        ? <pre className="context-api-response">{JSON.stringify(detail.value,null,2)}</pre>
        : '正在读取…'}
    </Modal>
  </>;
}
