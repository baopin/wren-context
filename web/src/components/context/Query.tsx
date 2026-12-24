import {requestId} from './browserSupport';
import {samples} from './SampleDatasets';
import {useEffect,useRef,useState} from 'react';
import dynamic from 'next/dynamic';
import {Alert,Button,Drawer,Dropdown,Input,Menu,Modal,Popover,Select,Space,Switch,Tag,message} from 'antd';
import {ArrowRightOutlined,ArrowUpOutlined,BarChartOutlined,CheckOutlined,CloseOutlined,CommentOutlined,DatabaseOutlined,DownOutlined,EllipsisOutlined,MenuUnfoldOutlined,PlusOutlined,RobotOutlined} from '@ant-design/icons';
import {api} from './api';
import AnalysisPermission from './AnalysisPermission';
import Results, {PendingResults} from './Results';
import Clarification,{Choice} from './Clarification';
import AnalysisApp,{Panel,Dates,Presentation} from './AnalysisApp';
import AppPlanReview from './AppPlanReview';
import ArtifactLibrary,{ArtifactItem} from './ArtifactLibrary';
import ThreadAnswer from './ThreadAnswer';
import ExploreHome from './ExploreHome';
import {LikeOutlined,DislikeOutlined,FolderOpenOutlined,QuestionCircleOutlined} from '@ant-design/icons';
import HomeSidebar from './HomeSidebar';
import EmbeddingMenu from './EmbeddingMenu';
import HomeModelMenu,{ModelChoice,ModelEffort} from './HomeModelMenu';

const Editor = dynamic(() => import('@/components/editor/AceEditor'), {ssr:false});
const inactive = new Set(['completed','failed','cancelled','expired','clarifying']);
const statusLabels = {
  queued:'排队中',retrieving:'读取上下文',generating:'生成 SQL',validating:'校验 SQL',
  executing:'查询中',summarizing:'整理结果',completed:'已完成',failed:'失败',
  cancelled:'已取消',expired:'已过期',clarifying:'等待澄清',
};

type Mode = 'ask' | 'query';
type HomeMode = 'adhoc' | 'interactive' | 'agent';
const modeLabels:Record<HomeMode,string> = {adhoc:'即席模式',interactive:'互动模式',agent:'智能体模式'};
const modeOptions=[
  {value:'agent',icon:RobotOutlined,description:'适合复杂任务，会花更多时间'},
  {value:'interactive',icon:CommentOutlined,description:'AI 灵活引导对话'},
] as const;
type Action = Mode | 'plan' | 'validate';
type Scope = {kind:'model' | 'metric';name:string};
type History = {id:string;title:string;created_at:number;folder_id?:string;home_mode?:HomeMode};
type Evidence = {retrieval_method?:string;source_ref:string;verification:string;excerpt:string};
type Run = {
  id:string; conversation_id:string; release_id:string; status:string; created_at:number; updated_at?:number;
  question?:string; sql?:string; continuation_id?:string; clarification?:string;
  home_mode?:HomeMode; skill?:string; usage?:Record<string,number>; clarification_options?:Choice[];
  plan_decision?:'approved'|'revise'|'cancelled'; result?:any; result_expired?:boolean; error?:{message:string}; evidence?:Evidence[];
  events?:{timestamp:number;type:string}[];
};
const errorMessage = (error:unknown) => error instanceof Error ? error.message : '请求未完成';
const demoName = '销售演示（合成数据）';

const keyFor = (user:string, project:string) => 'wren.conversation.' + user + '.' + project;
function remembered(key:string) {
  try { return sessionStorage.getItem(key) || undefined; } catch { return undefined; }
}
function remember(key:string, id?:string) {
  try { if (id) sessionStorage.setItem(key,id); else sessionStorage.removeItem(key); } catch {}
}

import ContinueDataSetup from './ContinueDataSetup';

export default function Query({project,capabilities,reload,admin,initialQuestion,initialScope,onFirstQuery,accountId,accountName,onNavigate,initialThreadId,clearThreadLink,startAtHome,canSetup}:{
  project:any;capabilities:any;reload:()=>Promise<void>;admin:boolean;initialQuestion?:string;
  initialThreadId?:string;clearThreadLink?:()=>void;startAtHome?:boolean;canSetup?:boolean;
  initialScope?:Scope;onFirstQuery?:()=>void;accountId:string;accountName:string;onNavigate:(page:string,tab?:string)=>void;
}) {
  const key = keyFor(accountId,project.id);
  const demo = project.name === demoName && Boolean(project.active_release_id)
    && project.models?.some(model => model.key === 'Orders' && model.definition.columns?.some(column => column.name === 'valid_sales'));
  const [models,setModels]=useState<ModelChoice[]>([]);
  const [embedding,setEmbedding]=useState('');
  const [modelProfile,setModelProfile]=useState('default');
  const [effortSelection,setEffortSelection]=useState<{modelId:string;effort:ModelEffort}>();
  const [skill,setSkill]=useState<string>();
  const [skillItems,setSkillItems]=useState<{id:string;label:string}[]>([]);
  const [skillOpen,setSkillOpen]=useState(false);
  const [folders,setFolders]=useState<{id:string;name:string}[]>([]);
  const [folderFilter,setFolderFilter]=useState<string>();
  const [artifacts,setArtifacts]=useState<ArtifactItem[]>();
  const [artifactTarget,setArtifactTarget]=useState<string>();
  const [sidebarExpanded,setSidebarExpanded]=useState(true);
  const [mobileSidebarOpen,setMobileSidebarOpen]=useState(false);
  const [smallViewport,setSmallViewport]=useState(false);
  const [modeOpen,setModeOpen]=useState(false);
  const modeButton=useRef<HTMLButtonElement>(null);
  const [connectionDismissed,setConnectionDismissed]=useState(false);
  const fileInput=useRef<HTMLInputElement>(null);
  const [ratings,setRatings]=useState<Record<string,boolean>>({});
  const defaultAvailable = capabilities?.model_configured && capabilities.model_status?.state !== 'failed';
  const [manualMode,setManualMode] = useState<Mode>();
  const classic=project.project_type==='classic';
  const askAvailable=Boolean(defaultAvailable || !classic&&models.some(item=>item.id!=='default'));
  const mode=manualMode || (askAvailable?'ask':'query');
  const [homeMode,setHomeMode] = useState<HomeMode>(classic?'interactive':'agent');
  const activeModelId=homeMode==='agent'?modelProfile:'default';
  const modelAvailable=activeModelId==='default'?defaultAvailable:models.some(item=>item.id===activeModelId);
  const selectedModel=models.find(item=>item.id===activeModelId);
  const effortEnabled=homeMode!=='adhoc'&&Boolean(selectedModel?.effort_enabled);
  const effort=effortSelection?.modelId===activeModelId?effortSelection.effort:undefined;
  useEffect(()=>{
    let current=true;
    api('/home/models').then((items:ModelChoice[])=>{
      if(!current) return;
      setModels(classic?items.filter(item=>item.id==='default'):items);
      const alternative=items.find(item=>item.id!=='default');
      if(!classic && !defaultAvailable && alternative && !remembered(key)){
        setHomeMode('agent');setModelProfile(alternative.id);
      }
    }).catch(error=>{if(current)setProblem(errorMessage(error));});
    return ()=>{current=false;};
  },[key,capabilities?.model_name,capabilities?.model_status?.state]);
  const [review,setReview] = useState(!project.sample_dataset);
  useEffect(()=>setReview(!project.sample_dataset),[project.id,project.sample_dataset,project.connection_revision]);
  const [attachments,setAttachments] = useState<{name:string;text:string}[]>([]);
  const [inspected,setInspected] = useState<string>();
  const [schemaOpen,setSchemaOpen] = useState(false);
  const [publishedModels,setPublishedModels] = useState<string[]>([]);
  const [question,setQuestion] = useState(initialQuestion || '');
  const [sql,setSql] = useState(() => demo ? 'SELECT region, SUM(valid_sales) AS sales FROM Orders GROUP BY region ORDER BY region' : '');
  const [scope,setScope] = useState<Scope | undefined>(initialScope);
  const [cid,setCid] = useState<string | undefined>(() => initialThreadId || (startAtHome?undefined:remembered(key)));
  const [conversations,setConversations] = useState<History[]>([]);
  const currentConversation=conversations.find(item=>item.id===cid);
  const [runs,setRuns] = useState<Run[]>([]);
  const [busy,setBusy] = useState<string>();
  const [problem,setProblem] = useState('');
  const [uncertain,setUncertain] = useState<{project_id:string;idempotency_key:string}>();
  const [streamProblem,setStreamProblem] = useState(false);
  const [refresh,setRefresh] = useState(0);
  const [charts,setCharts] = useState<Record<string,any>>({});
  const inFlight = useRef(false);
  const attachmentRequest=useRef(0);
  const completions = useRef<{caption:string;value:string;meta?:string}[]>([]);


  useEffect(() => {
    let current = true;
    completions.current = [];
    setPublishedModels([]);
    if (project.active_release_id) {
      api('/projects/'+project.id+'/lifecycle/releases/'+project.active_release_id+'/completions')
        .then(items => { if (current) {
          completions.current = items;
          setPublishedModels(items.filter(item => item.meta === '模型或视图').map(item => item.value));
        }}).catch(() => {});
    }
    return () => { current = false; };
  },[project.id,project.active_release_id]);

  useEffect(() => {
    let current = true;
    const load = async () => {
      try {
        const items:History[] = await api('/conversations?project_id='+project.id);
        if (!current) return;
        setConversations(items);
        if (!cid) return;
        const locked=items.find(item=>item.id===cid)?.home_mode;
        if(locked) setHomeMode(locked);
        if (!items.some(item => item.id === cid)) {
          remember(key);
          setCid(undefined);
          setRuns([]);
          if(initialThreadId===cid)setProblem('无法访问该讨论串。');
          return;
        }
        const history:Run[] = await api('/runs?'+new URLSearchParams({project_id:project.id,conversation_id:cid}));
        if (current) setRuns(history);
      } catch (error) {
        if (current) setProblem('无法读取会话。'+errorMessage(error));
      }
    };
    void load();
    return () => { current = false; };
  },[project.id,cid,key,refresh]);

  useEffect(()=>{
    let current=true;
    Promise.all([api('/home/folders?project_id='+project.id),api('/home/skills?project_id='+project.id)])
      .then(([items,availableSkills])=>{if(current){setFolders(items);setSkillItems(availableSkills);}})
      .catch(error=>{if(current)setProblem(errorMessage(error));});
    return ()=>{current=false;};
  },[project.id,refresh]);

  useEffect(()=>{
    const viewport=window.matchMedia('(max-width: 760px)');
    const update=()=>{setSmallViewport(viewport.matches);if(!viewport.matches)setMobileSidebarOpen(false);};
    update();
    viewport.addEventListener('change',update);
    return ()=>viewport.removeEventListener('change',update);
  },[]);

  const reloadArtifacts=()=>api('/home/artifacts?project_id='+project.id).then(setArtifacts);
  useEffect(()=>{
    let current=true;
    api('/home/artifacts?project_id='+project.id).then(items=>{if(current)setArtifacts(items);})
      .catch(error=>{if(current)setProblem(errorMessage(error));});
    return ()=>{current=false;};
  },[project.id,refresh]);

  const liveIds = runs.filter(run => !inactive.has(run.status)).map(run => run.id).sort().join(',');
  useEffect(() => {
    if (!liveIds) {setStreamProblem(false);return;}
    let current = true;
    const sources = liveIds.split(',').map(id => {
      const stream = new EventSource('/api/runs/'+id+'/events');
      let updating = false;
      let pending = false;
      let latestStatus:string | undefined;
      const update = async () => {
        if (!current) return;
        if (updating) { pending = true; return; }
        updating = true;
        try {
          do {
            pending = false;
            const run:Run = await api('/runs/'+id);
            if (!current) return;
            latestStatus = run.status;
            setRuns(old => old.map(item => item.id === id ? run : item));
            if (inactive.has(run.status)) {
              if (run.status === 'completed' && run.result?.columns) onFirstQuery?.();
              stream.close();
              return;
            }
          } while (pending && current);
        } catch {
          if (current) setStreamProblem(true);
          stream.close();
        } finally {
          updating = false;
        }
      };
      stream.onmessage = () => void update();
      stream.onerror = () => {
        stream.close();
        void update().then(() => {
          if (current && (!latestStatus || !inactive.has(latestStatus))) {
            setStreamProblem(true);
          }
        });
      };
      return stream;
    });
    return () => { current = false; sources.forEach(stream => stream.close()); };
  },[liveIds,refresh]);

  const perform = async (label:string,action:()=>Promise<void>) => {
    if (inFlight.current) return;
    inFlight.current = true;
    setBusy(label);
    setProblem('');
    try { await action(); } catch (error) { setProblem(errorMessage(error)); }
    finally { inFlight.current = false; setBusy(undefined); }
  };

  const changeConversation = (id?:string) => {
    setUncertain(undefined);
    if(initialThreadId&&id!==initialThreadId)clearThreadLink?.();
    setRuns([]);
    setCid(id);
    if(!id)setManualMode(undefined);
    const nextMode=conversations.find(item=>item.id===id)?.home_mode;
    setHomeMode(previous=>nextMode||(previous==='adhoc'&&!classic?'agent':previous));
    setModeOpen(false);
    remember(key,id);
    setProblem('');
    setStreamProblem(false);
    setQuestion('');
    attachmentRequest.current++;
    setAttachments([]);
    setInspected(undefined);
  };

  const submit = (action:Action = mode, suggested?:string) => {
    const input = (action === 'ask' ? (suggested??question) : sql).trim();
    if (!input || !project.active_release_id || (action === 'ask' && !modelAvailable)) return;
    return perform(action,async () => {
      const lookup={project_id:project.id,idempotency_key:requestId()};
      setUncertain(undefined);
      const run:Run = await api('/runs','POST',{
        ...lookup,mode:action,[action === 'ask' ? 'question' : 'sql']:input,
        conversation_id:cid,scope:action === 'ask' ? scope : undefined,
        ...(action === 'ask' ? {home_mode:homeMode,review,home_analysis:true,attachments:homeMode === 'agent' && attachments.length ? attachments : undefined,
          embedding_profile:embedding||undefined,
          model_profile:homeMode==='agent'?modelProfile:undefined,
          effort:effortEnabled?effort:undefined,skill:homeMode==='agent'?skill:undefined} : {}),
        expected_release_id:project.active_release_id,
      },AbortSignal.timeout(12000)).catch(error=>{
        if(!error.status||error.status>=500)setUncertain(lookup);
        throw error;
      });
      if (!cid) {
        setCid(run.conversation_id);
        remember(key,run.conversation_id);
      }
      setRuns(old => old.some(item => item.id === run.id) ? old : [...old,run]);
      if (action === 'ask'&&!suggested) { setQuestion(''); attachmentRequest.current++; setAttachments([]); setSkill(undefined); }
    });
  };

  const clarify = (run:Run,detail:string,skip=false) => {
    const answer = detail.trim();
    if (!answer && !skip) { message.warning('请先填写业务口径'); return; }
    return perform(run.id,async () => {
      const next:Run = await api('/runs/'+run.id+'/clarify','POST',{answer,skip});
      setRuns(old => [...old.map(item => item.id === run.id
        ? {...item,status:'completed',continuation_id:next.id} : item),next]);
    });
  };

  const showDefinition = async (evidence:Evidence,run:Run) => {
    try {
      const params = new URLSearchParams({path:evidence.source_ref});
      const source = await api('/projects/'+project.id+'/lifecycle/releases/'+run.release_id+'/definition?'+params);
      Modal.info({title:source.source_ref+' · '+source.revision,
        content:<pre style={{whiteSpace:'pre-wrap',maxHeight:'60vh',overflow:'auto'}}>{source.text}</pre>,width:800});
    } catch (error) { message.error(errorMessage(error)); }
  };

  const pin = (run:Run) => perform('pin-'+run.id,async () => {
    const boards = await api('/dashboards?project_id='+project.id);
    const board = boards[0] || await api('/dashboards','POST',{project_id:project.id,name:'我的分析看板'});
    const card = {id:requestId(),title:run.question?.split('\n')[0] || 'SQL 查询',sql:run.result.sql,
      release_id:run.release_id,run_id:run.id,chart:charts[run.id]};
    await api('/dashboards/'+board.id,'PUT',{...board,cards:[...board.cards,card]});
    message.success('已加入 '+board.name);
  });

  const rename = () => {
    let title = conversations.find(item => item.id === cid)?.title || '';
    Modal.confirm({title:'重命名会话',content:<Input defaultValue={title} aria-label="会话名称" onChange={event => { title = event.target.value; }}/>,
      onOk:async () => { await api('/conversations/'+cid,'PATCH',{title}); setRefresh(value => value+1); }});
  };

  const remove = () => Modal.confirm({title:'删除会话及结果？',onOk:async () => {
    await api('/conversations/'+cid,'DELETE');
    changeConversation();
    setRefresh(value => value+1);
  }});

  const refreshHistory = () => {
    setStreamProblem(false);
    setProblem('');
    setRefresh(value => value+1);
  };

  const useSql = (value:string) => {
    setSql(value);
    setManualMode('query');
    setInspected(undefined);
    document.querySelector('[aria-label="查询输入"]')?.scrollIntoView({block:'nearest'});
  };

  const approve = (run:Run,selection?:{panel_ids:string[];date_filter:boolean}) => perform('approve-'+run.id,async () => {
    const next:Run = await api('/runs/'+run.id+'/approve','POST',selection || {});
    setRuns(old => [...old.filter(item=>item.id!==next.id).map(item=>item.id===run.id
      ? {...item,plan_decision:'approved' as const}:item),next]);
    setInspected(undefined);
  });

  const cancelRun=(run:Run)=>perform('cancel-'+run.id,async()=>{
    const next=await api('/runs/'+run.id+'/cancel','POST',{});
    setRuns(old=>old.map(item=>item.id===run.id?next:item));
  });
  const decide=(run:Run,decision:'revise'|'cancelled',detail='')=>perform('decision-'+run.id,async()=>{
    const response=await api('/runs/'+run.id+'/plan-decision','POST',{decision,detail});
    setRuns(old=>[...old.map(item=>item.id===run.id?response.plan:item),...(response.next?[response.next]:[])]);
  });
  const revise=(run:Run)=>{
    let detail='';
    Modal.confirm({title:'调整计划',content:<Input.TextArea aria-label="计划修改要求" maxLength={1500}
      onChange={e=>{detail=e.target.value;}}/>,onOk:()=>decide(run,'revise',detail)});
  };
  const filterApp=(run:Run,values:Dates)=>perform('app-filter',async()=>{
    const next:Run=await api('/runs/'+run.id+'/app-filter','POST',values);
    setRuns(old=>[...old,next]);setInspected(next.id);
  });
  const saveArtifact=(run:Run,presentation:Presentation)=>{
    let shared=false;
    Modal.confirm({title:'保存到产物库',okText:'确定',cancelText:'取消',content:admin?<Space>
      <Switch aria-label="向项目成员共享" onChange={value=>{shared=value;}}/>向项目成员共享
    </Space>:'保存到个人产物库。',onOk:()=>perform('artifact',async()=>{
      await api('/runs/'+run.id+'/artifact','POST',{shared,presentation});
      setRefresh(old=>old+1);message.success('已保存到产物库');
    })});
  };

  const createFolder=()=>{
    let name='';
    Modal.confirm({title:'新建个人文件夹',content:<Input aria-label="文件夹名称" onChange={e=>{name=e.target.value;}}/>,
      onOk:()=>perform('folder',async()=>{
        const item=await api('/home/folders','POST',{project_id:project.id,name});
        setFolders(old=>[...old,item]);setFolderFilter(item.id);
      })});
  };
  const moveConversation=()=>{
    let id=currentConversation?.folder_id || '';
    Modal.confirm({title:'移动讨论串',content:<Select aria-label="目标文件夹" defaultValue={id} style={{width:'100%'}}
      options={[{value:'',label:'未分类'},...folders.map(item=>({value:item.id,label:item.name}))]} onChange={value=>{id=value;}}/>,
      onOk:()=>perform('move',async()=>{
        await api('/conversations/'+cid,'PATCH',{folder_id:id || null});
        setRefresh(value=>value+1);
      })});
  };

  const saveView = (run:Run) => {
    let name = 'analysis_'+run.id.slice(0,8);
    Modal.confirm({title:'将结果保存为视图',okText:'确定',cancelText:'取消',
      content:<Input aria-label="视图名称" defaultValue={name} onChange={event => { name=event.target.value; }}/>,
      onOk:async () => {
        name=name.trim();
        if (!name || project.views?.some(view => view.key === name)) throw new Error('请填写未使用的视图名称');
        try {
          await api('/projects/'+project.id+'/entities/views/'+encodeURIComponent(name),'PUT',{
            definition:{name,statement:run.result.sql},base_revision:project.draft_revision,
          });
          await reload();
          message.success('已保存到视图草稿，发布后可复用');
        } catch (error) { message.error(errorMessage(error)); throw error; }
      },
    });
  };

  const saveInstruction = (run:Run) => {
    let content=run.result.suggested_instruction;
    Modal.confirm({title:'核对并保存建议口径',
      content:<Input.TextArea aria-label="业务规则" rows={4} defaultValue={content} onChange={event => { content=event.target.value; }}/>,
      onOk:async () => {
        try {
          if (!content.trim()) throw new Error('请填写规则内容');
          await api('/projects/'+project.id+'/knowledge','PUT',{
            path:'rules/home_'+run.id+'.md',content:content.trim(),base_revision:project.draft_revision,
          });
          await reload();
          message.success('已保存到业务知识草稿');
        } catch (error) { message.error(errorMessage(error)); throw error; }
      },
    });
  };
  const [dismissedRules,setDismissedRules] = useState<string[]>([]);
  const detailRun = runs.find(run => run.id === inspected);
  const sample=samples.find(s=>s.id===project.sample_dataset);
  const statuses = [...runs].sort((a,b) => a.created_at-b.created_at);
  const latest=statuses[statuses.length-1];
  const main=useRef<HTMLDivElement>(null);
  useEffect(()=>{
    const el=main.current;
    if(el&&cid&&latest?.id)el.scrollTop=el.scrollHeight;
    else if(el&&!cid)el.scrollTop=0;
  },[cid,latest?.id,latest?.status]);
  const choiceDisabled=Boolean(busy || currentConversation?.home_mode);
  const modelLabel=selectedModel?.label||(activeModelId==='default'?capabilities?.model_name:undefined);
  const addMenuItems=[
    {key:'files',label:'添加文件',disabled:homeMode!=='agent'},
    {key:'skills',label:'使用技能',disabled:homeMode!=='agent',children:[
      ...skillItems.map(({id,label})=>({key:'skill:'+id,label})),
      ...(admin?[{type:'divider' as const},{key:'skill-settings',label:'管理技能'}]:[]),
    ]},
    {key:'schema',label:'探索已发布结构',disabled:!publishedModels.length},
  ];
  const discussions=folderFilter?conversations.filter(item=>item.folder_id===folderFilter):conversations;
  const visibleDiscussionIds=new Set(discussions.map(item=>item.id));
  const sidebarArtifacts=folderFilter?artifacts?.filter(item=>visibleDiscussionIds.has(item.conversation_id)):artifacts;
  const sidebarVisible=sidebarExpanded&&!smallViewport;
  const sidebar=<HomeSidebar folders={folders} folderId={folderFilter} discussions={discussions} conversationId={cid}
    artifacts={sidebarArtifacts} busy={Boolean(busy)} onFolder={setFolderFilter} onNewFolder={createFolder}
    onDiscussion={id=>{changeConversation(id);setMobileSidebarOpen(false);}}
    onArtifact={id=>{setMobileSidebarOpen(false);setArtifactTarget(id||'');}}
    onCollapse={()=>{if(smallViewport)setMobileSidebarOpen(false);else setSidebarExpanded(false);}}/>;
  return <div className={'home-workbench'+(cid?' home-thread':'')+(sidebarVisible?' home-sidebar-expanded':'')}>
    {sidebarVisible?<aside className="home-sidebar" aria-label="首页侧栏">{sidebar}</aside>:
      <aside className="home-rail" aria-label="首页侧栏工具">
        <Button type="text" title="展开侧栏" aria-label="展开侧栏" icon={<MenuUnfoldOutlined/>}
          onClick={()=>{if(smallViewport)setMobileSidebarOpen(true);else setSidebarExpanded(true);}}/>
        <Button type="text" title="用量统计" aria-label="用量统计" icon={<BarChartOutlined/>} onClick={()=>perform('usage',async()=>{
          const totals=await api('/home/usage?project_id='+project.id+'&days=7');
          Modal.info({title:'最近 7 天我的模型用量',width:620,
            content:totals.models.length?<ul>{totals.models.map(item=><li key={item.model}>
              {item.model} · {item.runs} 轮 · 输入 {item.input.toLocaleString()} · 缓存输入 {item.cached_input.toLocaleString()} · 输出 {item.output.toLocaleString()}
            </li>)}</ul>:<p>没有已记录的模型用量。</p>});
        })}/>
      </aside>}
    {smallViewport&&<Drawer title="首页侧栏" headerStyle={{display:'none'}} closable={false} width="min(280px, 86vw)"
      bodyStyle={{padding:0}} placement="left" visible={mobileSidebarOpen} onClose={()=>setMobileSidebarOpen(false)}
      destroyOnClose>{sidebar}</Drawer>}
    <div className="home-main" ref={main}>
    {!cid&&canSetup&&!project.active_release_id&&!project.connection_configured?
      <ContinueDataSetup onContinue={()=>onNavigate('setup')}/>:<>
    {!cid && <div className="home-welcome"><h2>嗨 {accountName}，想了解什么？</h2></div>}
    {!cid&&!project.active_release_id&&!connectionDismissed&&<div className="home-notice">
      <DatabaseOutlined/>
      <button type="button" className="home-notice-action" onClick={()=>onNavigate(admin?'connection':'models')}>
        来看看你的数据！连接你的数据库，Wren AI 就能回答你的数据问题。 <ArrowRightOutlined/>
      </button>
      <Button type="text" size="small" aria-label="关闭数据接入提示" icon={<CloseOutlined/>} onClick={()=>setConnectionDismissed(true)}/>
    </div>}
    {cid&&<div className="home-thread-header">
      <h2>{currentConversation?.title || '讨论串'}</h2>
      <Button type="text" className="thread-move" icon={<FolderOpenOutlined/>} disabled={Boolean(busy)} onClick={moveConversation}>移至</Button>
      <Dropdown trigger={['click']} overlay={<Menu selectable={false} onClick={({key})=>{
        if(key==='rename')rename();
        if(key==='move')moveConversation();
        if(key==='delete')remove();
      }} items={[{key:'rename',label:'重命名'},{key:'move',label:'移动至文件夹'},{key:'delete',label:'删除会话',danger:true}]}/>}>
        <Button type="text" aria-label="讨论串操作" disabled={Boolean(busy)} icon={<EllipsisOutlined/>}/>
      </Dropdown>
    </div>}
    {!project.active_release_id && <Alert showIcon type="warning" message="项目尚未发布，发布语义模型后即可查询。" action={<Button onClick={() => onNavigate('models')} size="small">查看模型</Button>}/>}
    {capabilities?.model_status?.state === 'failed' &&
      <Alert showIcon type="error" message="模型服务测试失败。请联系管理员，或使用 SQL 查询。"/>}
    {capabilities && !capabilities.model_configured &&
      <Alert showIcon type="info" message="默认模型尚未配置，可使用 SQL 查询。"/>}
    <section className="home-composer" aria-label="查询输入">
      {mode==='ask'?<>
        {(scope||skill&&homeMode==='agent'||attachments.length>0&&homeMode==='agent')&&<div className="home-input-tags">
          {scope&&<Tag closable onClose={()=>setScope(undefined)}>{scope.kind==='metric'?'指标':'模型'} {scope.name}</Tag>}
          {homeMode==='agent'&&skill&&<Tag closable onClose={()=>setSkill(undefined)}>{skillItems.find(item=>item.id===skill)?.label||skill}</Tag>}
          {homeMode==='agent'&&attachments.map((item,index)=><Tag key={item.name+index} closable
            onClose={()=>setAttachments(old=>old.filter((_,i)=>i!==index))}>{item.name}</Tag>)}
          {homeMode==='agent'&&attachments.length>0&&<span className="muted">附件正文会作为本轮模型参考。</span>}
        </div>}
        <div className="home-compose-body">
          <Dropdown trigger={['click']} visible={skillOpen} onVisibleChange={setSkillOpen} overlay={<Menu selectable={false}
            triggerSubMenuAction="click" items={addMenuItems} onClick={({key})=>{
              setSkillOpen(false);
              if(key==='files')fileInput.current?.click();
              if(key==='schema')setSchemaOpen(true);
              if(key==='skill-settings')onNavigate('settings','home-skills');
              if(key.startsWith('skill:'))setSkill(key.slice(6));
            }}/>}>
            <Button type="text" aria-label="添加文件或使用技能" title="添加文件或使用技能" icon={<PlusOutlined/>}/>
          </Dropdown>
          <Input.TextArea aria-label="业务问题" autoSize={{minRows:2,maxRows:8}}
            placeholder={cid?'提出后续问题以进一步探索你的数据':'提问以探索你的数据'} bordered={false}
            value={question} maxLength={5000} onChange={event=>setQuestion(event.target.value)}
            onKeyDown={event=>{
              if(homeMode==='agent'&&!question&&event.key==='/'){event.preventDefault();setSkillOpen(true);return;}
              if(event.key==='Enter'&&!event.shiftKey&&!event.nativeEvent.isComposing&&event.keyCode!==229){event.preventDefault();void submit();}
            }}/>
          <Button aria-label="运行" title="发送问题" type="primary" icon={<ArrowUpOutlined/>} loading={busy==='ask'}
            disabled={Boolean(busy)||!project.active_release_id||!question.trim()||!modelAvailable} onClick={()=>submit()}/>
        </div>
        <input ref={fileInput} hidden aria-label="添加文本参考" type="file" accept=".txt,.md,.csv,.json" multiple
          onChange={async event=>{
            const files=Array.from(event.target.files||[]);event.target.value='';
            const request=++attachmentRequest.current;
            if(!files.length)return;
            if(files.length>4||files.some(file=>!/\.(txt|md|csv|json)$/i.test(file.name))||
              files.reduce((sum,file)=>sum+file.size,0)>32768){
              message.warning('只支持 TXT、Markdown、CSV 和 JSON，最多 4 个，总计 32 KiB');return;
            }
            try{
              const next=await Promise.all(files.map(async file=>{
                const text=new TextDecoder('utf-8',{fatal:true}).decode(await file.arrayBuffer());
                if(text.includes('\u0000'))throw new Error();
                return {name:file.name.slice(0,150),text};
              }));
              if(attachmentRequest.current===request)setAttachments(next);
            }catch{message.error('无法读取 UTF-8 文本');}
          }}/>
      </>:<Editor name="query-editor" mode="sql" theme="tomorrow" width="100%" height="140px" fontSize={14}
        value={sql} onChange={setSql} onLoad={editor=>{
          editor.completers=[{getCompletions:(_editor,_session,_position,prefix,callback)=>
            callback(null,completions.current.filter(item=>item.caption.toLowerCase().includes(prefix.toLowerCase())).slice(0,40))}];
        }} setOptions={{useWorker:false,enableBasicAutocompletion:true}}/>}
      <div className="home-compose-footer">
        {mode==='ask'&&<HomeModelMenu models={models} selectedId={activeModelId}
          label={modelLabel} effort={effort} effortEnabled={effortEnabled}
          disabled={Boolean(busy)} disabledModel={id=>Boolean(busy)||id==='default'&&!defaultAvailable||
            id!=='default'&&homeMode!=='agent'&&choiceDisabled}
          onModel={id=>{
            setModelProfile(id);setEffortSelection(undefined);
            if(id!=='default'&&homeMode!=='agent')setHomeMode('agent');
          }} onEffort={value=>setEffortSelection({modelId:activeModelId,effort:value})}
        />}
        {mode==='ask'&&<EmbeddingMenu key={key} selected={embedding} onChange={setEmbedding} disabled={Boolean(busy)}/>}
        {mode==='ask'?<>
          <Popover trigger="click" placement="topLeft" open={modeOpen} onOpenChange={setModeOpen} destroyTooltipOnHide
            overlayClassName="home-mode-popover"
            content={<div id="home-mode-options" className="home-mode-menu" role="dialog" aria-label="问答模式"
              onKeyDown={event=>{
                if(event.key==='Escape'){event.stopPropagation();setModeOpen(false);modeButton.current?.focus();}
              }}>
              {modeOptions.filter(option=>!classic||option.value!=='agent').map(({value,icon:ModeIcon,description})=>{
                const selected=homeMode===value;
                const locked=Boolean(currentConversation?.home_mode&&!selected);
                return <div key={value} className={selected?'home-mode-card home-mode-card-selected':'home-mode-card'}>
                  <button type="button" aria-pressed={selected} className="home-mode-option"
                    title={locked?'新建讨论串可切换问答模式':undefined}
                    disabled={Boolean(busy)||locked||!defaultAvailable&&(value!=='agent'||!askAvailable)}
                    onClick={()=>{
                      setHomeMode(value);
                      if(value==='agent'&&!defaultAvailable&&modelProfile==='default'){
                        const alternative=models.find(item=>item.id!=='default');
                        if(alternative)setModelProfile(alternative.id);
                      }
                      if(value==='interactive'){setModeOpen(false);modeButton.current?.focus();}
                    }}>
                    <strong><ModeIcon aria-hidden="true"/>{modeLabels[value]}{selected&&<CheckOutlined className="home-mode-check" aria-hidden="true"/>}</strong>
                    <span>{description}</span>
                  </button>
                  {value==='agent'&&selected&&<label className="home-review">
                    <span>先审阅计划，批准后再执行</span>
                    <Switch size="small" aria-label="先审阅计划" disabled={Boolean(busy)} checked={review} onChange={setReview}/>
                  </label>}
                  {value==='agent'&&selected&&admin&&!project.sample_dataset&&project.active_release_id&&modelAvailable&&
                    <AnalysisPermission key={project.id+activeModelId+project.connection_revision} projectId={project.id} profile={activeModelId}/>}
                </div>;
              })}
            </div>}>
            <Button ref={modeButton} type="text" aria-label="分析模式" aria-haspopup="dialog" aria-expanded={modeOpen}
              aria-controls={modeOpen?'home-mode-options':undefined}>
              {homeMode==='adhoc'?'历史会话':modeLabels[homeMode]} <DownOutlined aria-hidden="true"/>
            </Button>
          </Popover>
          <span className="home-enter-hint">按 Enter ↵ 发送</span>
        </>:<div className="home-sql-actions">
          <Button type="text" disabled={Boolean(busy)||!askAvailable} onClick={()=>setManualMode('ask')}>返回提问</Button>
          <Button aria-label="运行" type="primary" loading={busy==='query'} disabled={Boolean(busy)||!project.active_release_id||!sql.trim()} onClick={()=>submit()}>运行 SQL</Button>
          <Button disabled={!sql.trim()||!project.active_release_id||Boolean(busy)} onClick={()=>submit('plan')}>查看计划</Button>
          <Button disabled={!sql.trim()||!project.active_release_id||Boolean(busy)} onClick={()=>submit('validate')}>只校验</Button>
        </div>}
      </div>
    </section>
    {!cid && <section className="home-start">
      {project.active_release_id&&project.access?.modeling!==false&&!scope&&(mode==='ask'||!askAvailable)&&
        <ExploreHome key={[project.id,project.active_release_id,project.connection_revision].join('/')} project={project}
          sample={sample?.label} enabled={!!modelAvailable&&!busy&&!attachments.length&&!skill}
          review={homeMode==='agent'&&review} ask={text=>submit('ask',text)}
          modelAvailable={!!modelAvailable} fixedBusy={!!busy||!!attachments.length||!!skill}
          onFixed={run=>{setCid(run.conversation_id);remember(key,run.conversation_id);setRuns([run]);}}/>}
      {Boolean(conversations.length)&&<><h3>最近的讨论串</h3><ul>{conversations.slice(0,3).map(item=><li key={item.id}>
        <button title={item.title} type="button" disabled={Boolean(busy)} onClick={()=>changeConversation(item.id)}>{item.title}</button>
        <time className="muted" dateTime={new Date(item.created_at*1000).toISOString()}>{new Intl.DateTimeFormat('zh-CN',{
          ...(new Date(item.created_at*1000).toDateString()===new Date().toDateString()?{hour:'2-digit',minute:'2-digit'}:{month:'short',day:'numeric'}),
        }).format(new Date(item.created_at*1000))}</time>
      </li>)}</ul></>}
    </section>}
    <Drawer title="已发布的模型、视图和字段" width="min(720px, 100vw)" visible={schemaOpen} onClose={() => setSchemaOpen(false)}>
      {publishedModels.map(name => <details key={name} className="query-details"><summary>{name}</summary>
        <ul>{completions.current.filter(item => item.meta === name).map(item => <li key={item.caption}>{item.value}</li>)}</ul>
      </details>)}
    </Drawer>
    {problem && <Alert showIcon closable type="error" message={problem} onClose={() => setProblem('')}/>}
    {uncertain?.project_id===project.id && uncertain && <Alert showIcon type="warning"
      message="提交结果尚未确认。请先查原任务，避免重复执行。"
      action={<Button size="small" disabled={Boolean(busy)} onClick={()=>perform('lookup',async()=>{
        const found:Run=await api('/run-status','POST',uncertain,AbortSignal.timeout(12000));
        setUncertain(undefined);
        if(found.conversation_id!==cid){
          setCid(found.conversation_id);remember(key,found.conversation_id);setRuns([found]);
        }else setRuns(old=>[...old.filter(r=>r.id!==found.id),found]);
      })}>查原任务</Button>}/>}
    {(streamProblem || (problem && cid)) && <Alert showIcon type="warning"
      message="可以重新获取任务状态，已提交的查询不会再次执行。"
      action={<Button size="small" onClick={refreshHistory}>刷新会话</Button>}/>}
    {!statuses.length && (cid||mode==='query') && <PendingResults text="运行问题或 SQL 后，在这里查看结果。"/>}
    {statuses.map(run => <section className="run" aria-label="查询任务" key={run.id}>
      {run.evidence?.some(item=>item.retrieval_method==='keyword_after_timeout')&&
        <Alert showIcon type="warning" message="向量检索超时，本次已按关键词检索，保留必选规则。"/>}
      {run.question&&<div className="thread-prompt">
        <span>{accountName} · {new Date(run.created_at*1000).toLocaleString('sv-SE')}</span>
        <p>{run.question}</p>
      </div>}
      {(!run.question||run.status!=='completed')&&<Space wrap><Tag color={run.status === 'clarifying' ? 'gold' : run.status === 'completed' ? 'green' : undefined}>
        {run.result?.review_required ? '计划已生成' : run.continuation_id ? '澄清已提交' : statusLabels[run.status] || run.status}</Tag>{run.home_mode && <Tag>{modeLabels[run.home_mode]}</Tag>}{!run.question&&<strong>{run.sql}</strong>}</Space>}
      {!inactive.has(run.status) &&
        <Button size="small" disabled={Boolean(busy)} onClick={() => perform('cancel-'+run.id,async () => {
          const updated = await api('/runs/'+run.id+'/cancel','POST',{});
          setRuns(old => old.map(item => item.id === run.id ? updated : item));
        })}>取消任务</Button>}
      {run.status === 'cancelled' && <Alert type="info" message="已发出停止请求。远端模型或数据库是否停止，以诊断记录为准。"/>}
      {run.error && <Alert showIcon type="error" message={run.error.message}/>}
      {run.status === 'clarifying' && <Clarification prompt={run.clarification || '请补充查询口径'}
        options={run.clarification_options || []} busy={Boolean(busy)}
        onSubmit={answer=>clarify(run,answer)} onCancel={()=>cancelRun(run)}
        onSkip={run.home_mode && run.home_mode!=='adhoc'?()=>clarify(run,'',true):undefined}/>}
      {run.usage && Object.keys(run.usage).length>0 && <Popover title="本轮模型用量" content={<dl>
        {Object.entries(run.usage).map(([key,value])=><div key={key}>
          <dt>{({input:'输入 token',cached_input:'缓存输入 token',output:'输出 token'})[key] || key}</dt><dd>{value.toLocaleString()}</dd>
        </div>)}</dl>}><Button size="small">用量</Button></Popover>}
      {run.result_expired && <Alert message="结果已过期，可重新运行查询。"/>}
      {run.result ? <>
        {run.question&&run.events?.length>0&&run.status==='completed'&&
          <details className="thread-steps"><summary>思考完成 · {run.events.filter(e=>!inactive.has(e.type)&&e.type!=='queued').length} 个步骤</summary>
          {run.events.filter(e=>!inactive.has(e.type)&&e.type!=='queued').map((e,i)=><div key={i}>{statusLabels[e.type]||e.type}</div>)}</details>}
        {run.result.answer && !(run.question&&run.result.rows&&!run.result.review_required) && <p className="query-answer">{run.result.answer}</p>}
        {run.result.overview ? <p className="query-answer">{run.result.overview}</p> : run.result.review_required ?
          <>{!run.plan_decision&&<Alert showIcon type="info" message="待审批 · 确认口径后运行"/>}
            {run.result.panels ? run.result.panels.map((panel:Panel)=><details key={panel.id}>
              <summary>{panel.title} · {panel.kind}</summary><pre>{panel.sql}</pre><pre>{panel.planned_sql}</pre>
            </details>) : <details className="thread-steps"><summary>查看 SQL 与执行计划</summary><Results result={run.result}/></details>}
            {run.plan_decision ? <Tag>{({approved:'已批准',revise:'已要求调整',cancelled:'已取消'})[run.plan_decision]}</Tag> :
              <Space wrap>
                {run.result.panels ? <AppPlanReview panels={run.result.panels} filterable={run.result.filterable}
                  busy={Boolean(busy)} onApprove={selection=>approve(run,selection)}/> :
                  <Button type="primary" loading={busy === 'approve-'+run.id} disabled={Boolean(busy)}
                    onClick={() => approve(run)}>批准并运行</Button>}
                <Button disabled={Boolean(busy)} onClick={()=>revise(run)}>调整计划</Button>
                <Button disabled={Boolean(busy)} onClick={()=>decide(run,'cancelled')}>取消计划</Button>
              </Space>}
          </> : run.result.panels ? <Button onClick={()=>setInspected(run.id)}>打开 GenBI 应用</Button> : <>
            {run.question&&run.result.rows&&<>
              <ThreadAnswer data={run.result} question={run.question}/>
              {run.skill&&<small className="muted">本次技能 · {run.skill}</small>}
              {run.evidence?.some(item=>item.source_ref.startsWith('knowledge/'))&&
                <details className="query-details">
                  <summary>本次检索的知识文件</summary>
                  <p>下列文件已提供给模型，具体采用的规则请对照回答与 SQL。</p>
                  {run.evidence.filter(item=>item.source_ref.startsWith('knowledge/')).map(item=>
                    <Button type="link" size="small" key={item.source_ref} onClick={()=>showDefinition(item,run)}>{item.source_ref}</Button>)}
                </details>}
            </>}
            <Button size="small" type="link" onClick={() => setInspected(run.id)}>查看数据、SQL 和图表</Button>
            {!run.question&&<>
            <Results result={run.result} onChart={chart => setCharts(old => ({...old,[run.id]:chart}))} onUseSql={useSql}/></>}
          </>}
        {Boolean(run.result.followups?.length) && <div className="home-start"><h3>建议的后续问题</h3><Space wrap>
          {[...new Set<string>(run.result.followups)].map(text => <Button key={text} disabled={Boolean(busy) || !modelAvailable} onClick={() => {
            setManualMode('ask'); if(!attachments.length&&!skill)submit('ask',text);else setQuestion(text);
            document.querySelector('[aria-label="查询输入"]')?.scrollIntoView({block:'start'});
          }}>{text}</Button>)}
        </Space></div>}
        {admin && run.result.suggested_instruction && !dismissedRules.includes(run.id) &&
          <Alert type="info" message="建议的业务口径" description={<>
            <p>{run.result.suggested_instruction}</p><Space>
              <Button onClick={() => saveInstruction(run)}>编辑并保存至知识草稿</Button>
              <Button onClick={() => setDismissedRules(old => [...old,run.id])}>忽略</Button>
            </Space>
          </>}/>}

        {run.status==='completed' && !run.result.review_required && <Space wrap className="thread-rating"><QuestionCircleOutlined/>
          <span>这个结果有帮助吗？</span>
          {[true,false].map(value=><Button key={String(value)} disabled={Boolean(busy)}
            type={ratings[run.id]===value?'primary':'default'} onClick={()=>perform('rate-'+run.id,async()=>{
              await api('/runs/'+run.id+'/rating','POST',{helpful:value});setRatings(old=>({...old,[run.id]:value}));
            })} icon={value?<LikeOutlined/>:<DislikeOutlined/>}>{value?'是':'否'}</Button>)}
        </Space>}
        {run.result.columns && <details className="thread-actions"><summary aria-label="更多操作"><time>{new Date((run.updated_at||run.created_at)*1000).toLocaleString('sv-SE')}</time> <EllipsisOutlined/></summary><Space wrap>
          <Button href={'/api/runs/'+run.id+'/export'}>导出 CSV</Button>
          <Button href={'/api/runs/'+run.id+'/report'}>下载报告</Button>
          <Button loading={busy === 'pin-'+run.id} disabled={Boolean(busy)} onClick={() => pin(run)}>加入看板</Button>
          <Button onClick={() => {
            let expected = '';
            Modal.confirm({title:'记录答案问题与预期口径',content:<Input.TextArea onChange={event => {expected = event.target.value;}}/>,
              onOk:async () => { await api('/runs/'+run.id+'/feedback','POST',{expected}); message.success('已保存反馈'); }});
          }}>反馈答案问题</Button>
          {admin && <Button onClick={() => saveView(run)}>保存为视图</Button>}
          {admin && <Button onClick={() => Modal.confirm({
            title:'确认业务口径并保存为 SQL 知识？',content:'保存到草稿，发布后供后续查询使用。',
            onOk:async () => { await api('/runs/'+run.id+'/confirm','POST',{confirmed:true,base_revision:project.draft_revision});
              await reload(); message.success('已加入知识草稿'); },
          })}>确认并保存示例</Button>}
        </Space></details>}
      </> : !run.continuation_id && <PendingResults text={
        run.status === 'clarifying' ? '继续查询并执行成功后，这里会显示表格、SQL 和适用的图表。'
        : inactive.has(run.status) ? '本次没有可查看的查询结果。' : '查询正在进行，执行成功后显示结果。'
      }/>}
      {Boolean(run.evidence?.length || run.events?.length) && <details className="query-details">
        <summary>上下文与执行详情</summary>
        <p className="status">任务 {run.id} · 版本 {run.release_id} · {Math.max(0,(run.updated_at || run.created_at)-run.created_at).toFixed(1)} 秒</p>
        {Boolean(run.events?.length) && <details><summary>阶段耗时</summary><ul>{run.events.slice(0,-1).map((event,index) =>
          <li key={index}>{statusLabels[event.type] || event.type} {Math.max(0,run.events[index+1].timestamp-event.timestamp).toFixed(2)} 秒</li>)}</ul></details>}
        {Boolean(run.evidence?.length) && <details><summary>上下文来源（{run.evidence.length}）</summary>
          {run.evidence.map(evidence => <div key={evidence.source_ref}>
            <Button type="link" onClick={() => showDefinition(evidence,run)}>{evidence.source_ref}</Button>
            <div>已检索到 · 已用于生成输入 · {evidence.verification === 'sql_reference' ? 'SQL 已确认模型引用' : '规则遵循情况未验证'}</div>
            <pre>{evidence.excerpt}</pre>
          </div>)}</details>}
      </details>}
    </section>)}
    </>}
    <ArtifactLibrary items={artifacts||[]} artifactId={artifactTarget||undefined} open={artifactTarget!==undefined}
      onClose={()=>setArtifactTarget(undefined)} reload={reloadArtifacts}
      onConversation={changeConversation} onRun={run=>{
        setRuns([run]);setCid(run.conversation_id);remember(key,run.conversation_id);setInspected(run.id);
      }}/>
    <Drawer title={detailRun?.result?.app_title || detailRun?.question?.split('\n')[0] || '查询详情'} width="min(760px, 100vw)"
      visible={Boolean(detailRun)} onClose={() => setInspected(undefined)} destroyOnClose>
      {detailRun?.result?.panels
        ? <AnalysisApp key={detailRun.id} data={detailRun.result} id={detailRun.id} busy={Boolean(busy)}
            onFilter={values=>filterApp(detailRun,values)} onSave={presentation=>saveArtifact(detailRun,presentation)}/>
        : detailRun?.result ? <Results key={detailRun.id} result={detailRun.result} savedChart={charts[detailRun.id]}
            onChart={chart => setCharts(old => ({...old,[detailRun.id]:chart}))} onUseSql={useSql}/>
          : detailRun && <Alert type={detailRun.error?'error':'info'} message={detailRun.error?.message || statusLabels[detailRun.status]}/>}
    </Drawer>
    </div>
  </div>;
}
