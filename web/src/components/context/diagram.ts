import {NODE_TYPE} from '@/utils/enum';
export const displayName=(item:any)=>item?.properties?.display_name||item?.properties?.displayName||item?.name||'';
// Only presentation defaults for the bundled Olist sample. Never infer relationships by name.
const olistOrder = ['customers','order_items','orders','order_payments','products',
  'order_reviews','geolocation','sellers','product_category_name_translation'];
const aliases: Record<string,string> = {
  order_delivered_carrier_date:'Order Delivered to Carrier Date',
  order_delivered_customer_date:'Order Delivered to Customer Date',
  payment_sequential:'Payment Sequential Number',
  product_category_name_english:'Product Category Name (English)',
  geolocation_lat:'Geolocation Latitude', geolocation_lng:'Geolocation Longitude',
  geolocation_zip_code_prefix:'Geolocation ZIP Code Prefix',
  product_photos_qty:'Number of Product Photos', product_weight_g:'Product Weight (g)',
  product_length_cm:'Product Length (cm)', product_width_cm:'Product Width (cm)',
  product_height_cm:'Product Height (cm)', product_name_lenght:'Product Name Length',
  product_description_lenght:'Product Description Length'
};
function olistLabel(name:string) {
  return aliases[name] || name.split('_').map(word=>word==='id'?'ID':word.charAt(0).toUpperCase()+word.slice(1)).join(' ');
}
export function presentationProject(project:any){
  if(project.sample_dataset!=='ecommerce')return project;
  const index=(name:string)=>olistOrder.includes(name)?olistOrder.indexOf(name):olistOrder.length;
  const models=project.models.map(row=>{
    const m=row.definition;
    if(!olistOrder.includes(m.name))return row;
    const columns=(m.columns||[]).map(c=>c.properties?.display_name||c.properties?.displayName?c:
      {...c,properties:{...c.properties,display_name:m.name==='product_category_name_translation'&&c.name==='product_category_name'?'Product Category Name (Portuguese)':olistLabel(c.name)}});
    columns.sort((a,b)=>a.name.localeCompare(b.name));
    return {...row,definition:{...m,columns}};
  }).sort((a,b)=>index(a.definition.name)-index(b.definition.name));
  return {...project,models};
}

export function relationFields(relation:any) {
 const part = '(?:"((?:[^"]|"")+)"|([A-Za-z_][A-Za-z0-9_]*))';
 const equality = new RegExp('^\\s*'+part+'\\.'+part+'\\s*=\\s*'+part+'\\.'+part+'\\s*$');
 const match = typeof relation.condition==='string'&&relation.condition.match(equality);
 if(!match)return [];
 const [a,b,c,d]=[1,3,5,7].map(i=>(match[i]||match[i+1]).replace(/""/g,'"'));
 return relation.models?.[0]===a?[b,d]:[d,b];
}
export function diagramData(project:any):any{
 const models=(project.models||[]).map(({definition:m})=>({
   id:m.name,modelId:m.name,nodeType:NODE_TYPE.MODEL,displayName:displayName(m),referenceName:m.name,
   description:m.properties?.description||'',sourceTableName:m.table_reference?.table,
   fields:(m.columns||[]).filter(c=>!c.is_calculated&&!c.relationship).map(c=>field(m,c)),
   calculatedFields:(m.columns||[]).filter(c=>c.is_calculated).map(c=>field(m,c)),relationFields:[]
 }));
 const byName=new Map<string,any>(models.map(m=>[m.id,m]));
 for(const r of project.relationships||[]){
   const [from,to]=r.models||[];
   const a=byName.get(from),b=byName.get(to);
   if(!a||!b)continue;
   const [source,target]=relationFields(r);
   const fromLabel=a.fields.find(c=>c.name===source)?.displayName||source;
   const toLabel=b.fields.find(c=>c.name===target)?.displayName||target;
   // A relationship entered from the parent side still flows from the FK
   // column to its referenced key. Symmetric joins retain the declared order.
   const reverse=(project.setup_source==='database' && r.join_type==='ONE_TO_MANY') ||
     (project.sample_dataset==='ecommerce' && r.join_type==='MANY_TO_MANY' &&
     from==='sellers' && source==='seller_zip_code_prefix' && to==='geolocation' && target==='geolocation_zip_code_prefix');
   for(const model of new Set([a,b])){
     model.relationFields.push({
       id:model.id+'_'+r.name,relationId:r.name,nodeType:NODE_TYPE.RELATION,modelName:model.referenceName,
       name:r.name,displayName:model===a?b.displayName:a.displayName,referenceName:r.name,type:r.join_type,
       fromModelName:from,toModelName:to,fromColumnName:source,toColumnName:target,
       fromModelDisplayName:a.displayName,toModelDisplayName:b.displayName,
       fromColumnDisplayName:fromLabel,toColumnDisplayName:toLabel,description:r.description,
       flowFrom:reverse?to:from,flowLabel:(reverse?target:source)||r.name,
     });
   }
 }
 if(project.sample_dataset==='ecommerce'){
   for(const m of models)if(m.id==='products')m.relationFields.sort((a,b)=>Number(b.fromModelName===m.id)-Number(a.fromModelName===m.id));
 }
 const views=(project.views||[]).map(({definition:v})=>({id:v.name,viewId:v.name,nodeType:NODE_TYPE.VIEW,
   referenceName:v.name,displayName:displayName(v),statement:v.statement,fields:[]}));
 return {models,views,sampleDataset:project.sample_dataset};
}
function field(m,c){
 return {id:m.name+'_'+c.name,modelName:m.name,nodeType:c.is_calculated?NODE_TYPE.CALCULATED_FIELD:NODE_TYPE.FIELD,
   columnId:c.name,name:c.name,referenceName:c.name,displayName:displayName(c),type:c.type||'varchar',
   description:c.properties?.description||'',isPrimaryKey:Array.isArray(m.primary_key)?m.primary_key.includes(c.name):m.primary_key===c.name,nestedFields:[]};
}
