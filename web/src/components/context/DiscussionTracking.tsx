import {writeClipboard} from './browserSupport';
import {useEffect,useState} from 'react';
import dynamic from 'next/dynamic';
import {Alert,Button,Checkbox,DatePicker,Drawer,Empty,Input,Modal,Popover,Select,Spin,Table,Tag,Tooltip,message} from 'antd';
import {CloseOutlined,CopyOutlined,ExportOutlined,FilterOutlined,InfoCircleOutlined,SearchOutlined} from '@ant-design/icons';
import type {ColumnsType} from 'antd/es/table';
import moment from 'moment';
import type {Moment} from 'moment';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import {api} from './api';

const Editor=dynamic(()=>import('@/components/editor/AceEditor'),{ssr:false});
const types={answer:'回答',chart:'图表',agent:'智能体功能'};
const ratings={positive:'正面',negative:'负面',none:'无反馈',comment:'已反馈'};
const statuses={completed:'成功',failed:'失败',clarifying:'等待澄清',cancelled:'已取消',expired:'已过期',review:'等待审批',queued:'排队中'};
const dateFormat='YYYY-MM-DD';
const stamp=(epoch:number)=>moment.unix(epoch).format('YYYY-MM-DD HH:mm:ss');
const defaultDates=():[Moment,Moment]=>[moment().startOf('month'),moment().startOf('day')];
const contains=(text:string|null,query:string)=>(text||'').toLowerCase().includes(query.trim().toLowerCase());

type Trace={
  id:string;thread_id:string;created_at:number;type:keyof typeof types;
  feedback_id:string|null;feedback_by:string|null;rating:'positive'|'negative'|'comment'|null;failure_reason:string|null;
};
type Member={id:string;name:string;email:string};
type Group={id:string;name:string;members:string[]};
type Traces={traces:Trace[];members:Member[];groups:Group[]};
type Detail={
  id:string;thread_id:string;thread_title:string;question:string;created_at:number;
  creator:string;creator_email:string;type:keyof typeof types;status:string;
  sql?:string;answer?:string;error?:string;result_expired:boolean;
};

function Copy({value,label}:{value:string;label:string}){
  return <Button type="text" size="small" icon={<CopyOutlined/>} title={label} aria-label={label} onClick={async()=>{
    try{await writeClipboard(value);message.success('已复制');}
    catch{message.error('无法访问剪贴板');}
  }}/>;
}

function TraceDetail({url,projectId,trace,onClose}:{url:string;projectId:string;trace:Trace;onClose:()=>void}){
  const [detail,setDetail]=useState<Detail>();
  const [problem,setProblem]=useState('');
  useEffect(()=>{
    let active=true;
    api(url+'/'+trace.id).then(value=>{if(active)setDetail(value);}).catch(error=>{if(active)setProblem(error.message);});
    return ()=>{active=false;};
  },[url,trace]);
  const sql=detail?.sql;
  return <Drawer title={detail?<div className="thread-trace-title">
    <div>{detail.question}</div>
    <a href={`/projects/${encodeURIComponent(projectId)}/threads/${encodeURIComponent(detail.thread_id)}`}
      target="_blank" rel="noopener noreferrer">
      讨论串 {detail.thread_id} · {detail.thread_title} <ExportOutlined aria-hidden="true"/>
    </a>
  </div>:'追踪详情'} placement="right" width="min(620px, 100vw)" visible={Boolean(trace)} onClose={onClose}>
    {problem?<Alert type="error" showIcon message={problem}/>:!detail?<Spin/>:<>
      <dl className="thread-trace-details">
        <div><dt>ID</dt><dd>{trace.feedback_id||detail.id}</dd></div>
        <div><dt>时间戳</dt><dd>{stamp(detail.created_at)}</dd></div>
        <div><dt>创建者</dt><dd>{detail.creator}</dd></div>
        <div><dt>类型</dt><dd>{types[detail.type]}</dd></div>
        <div><dt>创建者邮箱</dt><dd>{detail.creator_email||'—'}</dd></div>
        <div><dt>状态</dt><dd><Tag color={detail.status==='completed'?'green':detail.status==='failed'?'red':undefined}>
          {statuses[detail.status]||'进行中'}
        </Tag></dd></div>
      </dl>
      {detail.error&&<Alert type="error" showIcon message={detail.error}/>}
      {detail.result_expired&&<p className="thread-trace-muted">查询结果已超过保留期限。</p>}
      <section aria-label="SQL">
        <h3 className="thread-trace-field-title">SQL</h3>
        {sql?<div className="thread-trace-sql">
          <header>SQL <Copy label="复制 SQL" value={sql}/></header>
          <Editor name="trace-sql" mode="sql" theme="tomorrow" value={sql} readOnly
            width="100%" height={Math.min(280,Math.max(100,sql.split('\n').length*20+18))+'px'}
            fontSize={13} showPrintMargin={false} highlightActiveLine={false} setOptions={{useWorker:false,tabSize:2}}/>
        </div>:<p className="thread-trace-muted">—</p>}
      </section>
      <section aria-label="回答">
        <h3 className="thread-trace-field-title">回答</h3>
        {detail.answer?<ReactMarkdown remarkPlugins={[remarkGfm]} disallowedElements={['img']}>{detail.answer}</ReactMarkdown>:
          <p className="thread-trace-muted">—</p>}
      </section>
    </>}
  </Drawer>;
}

function FeedbackAuthors({data,value,onApply,onClose}:{data?:Traces;value:string[];onApply:(keys:string[])=>void;onClose:()=>void}){
  const [search,setSearch]=useState('');
  const [draft,setDraft]=useState(value);
  const setChecked=(key:string,checked:boolean)=>{
    setDraft(current=>checked?[...current,key]:current.filter(item=>item!==key));
  };
  return <Modal title="选择成员或群组" open onCancel={onClose} onOk={()=>onApply(draft)} okText="应用" cancelText="取消" centered>
    <Input prefix={<SearchOutlined aria-hidden="true"/>} aria-label="搜索成员或群组" placeholder="搜索成员或群组"
      value={search} onChange={event=>setSearch(event.target.value)} autoFocus/>
    <div className="thread-trace-people">
      <h4>成员</h4>
      {data?.members.filter(item=>contains(item.name+' '+item.email,search)).map(item=><div key={item.id}>
        <Checkbox checked={draft.includes('user:'+item.id)} onChange={event=>setChecked('user:'+item.id,event.target.checked)}>{item.name}</Checkbox><span>{item.email}</span>
      </div>)}
      {Boolean(data?.groups.length)&&<><h4>群组</h4>
        {data.groups.filter(item=>contains(item.name,search)).map(item=><div key={item.id}>
          <Checkbox checked={draft.includes('group:'+item.id)} onChange={event=>setChecked('group:'+item.id,event.target.checked)}>{item.name}</Checkbox>
        </div>)}</>}
    </div>
  </Modal>;
}

function HeaderSearch({label,value,setValue}:{label:string;value:string;setValue:(text:string)=>void}){
  return <span className="thread-trace-column-tools">{label}
    <Popover trigger="click" placement="bottomLeft" content={<Input allowClear aria-label={'搜索'+label} placeholder={'搜索'+label}
      value={value} onChange={event=>setValue(event.target.value)}/>}>
      <Button type="text" size="small" className={value?'thread-trace-active':''} icon={<SearchOutlined/>} aria-label={'打开'+label+'搜索'}/>
    </Popover>
  </span>;
}

function HeaderFilter({label,value,options,setValue,help}:{label:string;value?:string;options:{label:string;value:string}[];
  setValue:(value?:string)=>void;help?:string}){
  return <span className="thread-trace-column-tools">{label}
    {help&&<Tooltip title={help}><InfoCircleOutlined aria-label={help}/></Tooltip>}
    <Popover trigger="click" placement="bottomLeft" content={<Select value={value} options={options} onChange={setValue}
      placeholder="全部" aria-label={'筛选'+label} allowClear style={{minWidth:160}}/>}>
      <Button type="text" size="small" className={value?'thread-trace-active':''} icon={<FilterOutlined/>} aria-label={'打开'+label+'筛选'}/>
    </Popover>
  </span>;
}

export default function DiscussionTracking({projectId,publicId}:{projectId:string;publicId:string}){
  const url='/projects/'+encodeURIComponent(projectId)+'/thread-tracing';
  const [data,setData]=useState<Traces>();
  const [problem,setProblem]=useState('');
  const [dates,setDates]=useState(defaultDates);
  const [calendarOpen,setCalendarOpen]=useState(false);
  const [type,setType]=useState<keyof typeof types|'all'>('all');
  const [authors,setAuthors]=useState<string[]>([]);
  const [authorOpen,setAuthorOpen]=useState(false);
  const [threadId,setThreadId]=useState('');
  const [feedbackId,setFeedbackId]=useState('');
  const [rating,setRating]=useState<string>();
  const [failure,setFailure]=useState<string>();
  const [selected,setSelected]=useState<Trace>();
  useEffect(()=>{
    let active=true;
    api(url).then(value=>{if(active)setData(value);}).catch(error=>{if(active)setProblem(error.message);});
    return ()=>{active=false;};
  },[url]);

  const includedAuthors=new Set([
    ...authors.filter(key=>key.startsWith('user:')).map(key=>key.slice(5)),
    ...(data?.groups||[]).filter(group=>authors.includes('group:'+group.id)).flatMap(group=>group.members),
  ]);
  const available=data?.traces||[];
  const rows=available.filter(trace=>{
    const day=moment.unix(trace.created_at);
    return day.isBetween(dates[0],dates[1],'day','[]')&&(type==='all'||trace.type===type)&&
      (!authors.length||includedAuthors.has(trace.feedback_by))&&contains(trace.thread_id,threadId)&&
      contains(trace.feedback_id,feedbackId)&&(!rating||(trace.rating||'none')===rating)&&
      (!failure||trace.failure_reason===failure);
  });
  const total=rows.filter(item=>item.feedback_id).length;
  const positive=rows.filter(item=>item.rating==='positive').length;
  const negative=rows.filter(item=>item.rating==='negative').length;
  const percentage=(count:number)=>total?Math.round(count*100/total)+'%':'—';
  const reasons=new Map<string,number>();
  for(const trace of rows)if(trace.failure_reason)reasons.set(trace.failure_reason,(reasons.get(trace.failure_reason)||0)+1);
  const distribution=[...reasons.entries()].sort((a,b)=>b[1]-a[1]||a[0].localeCompare(b[0]));
  const failureOptions=[...new Set(available.map(item=>item.failure_reason).filter(Boolean))].sort().map(value=>({value,label:value}));
  const isDefault=defaultDates().every((date,index)=>date.isSame(dates[index],'day'));
  const filtered=!isDefault||type!=='all'||authors.length||threadId||feedbackId||rating||failure;
  const reset=()=>{
    setDates(defaultDates());setType('all');setAuthors([]);setThreadId('');setFeedbackId('');setRating(undefined);setFailure(undefined);
  };
  const columns:ColumnsType<Trace>=[
    {title:<HeaderSearch label="讨论串 ID" value={threadId} setValue={setThreadId}/>,dataIndex:'thread_id',ellipsis:true,width:166},
    {title:<HeaderSearch label="反馈 ID" value={feedbackId} setValue={setFeedbackId}/>,dataIndex:'feedback_id',ellipsis:true,width:166,render:value=>value||'—'},
    {title:'时间戳',dataIndex:'created_at',width:178,render:stamp,sorter:(a,b)=>a.created_at-b.created_at,defaultSortOrder:'descend'},
    {title:<HeaderFilter label="反馈" help="讨论串中的用户反馈" value={rating}
      options={Object.entries(ratings).map(([value,label])=>({value,label}))} setValue={setRating}/>,
      render:(_,trace)=>trace.rating?ratings[trace.rating]:'—',width:123},
    {title:<HeaderFilter label="建议的失败原因" value={failure} options={failureOptions} setValue={setFailure}/>,
      dataIndex:'failure_reason',ellipsis:true,width:192,render:value=>value||'—'},
    {title:'追踪 ID',width:162,render:(_,trace)=><div className="thread-trace-id">
      <span title={trace.id}>{trace.id}</span><Copy label="复制追踪 ID" value={trace.id}/>
    </div>},
    {title:'类型',width:112,render:(_,trace)=>types[trace.type]},
    {width:72,render:(_,trace)=><Button type="link" size="small" onClick={()=>setSelected(trace)}>查看</Button>},
  ];

  return <>
    <p className="thread-trace-muted">查看并分析讨论串，以优化 AI 表现。</p>
    <div className="thread-trace-filters">
      <div><span>筛选条件：</span>
        <DatePicker.RangePicker value={dates} open={calendarOpen} onOpenChange={setCalendarOpen} allowClear={false} format={dateFormat}
          placeholder={['开始日期','结束日期']} disabledDate={day=>day.isAfter(moment(),'day')}
          renderExtraFooter={()=><Button type="link" size="small" onClick={()=>{const today=moment().startOf('day');setDates([today,today]);setCalendarOpen(false);}}>今天</Button>}
          onChange={range=>{if(range?.[0]&&range[1])setDates([range[0],range[1]]);}}/>
      </div>
      <div><span>追踪类型：</span><Select aria-label="追踪类型" value={type} onChange={setType}
        options={[{value:'all',label:'全部'},...Object.entries(types).map(([value,label])=>({value,label}))]} style={{width:122}}/></div>
      <div><span>反馈者：</span><Button onClick={()=>setAuthorOpen(true)}>选择反馈者{authors.length>0?'（'+authors.length+'）':''}</Button></div>
      {filtered&&<Button className="thread-trace-clear" icon={<CloseOutlined/>} onClick={reset}>清除筛选</Button>}
    </div>
    {problem&&<Alert type="error" showIcon message={problem}/>}
    <Spin spinning={!data&&!problem}>
      <div className="thread-trace-summary">
        <section aria-label="此期间的反馈">
          <h2>此期间的反馈</h2>
          <strong>{total} 条反馈</strong>
          {!total&&<p className="thread-trace-muted">尚无反馈</p>}
          <div className="thread-trace-bar" aria-hidden="true">
            {total?(positive+negative?<><i className="positive" style={{flexGrow:positive}}/><i className="negative" style={{flexGrow:negative}}/>
              {total>positive+negative&&<i style={{flexGrow:total-positive-negative}}/>}</>:<i style={{flexGrow:1}}/>):
              Array.from({length:28},(_,index)=><i key={index}/>)}
          </div>
          <div className="thread-trace-legend">
            <span className="positive">正面 {positive}（{percentage(positive)}）</span>
            <span className="negative">负面 {negative}（{percentage(negative)}）</span>
            <span>无反馈 {rows.length-total}</span>
          </div>
        </section>
        <section aria-label="失败原因分布">
          <h2>失败原因分布</h2>
          <p className="thread-trace-muted">已反馈失败原因的分布</p>
          {distribution.length?<ul className="thread-trace-distribution">{distribution.map(([cause,count])=><li key={cause}>
            <span>{cause}</span><meter min={0} max={distribution[0][1]} value={count} aria-label={cause}/><b>{count}</b>
          </li>)}</ul>:<div className="thread-trace-empty-distribution">没有失败主题分布</div>}
        </section>
      </div>
      <Table<Trace> className="thread-trace-table" rowKey="id" columns={columns} dataSource={rows} size="small"
        scroll={{x:1190}} pagination={rows.length>20?{pageSize:20,showSizeChanger:false}:false}
        locale={{emptyText:<Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={<>
          <div>此期间没有反馈。</div><small>请放宽日期范围，或清除筛选条件。</small>
        </>}/>}}/>
    </Spin>
    {authorOpen&&<FeedbackAuthors data={data} value={authors} onClose={()=>setAuthorOpen(false)}
      onApply={keys=>{setAuthors(keys);setAuthorOpen(false);}}/>}
    {selected&&<TraceDetail key={selected.id} url={url} projectId={publicId} trace={selected} onClose={()=>setSelected(undefined)}/>}
  </>;
}
