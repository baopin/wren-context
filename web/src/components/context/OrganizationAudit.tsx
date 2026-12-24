import {writeClipboard} from './browserSupport';
import {useEffect,useState} from 'react';
import dynamic from 'next/dynamic';
import {Alert,Button,DatePicker,Empty,Modal,Spin,Table,Tabs,Tag,message} from 'antd';
import {CopyOutlined,ExportOutlined,FilterOutlined} from '@ant-design/icons';
import type {ColumnsType} from 'antd/es/table';
import moment from 'moment';
import type {Moment} from 'moment';
import Markdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import {api} from './api';
import {searchable} from './ProjectAccessSettings';

export type ActivityTab='web'|'api';
type Event={
  id:string;display_id:string;at:number;kind:string;action?:string;actor:string;email?:string;status:string;source:string;
  project_id?:string;project_public_id?:string;project_name?:string;project_link?:boolean;thread_id?:string;thread_link?:boolean;question?:string;
  input?:number;cached_input?:number;output?:number;api_type?:string;
};
type Detail=Event&{mode?:string;thread_title?:string;sql?:string;answer?:string;chart?:object;duration_ms?:number};
const Editor=dynamic(()=>import('@/components/editor/AceEditor'),{ssr:false});
const dash='—';
const actions={
  create_organization:'创建组织',rename_organization:'修改组织名称',publish:'发布模型',rollback:'回滚版本',
  import_project:'导入项目',update_project_settings:'修改项目设置',home_skill_config_changed:'更新项目技能',
  update_project_access:'更新访问控制',reset_project:'重置项目',change_organization_role:'修改组织角色',
  accept_organization_invite:'接受组织邀请',create_organization_api_key:'新建 API 密钥',revoke_organization_api_key:'撤销 API 密钥',update_organization_mcp:'修改组织 MCP 设置',update_project_mcp:'修改项目 MCP 开放状态',
};
const stamp=(at:number)=>moment.unix(at).format('YYYY-MM-DD HH:mm:ss');
const number=(value?:number)=>Number.isFinite(value)?new Intl.NumberFormat('en-US').format(value):dash;
const projectHref=(id:string)=>'/projects/'+encodeURIComponent(id)+'/home';
const threadHref=(project:string,thread:string)=>projectHref(project)+'/'+encodeURIComponent(thread);
const displayAction=(value?:string)=>value&&(actions[value]||value);
const badge=(value?:string)=>value?<Tag>{value}</Tag>:dash;

function projectLink(event:Event){
  return event.project_link&&event.project_id?<a href={projectHref(event.project_public_id||event.project_id)}>{event.project_name||event.project_id}</a>:event.project_name||dash;
}

function threadLink(event:Event,icon=false){
  return event.thread_link&&event.project_id&&event.thread_id?
    <a href={threadHref(event.project_public_id||event.project_id,event.thread_id)} target="_blank" rel="noopener noreferrer">
      {event.thread_id}{icon&&<> <ExportOutlined aria-hidden="true"/></>}
    </a>:event.thread_id||dash;
}

function columnSearch(key:keyof Event,label:string){
  const {sorter,...filter}=searchable<Event>(key as 'name'|'email',label);
  return filter;
}

function filterColumn(items:Event[],key:keyof Event,format?:(value:string)=>string){
  const values=[...new Set(items.map(item=>item[key]).filter((value):value is string=>typeof value==='string'&&Boolean(value)))];
  return {
    filterIcon:<FilterOutlined/>,
    filters:values.map(value=>({text:format?format(value):value,value})),
    onFilter:(value,item:Event)=>item[key]===value,
  };
}

function LogDetail({detail,error,onClose}:{detail?:Detail;error:string;onClose:()=>void}){
  const sql=detail?.sql;
  const metadata=detail?[
    ['模式',badge(detail.mode)],['讨论串 ID',threadLink(detail)],['讨论串名称',detail.thread_title||dash],
    ['问题',detail.question||dash],
    ['SQL',sql?<div className="thread-trace-sql">
      <header>SQL <Button type="text" size="small" icon={<CopyOutlined/>} aria-label="复制 SQL" onClick={async()=>{
        try{await writeClipboard(sql);message.success('已复制');}
        catch{message.error('无法访问剪贴板');}
      }}/></header>
      <Editor name="activity-log-sql" mode="sql" theme="tomorrow" value={sql} readOnly width="100%"
        height={Math.min(295,Math.max(100,sql.split('\n').length*20+18))+'px'} fontSize={13} showPrintMargin={false}
        highlightActiveLine={false} setOptions={{useWorker:false,tabSize:2}}/>
    </div>:dash],
    ['回答',detail.answer?<div className="activity-log-answer"><Markdown remarkPlugins={[remarkGfm]} disallowedElements={['img']}>{detail.answer}</Markdown></div>:dash],
    ['图表结构',detail.chart?<pre>{JSON.stringify(detail.chart,null,2)}</pre>:dash],
    ['输入 tokens',number(detail.input)],['输出 tokens',number(detail.output)],['已使用点数',dash],
    ['耗时（毫秒）',number(detail.duration_ms)],
  ]:[];
  return <Modal title="日志详情" open onCancel={onClose} footer={null} width={760}
    className="activity-log-detail" style={{top:16}} bodyStyle={{maxHeight:'calc(100dvh - 94px)',overflowY:'auto'}}>
    {error?<Alert showIcon type="error" message={error}/>:!detail?<Spin/>:<>
      <dl className="activity-log-summary">
        {[
          ['ID',detail.display_id],['时间戳',stamp(detail.at)],['用户',detail.actor],
          ['用户邮箱',detail.email||dash],['项目',projectLink(detail)],
          ['状态',<Tag key="status" color={detail.status==='Success'?'green':detail.status==='Failed'?'red':undefined}>{detail.status}</Tag>],
          ['类型',badge(detail.kind)],['操作类型',badge(displayAction(detail.action))],
        ].map(([label,value])=><div key={String(label)}><dt>{label}</dt><dd>{value}</dd></div>)}
      </dl>
      <h3>元数据</h3>
      <dl className="activity-log-metadata">{metadata.map(([label,value])=><div key={String(label)}>
        <dt>{label}</dt><dd>{value}</dd>
      </div>)}</dl>
    </>}
  </Modal>;
}

export default function OrganizationAudit({organizationId,tab,onTabChange}:{
  organizationId:string;tab:ActivityTab;onTabChange:(tab:ActivityTab)=>void;
}){
  const [dates,setDates]=useState<[Moment,Moment]>(()=>[moment().startOf('month'),moment().startOf('day')]);
  const [records,setRecords]=useState<Event[]>();
  const [listError,setListError]=useState('');
  const [activeId,setActiveId]=useState<string>();
  const [detail,setDetail]=useState<Detail>();
  const [detailError,setDetailError]=useState('');
  const root='/organizations/'+encodeURIComponent(organizationId)+'/activity';
  const start=dates[0].clone().startOf('day').unix();
  const end=dates[1].clone().add(1,'day').startOf('day').unix();
  useEffect(()=>{
    let current=true;
    setRecords(undefined);setListError('');
    const params=new URLSearchParams({source:tab,start:String(start),end:String(end)});
    api(root+'?'+params).then(value=>{if(current)setRecords(value);})
      .catch(error=>{if(current)setListError(error.message);});
    return ()=>{current=false;};
  },[tab,start,end,root]);
  useEffect(()=>{
    if(!activeId)return;
    let current=true;
    api(root+'/'+encodeURIComponent(activeId)).then(value=>{if(current)setDetail(value);})
      .catch(error=>{if(current)setDetailError(error.message);});
    return ()=>{current=false;};
  },[activeId,root]);
  const rows=records||[];
  const columns:ColumnsType<Event>=tab==='web'?[
    {title:'时间戳',dataIndex:'at',width:165,render:stamp},
    {title:'用户',dataIndex:'actor',width:135,...columnSearch('actor','用户')},
    {title:'用户邮箱',dataIndex:'email',width:200,ellipsis:true,render:value=>value||dash},
    {title:'项目',width:160,...columnSearch('project_name','项目'),render:(_,row)=>projectLink(row)},
    {title:'讨论串 ID',width:178,render:(_,row)=>threadLink(row,true)},
    {title:'问题',dataIndex:'question',width:225,ellipsis:true,render:value=>value||dash},
    {title:'类型',dataIndex:'kind',width:135,...filterColumn(rows,'kind'),render:badge},
    {title:'操作',dataIndex:'action',width:172,...filterColumn(rows,'action',displayAction),render:value=>badge(displayAction(value))},
    {title:'输入 TOKENS',dataIndex:'input',width:139,align:'right',render:number},
    {title:'缓存的输入 TOKENS',dataIndex:'cached_input',width:177,align:'right',render:number},
    {title:'输出 TOKENS',dataIndex:'output',width:135,align:'right',render:number},
    {title:'已使用点数',width:114,align:'right',render:()=>dash},
    {width:65,fixed:'right',align:'center',render:(_,row)=><Button type="link" size="small" onClick={()=>{
      setDetail(undefined);setDetailError('');setActiveId(row.id);
    }}>查看</Button>},
  ]:[
    {title:'时间戳',dataIndex:'at',width:180,render:stamp},
    {title:'API 类型',dataIndex:'api_type',width:162,...filterColumn(rows,'api_type'),render:badge},
    {title:'状态',dataIndex:'status',width:143,...filterColumn(rows,'status'),render:badge},
    {title:'来源',dataIndex:'source',width:125,...filterColumn(rows,'source')},
    {title:'问题 / SQL',dataIndex:'question',width:390,ellipsis:true,render:value=>value||dash},
    {title:'项目 ID',dataIndex:'project_public_id',width:190,...columnSearch('project_public_id','项目 ID'),render:value=>value||dash},
    {title:'讨论串 ID',dataIndex:'thread_id',width:195,...columnSearch('thread_id','讨论串 ID'),render:value=>value||dash},
    {title:'输入 TOKENS',dataIndex:'input',width:143,align:'right',render:number},
    {title:'输出 TOKENS',dataIndex:'output',width:143,align:'right',render:number},
  ];
  return <>
    <Tabs className="organization-members-tabs activity-log-tabs" activeKey={tab} onChange={key=>onTabChange(key as ActivityTab)}
      items={[{key:'web',label:'网页活动'},{key:'api',label:'API 活动'}]}/>
    <div className="thread-trace-filters activity-log-filters">
      <div><span>筛选条件：</span><DatePicker.RangePicker value={dates} allowClear={false} format="YYYY-MM-DD"
        placeholder={['开始日期','结束日期']} disabledDate={day=>day.isAfter(moment(),'day')}
        onChange={range=>{if(range?.[0]&&range[1])setDates([range[0],range[1]]);}}/></div>
    </div>
    {listError?<Alert showIcon type="error" message={listError}/>:<Table<Event> key={tab+':'+start+':'+end}
      className="activity-log-table" rowKey="id" size="small" loading={!records} dataSource={rows} columns={columns}
      scroll={{x:tab==='web'?2020:1670}} pagination={rows.length>10?{pageSize:10,showSizeChanger:false}:false}
      locale={{emptyText:<Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无数据"/>}}/>}
    {activeId&&<LogDetail detail={detail} error={detailError} onClose={()=>setActiveId(undefined)}/>}
  </>;
}
