import {databaseChoices} from './DatabaseFields';
import {useState} from 'react';
import {Modal} from 'antd';
import {DollarOutlined,SettingOutlined,UserOutlined} from '@ant-design/icons';
import {samples,type SampleId} from './SampleDatasets';
import type {MetadataProject} from './SettingsMetadata';
import Connection from './Connection';
import ContinueDataSetup from './ContinueDataSetup';

type Props={project:MetadataProject;reload:()=>Promise<void>;canManage:boolean;onSetup:()=>void;onReset:()=>void};

// The read-only settings panel uses its own ordering and icons, independent of the setup wizard.
const sampleOrder:SampleId[]=['ecommerce','supply-chain','credit-card','human-resources','hotel-reviews'];
const settingsSamples=sampleOrder.map(id=>{
  const sample=samples.find(row=>row.id===id)!;
  return {...sample,label:id==='credit-card'?'信用卡交易':sample.label};
});

function SampleIcon({id}:{id:SampleId}){
  switch(id){
    case 'supply-chain':return <SettingOutlined/>;
    case 'credit-card':return <DollarOutlined/>;
    case 'human-resources':return <UserOutlined/>;
    case 'ecommerce':return <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.35" strokeLinejoin="round">
      <path d="M2 4.1 4.2 1.3h7.6L14 4.1v9a1.4 1.4 0 0 1-1.4 1.4H3.4A1.4 1.4 0 0 1 2 13.1ZM2 4.1h12"/>
      <path d="M5.5 6.6a2.5 2.5 0 0 0 5 0" strokeLinecap="round"/>
    </svg>;
    case 'hotel-reviews':return <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.25" strokeLinecap="round" strokeLinejoin="round">
      <path d="M2 14.5V2.8c0-.8.5-1.3 1.3-1.3h7.4c.8 0 1.3.5 1.3 1.3v11.7M2 6.5H1v8h14v-8h-3M5 14.5V10h4v4.5M5 4.5h1m2 0h1M5 7h1m2 0h1"/>
    </svg>;
  }
}

export default function ProjectDataConnection({project,reload,canManage,onSetup,onReset}:Props){
  const [showSample,setShowSample]=useState(false);
  if(!project.active_release_id&&!project.connection_configured&&canManage)
    return <ContinueDataSetup onContinue={onSetup}/>;
  const active=settingsSamples.find(row=>row.id===project.sample_dataset);
  const source=project.setup_source==='csv'?'上传 CSV':databaseChoices.find(row=>row[0]===project.data_source)?.[1]||'DuckDB';
  return <>
    {project.active_release_id&&canManage&&<p className="settings-connection-note">
      {active?'若要更改数据连接，请前往':'如要重新选择数据来源，请前往 '}<button type="button" className="settings-sample-link" onClick={onReset}>设置 &gt; 项目 &gt; 危险区域</button>{active?'重置当前连接并建立新的连接。':'。'}
    </p>}
    {active?<>
      <h2>示例数据集</h2>
      <ul className="settings-sample-datasets" aria-label="示例数据集">
        {settingsSamples.map(({id,label})=>{
          const current=id===project.sample_dataset;
          const icon=<span className="settings-sample-icon" aria-hidden="true"><SampleIcon id={id}/></span>;
          return <li key={id}>
            {current?<div className="settings-sample-card" aria-current="true">{icon}{label}</div>:
              <button type="button" className="settings-sample-card" disabled>{icon}{label}</button>}
          </li>;
        })}
      </ul>
      <p className="settings-sample-caption">
        你正在使用<span>{active.label}</span>示例数据集。
        <button type="button" className="settings-sample-link" onClick={()=>setShowSample(true)}>进一步了解此数据集。</button>
      </p>
      <Modal open={showSample} onCancel={()=>setShowSample(false)} title={active.label+'示例数据集'} footer={null}>
          <p>{active.detail}</p>
          <a href={active.url} target="_blank" rel="noopener noreferrer">查看原始数据集</a>
      </Modal>
    </>:<>
      <p>{project.connection_display_name?project.connection_display_name+' · ':''}{source}</p>
      <Connection key={project.id} project={project} reload={reload} admin={canManage}/>
    </>}
  </>;
}
