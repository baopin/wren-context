import {useState} from 'react';
import {Button,Checkbox,Modal,Space} from 'antd';
import type {Panel} from './AnalysisApp';

export default function AppPlanReview({panels,filterable,busy,onApprove}:{panels:Panel[];filterable:boolean;busy:boolean;
  onApprove:(values:{panel_ids:string[];date_filter:boolean})=>void}) {
  const [open,setOpen]=useState(false);
  const [picked,setPicked]=useState(panels.map(panel=>panel.id));
  const [dates,setDates]=useState(filterable);
  return <>
    <Button type="primary" disabled={busy} onClick={()=>setOpen(true)}>确认应用设置</Button>
    <Modal title="确认查询组件和筛选" visible={open} onCancel={()=>setOpen(false)} okText="批准并运行" cancelText="返回计划"
      okButtonProps={{disabled:!picked.length || busy}} onOk={()=>{setOpen(false);onApprove({panel_ids:picked,date_filter:dates});}}>
      <Space direction="vertical">
        <Checkbox.Group value={picked} onChange={list=>setPicked(list.map(String))}>
          <Space direction="vertical">{panels.map(panel=><Checkbox key={panel.id} value={panel.id}>{panel.title}</Checkbox>)}</Space>
        </Checkbox.Group>
        {filterable && <Checkbox checked={dates} onChange={event=>setDates(event.target.checked)}>启用全局日期筛选</Checkbox>}
      </Space>
    </Modal>
  </>;
}
