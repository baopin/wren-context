import {useState} from 'react';
import {Alert,Button,Input,Radio,Space} from 'antd';

export type Choice={label:string;description:string};
export default function Clarification({prompt,options,busy,onSubmit,onCancel,onSkip}:{prompt:string;options:Choice[];busy:boolean;
  onSubmit:(answer:string)=>void;onCancel:()=>void;onSkip?:()=>void}) {
  const [choice,setChoice]=useState<number>();
  const [detail,setDetail]=useState('');
  const answer=[choice===undefined?undefined:options[choice]?.label,detail.trim()].filter(Boolean).join('；');
  return <section aria-label="澄清业务口径" className="home-clarification">
    <Alert showIcon type="warning" message={prompt} description="本次尚未运行查询。"/>
    {!!options.length && <Radio.Group value={choice} onChange={e=>setChoice(e.target.value)}>
      <Space direction="vertical">{options.map((option,i)=><Radio key={i} value={i}>
        <strong>{option.label}</strong>{option.description && <span className="muted"> · {option.description}</span>}
      </Radio>)}</Space>
    </Radio.Group>}
    <Input.TextArea aria-label="补充业务口径" placeholder="补充或输入其他业务口径" rows={2}
      maxLength={1500} value={detail} onChange={e=>setDetail(e.target.value)}/>
    <Space><Button type="primary" disabled={busy || !answer} onClick={()=>onSubmit(answer)}>继续查询</Button>
      {onSkip && <Button disabled={busy} onClick={onSkip}>跳过澄清</Button>}
      <Button disabled={busy} onClick={onCancel}>结束这次查询</Button></Space>
  </section>;
}
