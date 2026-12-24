import {useState} from 'react';
import {Empty,Form,Input,Modal,Select,Table,message} from 'antd';

export type Group={id:string;name:string;members:string[]};
type Member={id:string;name:string;email:string};
type GroupForm={name:string;members?:string[]};

export default function OrganizationGroups({groups,members,open,onClose,onCreate}:{
  groups?:Group[];members?:Member[];open:boolean;onClose:()=>void;onCreate:(values:GroupForm)=>Promise<void>;
}){
  const [saving,setSaving]=useState(false);
  const [memberPickerOpen,setMemberPickerOpen]=useState(false);
  const [form]=Form.useForm<GroupForm>();
  function close(){setMemberPickerOpen(false);form.resetFields();onClose();}
  return <>
    <h2>群组（{groups?.length??0}）</h2>
    <Table<Group> rowKey="id" size="small" loading={!groups} dataSource={groups}
      pagination={groups&&groups.length>20?{pageSize:20}:false}
      columns={[{title:'名称',dataIndex:'name'},{title:'成员',width:'18%',render:(_,row)=>row.members.length}]}
      locale={{emptyText:<Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={<>
        <div>尚未创建群组。</div><p>群组是一组成员，可一次性授予他们项目访问权限。</p>
      </>}/>}}/>
    <Modal centered title="新建群组" open={open} onCancel={close} okText="新建" cancelText="取消"
      closable={!saving} maskClosable={!saving} keyboard={!saving} cancelButtonProps={{disabled:saving}}
      confirmLoading={saving} onOk={()=>form.submit()}>
      <Form form={form} layout="vertical" onFinish={async values=>{
        if(saving)return;
        setSaving(true);
        try{await onCreate(values);close();}
        catch(error){message.error(error.message);}
        finally{setSaving(false);}
      }}>
        <Form.Item label="群组名称" name="name" rules={[{required:true,whitespace:true}]}><Input aria-label="群组名称" maxLength={80}/></Form.Item>
        <Form.Item label="成员" name="members">
          <Select mode="multiple" aria-label="群组成员" optionFilterProp="label" open={memberPickerOpen}
            onDropdownVisibleChange={setMemberPickerOpen} onSelect={()=>setMemberPickerOpen(false)} options={members?.map(member=>({
              value:member.id,label:member.email||member.name,
            }))}/>
        </Form.Item>
      </Form>
    </Modal>
  </>;
}
