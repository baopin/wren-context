const {chromium}=require('../web/node_modules/playwright');
const assert=require('node:assert/strict');
const fs=require('node:fs');

async function main(){
 const browser=await chromium.launch({executablePath:process.env.WREN_TEST_BROWSER || '/usr/bin/chromium',args:['--no-sandbox','--disable-dev-shm-usage']});
 try{
  const page=await browser.newPage({baseURL:'http://127.0.0.1:'+process.env.WREN_WEB_PORT,viewport:{width:1400,height:900}});
  page.setDefaultTimeout(12000);
  page.on('pageerror',e=>console.log('PAGE_ERROR',e.message));
  page.on('response',res=>{if(res.status()>=400&&res.url().includes('/setup/')){
    res.text().then(body=>console.log('SETUP_HTTP',res.status(),body.slice(0,400))).catch(()=>{});
  }});
  const secret=JSON.parse(fs.readFileSync(process.env.WREN_UI_DATA+'/bootstrap-admin.json','utf8'));
  const login=await page.request.post('/api/auth/login',{data:{name:secret.username,password:secret.password}});
  assert.equal(login.status(),200);
  const headers={'X-CSRF-Token':(await login.json()).csrf};
  const api=async (method,path,data)=>{
    const response=await page.request.fetch('/api'+path,{method,headers,data});
    assert.equal(response.status(),200,path+' '+(response.status()===200?'':await response.text()));
    return response.json();
  };
  const button=(name)=>page.getByRole('button',{name,exact:true});
  const base='/projects/';
  const ready=()=>button('继续设置').waitFor();
  const publicIds=new Map();
  async function expectHome(id){
    const home=base+publicIds.get(id)+'/home';
    await page.waitForURL('**'+home,{timeout:55000});
    await page.locator('.home-compose-footer').waitFor();
    await page.reload();
    await page.locator('.home-compose-footer').waitFor();
    assert.equal(new URL(page.url()).pathname,home);
  }
  async function create(name){
    const project=await api('POST','/projects',{name,data_source:'postgres'});
    publicIds.set(project.id,project.public_id);
    return project.id;
  }
  async function setup(id,fromHome=false){
    const route=fromHome?'/home':'/settings/project/data-connection';
    assert.equal((await page.goto(base+id+route)).status(),200);
    await ready();
    await button('继续设置').click();
    await page.getByRole('heading',{name:'连接你的数据'}).waitFor();
    assert.ok(await button('继续').isDisabled());
  }
  async function query(id,sql,expected){
    const run=await api('POST','/runs',{project_id:id,mode:'query',sql});
    for(let i=0;i<38;i++){
      const current=await api('GET','/runs/'+run.id);
      if(current.status==='completed'){assert.deepEqual(current.result.rows,expected);return;}
      if(['failed','expired','cancelled'].includes(current.status))throw Error(JSON.stringify(current.error));
      await new Promise(resolve=>setTimeout(resolve,300));
    }
    throw Error('Query did not complete');
  }
  const csvId=await create('数据接入 浏览器 CSV');
  await page.goto(base+csvId+'/settings/project/danger-zone');
  await button('重置项目').click();
  const confirm=page.getByRole('dialog');
  await confirm.waitFor();
  assert.equal(await confirm.getByRole('textbox').count(),0);
  await confirm.locator('.ant-modal-close').click();
  await confirm.waitFor({state:'hidden'});
  assert.ok(!(await api('GET',base+csvId)).last_reset_id);
  await button('重置项目').first().click();
  await confirm.getByRole('button',{name:'重置项目',exact:true}).click();
  await ready();
  assert.equal(new URL(page.url()).pathname,base+publicIds.get(csvId)+'/home');
  await page.getByRole('complementary',{name:'首页侧栏'}).waitFor();
  await button('继续设置').click();
  await page.getByRole('button',{name:/上传 CSV 一个或多个文件/}).click();
  await button('继续').click();
  await page.getByRole('heading',{name:'上传 CSV 文件'}).waitFor();
  const csvNames=['customers','orders','reviews'];
  await page.locator('input[type=file]').setInputFiles(csvNames.map(name=>process.env.WREN_TEST_CSV_DIR+'/'+name+'.csv'));
  await page.getByText('已上传',{exact:true}).last().waitFor();
  await button('导入 3 个文件').waitFor();
  await page.locator('input[type=file]').setInputFiles({name:'bad.csv',mimeType:'text/csv',buffer:Buffer.from('x,x\n1,2\n')});
  await page.getByText('上传失败',{exact:true}).waitFor();
  assert.ok(await button('导入文件').isDisabled());
  await button('移除 bad.csv').click();
  await button('导入 3 个文件').click();
  await expectHome(csvId);
  const counts=JSON.parse(fs.readFileSync(process.env.WREN_TEST_CSV_DIR+'/counts.json','utf8'));
  for(const name of csvNames)await query(csvId,'SELECT count(*) FROM '+name,[[counts[name]]]);
  console.log('PASS reset returns to Home and CSV validates, removes, publishes, queries');

  async function remote(name,host,port,database,user,tables){
    const id=await create('数据接入 浏览器 '+name);
    await setup(id);
    await page.getByRole('button',{name:/连接数据库 BigQuery/}).click();
    await page.getByRole('textbox',{name:'搜索数据源'}).fill(name);
    await page.locator('.source-setup-grid--databases').getByRole('button',{name:new RegExp(name)}).click();
    await button('继续').click();
    await page.getByLabel('显示名称',{exact:true}).fill('连接 '+name);
    await page.getByLabel('主机',{exact:true}).fill(host);
    await page.getByLabel('端口',{exact:true}).fill(port);
    await page.getByLabel('用户名',{exact:true}).fill(user);
    if(name==='PostgreSQL'&&process.env.WREN_TEST_PGPASSWORD)await page.getByLabel('密码',{exact:true}).fill(process.env.WREN_TEST_PGPASSWORD);
    await page.getByLabel('数据库名称',{exact:true}).fill(database);
    await button('测试并连接').click();
    await page.getByRole('heading',{name:'选择数据表',exact:true}).waitFor();
    for(const table of tables)await page.getByRole('row').filter({hasText:table}).getByRole('checkbox').check();
    await button('下一步').click();
    await page.getByRole('heading',{name:'定义关系',exact:true}).waitFor();
    if(tables.length===2){
      await page.getByRole('button',{name:/添加关系.*ui_orders/}).click();
      const dialog=page.getByRole('dialog');
      for(const [label,option] of [['来源字段','customer_id'],['目标模型','ui_customers'],['目标字段','customer_id'],['关系类型','多对一']]){
        await page.locator('.ant-select:visible').filter({has:page.getByRole('combobox',{name:label})}).locator('.ant-select-selector').click();
        await page.locator('.ant-select-dropdown:visible .ant-select-item-option-content').filter({hasText:new RegExp('^'+option+'$')}).click();
      }
      await dialog.getByRole('button',{name:'添加',exact:true}).click();
    }
    await button(tables.length===2?'完成':'跳过此步骤').click();
    await expectHome(id);
    assert.equal((await api('GET',base+id)).models.length,tables.length);
    await query(id,'SELECT id FROM ui_orders',[[1]]);
    if(tables.length===2)assert.equal((await api('GET',base+id)).relationships.length,1);
    console.log('PASS '+name+' connection, table selection, '+(tables.length===2?'relationship, ':'')+'publish and query');
  }
  await remote('PostgreSQL',process.env.WREN_TEST_PGHOST,process.env.WREN_TEST_PGPORT,'postgres','wren_ui',['ui_customers','ui_orders']);
  if(process.env.WREN_TEST_MYSQLPORT)await remote('MySQL','127.0.0.1',process.env.WREN_TEST_MYSQLPORT,'wren_ui','wren_read',['ui_orders']);

  const sampleId=await create('数据接入 浏览器 示例');
  await setup(sampleId,true);
  await page.getByRole('button',{name:/试用 sample data 在连接/}).click();
  await page.getByText('电子商务',{exact:true}).click();
  await button('使用 sample 开始').click();
  await expectHome(sampleId);
  // A fresh deployment without a model opens the SQL editor instead of prompts.
  if(await page.locator('#query-editor').isVisible())await button('运行').waitFor();
  else await page.getByRole('heading',{name:/试着问问.*电子商务/}).waitFor();
  await page.goto(base+publicIds.get(sampleId)+'/settings/project/data-connection');
  await page.locator('.settings-sample-caption').getByText('进一步了解此数据集。',{exact:true}).waitFor();
  assert.match(await page.locator('.settings-sample-caption').innerText(),/你正在使用\s*电子商务\s*示例数据集/);
  const sample=await api('GET',base+sampleId);
  assert.equal(sample.sample_dataset,'ecommerce');
  assert.equal(sample.models.length,9);
  assert.equal(sample.relationships.length,9);
  await query(sampleId,'SELECT count(*) FROM orders',[[99441]]);
  console.log('PASS real Olist sample, settings card, 9 models, 9 relationships and query');
 }finally{await browser.close();}
}
main().catch(e=>{console.error(e);process.exitCode=1;});
