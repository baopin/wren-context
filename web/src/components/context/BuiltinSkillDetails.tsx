import {writeClipboard} from './browserSupport';
import {isValidElement,type ReactNode} from 'react';
import {Button,Modal,message} from 'antd';
import {CopyOutlined,VerifiedOutlined} from '@ant-design/icons';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';

const codeLabels:Readonly<Record<string,string>>={'language-sh':'Shell','language-text':'TEXT','language-tsx':'TSX','language-css':'CSS'};

function DocumentCode({children}:{children?:ReactNode}){
  if(!isValidElement<{className?:string;children?:ReactNode}>(children))return <pre>{children}</pre>;
  const label=codeLabels[children.props.className??''];
  if(!label||typeof children.props.children!=='string')return <pre>{children}</pre>;
  const code=children.props.children.replace(/\n$/,'');
  async function copy(){
    try{
      await writeClipboard(code);
      message.success('已复制');
    }catch{
      message.error('无法访问剪贴板');
    }
  }
  return <div className="agent-skill-code">
    <header>{label} <Button type="text" size="small" title="复制" aria-label={'复制 '+label+' 示例'}
      icon={<CopyOutlined/>} onClick={copy}/></header>
    <pre tabIndex={0}><code>{code.split('\n').map((line,index)=>
      <span className="agent-skill-code-line" key={index} data-line={index+1}>{line}{'\n'}</span>)}</code></pre>
  </div>;
}

export default function BuiltinSkillDetails({skill,open,onClose}:{
  skill:{name:string;description:string;body:string};open:boolean;onClose:()=>void;
}){
  return <Modal title={skill.name} open={open} onCancel={onClose} centered destroyOnClose width={824}
    wrapClassName="agent-skill-detail-modal"
    footer={<span className="agent-skill-builtin"><VerifiedOutlined aria-hidden="true"/>内置</span>}>
    <div className="agent-skill-detail-description">
      <p tabIndex={0} aria-label="技能简介">{skill.description}</p>
    </div>
    <div className="agent-skill-document-scroll" role="region" aria-label="技能正文" tabIndex={0}>
      <article className="agent-skill-document">
        <ReactMarkdown remarkPlugins={[remarkGfm]} skipHtml disallowedElements={['img']}
          components={{
            pre:({children})=><DocumentCode>{children}</DocumentCode>,
            table:({children})=><div className="agent-skill-table-scroll" tabIndex={0}><table>{children}</table></div>,
          }}>
          {skill.body}
        </ReactMarkdown>
      </article>
    </div>
  </Modal>;
}
