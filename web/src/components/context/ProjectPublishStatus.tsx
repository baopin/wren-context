import {CheckCircleOutlined} from '@ant-design/icons';

type PublishState={active_release_id?:string|null;changed?:boolean};

export default function ProjectPublishStatus({state}:{state:PublishState}){
  const published=Boolean(state.active_release_id&&!state.changed);

  return <div className="project-publish-status" role="status">
    {published&&<CheckCircleOutlined aria-hidden="true"/>}
    <span>{published?'已全部发布':state.active_release_id?'存在未发布更改':'尚未发布'}</span>
  </div>;
}
