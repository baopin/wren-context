import {Button} from 'antd';
import {DatabaseOutlined} from '@ant-design/icons';

export default function ContinueDataSetup({onContinue}:{onContinue:()=>void}){
  return <section className="continue-data-setup" aria-label="继续设置">
    <div>
      <DatabaseOutlined aria-hidden="true"/>
      <h2>来完成设置吧！</h2>
      <p>完成数据连接后，就可以在项目中提问。</p>
      <Button type="primary" onClick={onContinue}>继续设置</Button>
    </div>
  </section>;
}
