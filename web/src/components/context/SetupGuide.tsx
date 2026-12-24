import {Button, Card, Space, Steps, Tag} from 'antd';

export default function SetupGuide({project, go, openImport, queryDone}) {
  const connected = project.health?.connection === 'available';
  const modeled = project.models?.length > 0;
  const published = Boolean(project.active_release_id);
  const current = !connected && !published ? 1 : !modeled ? 2 : !published ? 3 : queryDone ? 5 : 4;
  return <Card size="small" title="项目首次使用" style={{marginBottom:16}}>
    <Steps size="small" current={current} items={[
      {title:'创建或导入'}, {title:'绑定并测试连接'}, {title:'准备语义模型'},
      {title:'校验并发布'}, {title:'首次查询'}
    ]}/>
    <Space wrap style={{marginTop:12}}>
      <Tag>{connected?'连接测试通过':'连接尚未确认'}</Tag>
      <Tag>{published?'上下文已发布':'上下文未发布'}</Tag>
      {current===1&&<Button onClick={()=>go('connection')}>绑定数据源</Button>}
      {current===1&&<Button onClick={openImport}>导入原生项目</Button>}
      {current===2&&<Button onClick={()=>go('connection')}>发现并导入数据表</Button>}
      {current===3&&<Button onClick={()=>go('models')}>校验和发布模型</Button>}
      {current===4&&<Button onClick={()=>go('query')}>执行首次查询</Button>}
    </Space>
  </Card>;
}
