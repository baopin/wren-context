import { Form, Input, Switch } from 'antd';




interface Props {
  mode?: string;
  defaultPort?:number;
}

export default function PostgreSQLProperties(props: Props) {
  const { mode } = props;
  const isEditMode = false; // New engine connection fields remain editable.
  return (
    <>
      <Form.Item
        label="主机"
        name="host"
        required
        rules={[
          {
            required: true,

          },
        ]}
      >
        <Input placeholder="10.1.1.1" disabled={isEditMode} />
      </Form.Item>
      <Form.Item
        label="端口" initialValue={props.defaultPort||5432}
        name="port"
        required
        rules={[
          {
            required: true,
            message: '请填写此字段',
          },
        ]}
      >
        <Input placeholder="5432" disabled={isEditMode} />
      </Form.Item>
      <Form.Item
        label="用户名"
        name="user"
        rules={[
          {
            required: true,
            message: '请填写此字段',
          },
        ]}
      >
        <Input />
      </Form.Item>
      <Form.Item
        label="密码（留空保留）"
        name="password"
      >
        <Input.Password placeholder="input password" />
      </Form.Item>
      <Form.Item
        label="数据库"
        name="database"
        required
        rules={[
          {
            required: true,
            message: '请填写此字段',
          },
        ]}
      >
        <Input placeholder="PostgreSQL database name" disabled={isEditMode} />
      </Form.Item>
      <Form.Item label="使用 SSL" name="ssl" valuePropName="checked">
        <Switch />
      </Form.Item>
    </>
  );
}
