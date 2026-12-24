import {Button,Dropdown,Menu} from 'antd';
import {CheckOutlined,DownOutlined,FileTextOutlined,MenuFoldOutlined,PlusOutlined,RightOutlined,UserOutlined} from '@ant-design/icons';
import type {ArtifactItem} from './ArtifactLibrary';

type Folder={id:string;name:string};
type Discussion={id:string;title:string;created_at:number};
const weekStart=(now:Date)=>{
  const date=new Date(now);
  date.setHours(0,0,0,0);
  date.setDate(date.getDate()-(date.getDay()+6)%7);
  return date;
};

export default function HomeSidebar({
  folders,folderId,discussions,conversationId,artifacts,busy,onFolder,onNewFolder,onDiscussion,onArtifact,onCollapse,
}:{
  folders:Folder[];folderId?:string;discussions:Discussion[];conversationId?:string;artifacts?:ArtifactItem[];busy:boolean;
  onFolder:(id?:string)=>void;onNewFolder:()=>void;onDiscussion:(id:string)=>void;
  onArtifact:(id?:string)=>void;onCollapse:()=>void;
}){
  const now=new Date();
  const week=weekStart(now).getTime();
  const groups=[
    {name:'本周',items:discussions.filter(item=>item.created_at*1000>=week)},
    {name:'更早',items:discussions.filter(item=>item.created_at*1000<week)},
  ];
  const artifactCount=artifacts?.length;
  return <div className="home-sidebar-content">
    <div className="home-folder-bar">
      <Dropdown trigger={['click']} overlayClassName="home-folder-menu" overlay={<Menu selectedKeys={[folderId||'personal']} onClick={({key})=>{
        if(key==='create')onNewFolder();
        else onFolder(key==='personal'?undefined:key);
      }} items={[
        {key:'personal',label:<span className="home-folder-choice">个人文件夹{!folderId&&<CheckOutlined aria-hidden="true"/>}</span>,icon:<UserOutlined/>},
        ...folders.map(folder=>({key:folder.id,label:<span className="home-folder-choice">{folder.name}{folder.id===folderId&&<CheckOutlined aria-hidden="true"/>}</span>})),
        {type:'divider' as const},
        {key:'create',label:'新建文件夹',icon:<PlusOutlined/>},
      ]}/>}>
        <Button type="text" className="home-folder-trigger" aria-label="个人文件夹">
          <span>{folders.find(folder=>folder.id===folderId)?.name||'个人文件夹'}</span><DownOutlined aria-hidden="true"/>
        </Button>
      </Dropdown>
      <Button type="text" title="收起侧栏" aria-label="收起侧栏" icon={<MenuFoldOutlined/>} onClick={onCollapse}/>
    </div>
    <Button block className="home-new-thread" icon={<PlusOutlined/>} disabled={busy} onClick={()=>onDiscussion(undefined)}>新建讨论串</Button>
    <section className="home-sidebar-section home-sidebar-artifacts" aria-label="人工制品">
      <details open>
        <summary>人工制品{artifactCount!==undefined&&<span> ({artifactCount})</span>}</summary>
        {artifacts&&artifacts.length===0&&<p>暂无人工制品</p>}
        {artifacts&&artifacts.length>0&&<ul>{artifacts.map(item=><li key={item.id}>
          <button type="button" className="home-sidebar-row" title={item.title} disabled={busy}
            onClick={()=>onArtifact(item.id)}><FileTextOutlined aria-hidden="true"/><span>{item.title}</span></button>
        </li>)}</ul>}
      </details>
      <Button type="text" size="small" className="home-artifacts-open" title="打开产物库" aria-label="打开产物库"
        icon={<RightOutlined/>} onClick={()=>onArtifact()}/>
    </section>
    <section className="home-sidebar-section" aria-label="讨论记录">
      {!discussions.length&&<><p>讨论串 (0)</p><p>暂无讨论串</p></>}
      {groups.filter(group=>group.items.length>0).map(group=><details open key={group.name}>
        <summary>{group.name} ({group.items.length})</summary>
        <ul>{group.items.map(item=>{
          const date=new Date(item.created_at*1000);
          const sameDay=date.toDateString()===now.toDateString();
          const format: Intl.DateTimeFormatOptions=sameDay?{hour:'2-digit',minute:'2-digit'}:
            group.name==='本周'?{weekday:'short'}:{month:'short',day:'numeric'};
          return <li key={item.id}><button type="button" className="home-sidebar-row" disabled={busy}
            aria-current={item.id===conversationId?'true':undefined} onClick={()=>onDiscussion(item.id)} title={item.title}>
            <span className="home-thread-dot" aria-hidden="true"/><span>{item.title}</span>
            <time dateTime={date.toISOString()} aria-hidden="true">{new Intl.DateTimeFormat('zh-CN',format).format(date)}</time>
          </button></li>;
        })}</ul>
      </details>)}
    </section>
  </div>;
}
