import {Form,Input,Select,Switch} from 'antd';

export const databaseChoices=[
  ['bigquery','BigQuery','数据仓库'],['postgres','PostgreSQL','数据库'],['mysql','MySQL','数据库'],
  ['oracle','Oracle','数据库'],['mssql','SQL Server','数据库'],['clickhouse','ClickHouse','数据库'],
  ['trino','Trino','查询引擎'],['snowflake','Snowflake','数据仓库'],['athena','Athena (Trino)','查询引擎'],
  ['redshift','Redshift','数据仓库'],['databricks','Databricks','数据仓库'],
  ['emr-spark','EMR (Spark)','查询引擎'],['athena-spark','Athena (Spark)','查询引擎'],['spark','Spark','查询引擎'],
  ['doris','Doris','数据库'],['starrocks','StarRocks','数据库'],
];

type Field={name:string;label:string;kind:'text'|'password'|'multiline'|'switch';required:boolean;default?:string|number|boolean};
export type SourceForm={available:boolean;selector?:string;variants:{value:string;label:string;fields:Field[]}[]};

export default function DatabaseFields({definition,editing=false}:{definition?:SourceForm;editing?:boolean}){
  if(!definition)return null;
  const {selector,variants}=definition;
  return <>
    {selector&&<Form.Item name={selector} label={selector==='bigquery_type'?'连接范围':'认证方式'} initialValue={variants[0].value}>
      <Select options={variants.map(({value,label})=>({value,label}))}/>
    </Form.Item>}
    <Form.Item noStyle shouldUpdate>
      {({getFieldValue})=>{
        const variant=variants.find(v=>selector&&v.value===getFieldValue(selector))||variants[0];
        return <>{variant.fields.map(field=>{
          const secret=['password','multiline'].includes(field.kind);
          const placeholder=editing&&secret?'留空保留已保存的值':undefined;
          const required=field.required&&!(editing&&secret);
          return <Form.Item key={variant.value+field.name} name={field.name} label={field.label} preserve={false}
            valuePropName={field.kind==='switch'?'checked':'value'} initialValue={field.default??undefined}
            rules={required?[{required:true,message:'请输入'+field.label}]:[]}>
            {field.kind==='switch'?<Switch/>:field.kind==='multiline'?<Input.TextArea rows={5} placeholder={placeholder} autoComplete="off"/>:
              secret?<Input.Password autoComplete="new-password" placeholder={placeholder}/>:
              <Input autoComplete="off" inputMode={field.name==='port'?'numeric':undefined}/>}
          </Form.Item>;
        })}</>;
      }}
    </Form.Item>
  </>;
}
