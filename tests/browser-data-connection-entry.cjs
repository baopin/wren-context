const assert = require('node:assert/strict');
const fs = require('node:fs');
const {chromium} = require('../web/node_modules/playwright');

async function main(){
  const browser = await chromium.launch({executablePath:process.env.WREN_TEST_BROWSER || '/usr/bin/chromium',args:['--no-sandbox','--disable-dev-shm-usage']});
  try {
    const page = await browser.newPage({baseURL:'http://127.0.0.1:'+process.env.WREN_WEB_PORT,viewport:{width:1440,height:950}});
    page.setDefaultTimeout(10000);
    const {username,password} = JSON.parse(fs.readFileSync(process.env.WREN_UI_DATA+'/bootstrap-admin.json','utf8'));
    const login = await page.request.post('/api/auth/login',{data:{name:username,password}});
    assert.equal(login.status(),200);
    const headers = {'X-CSRF-Token':(await login.json()).csrf};
    async function request(method,path,data){
      const res = await page.request.fetch('/api'+path,{method,headers,data});
      assert.equal(res.status(),200,path+' '+await res.text());
      return res.json();
    }
    async function open(source){
      const project = await request('POST','/projects',{name:'数据连接界面验收 '+source,data_source:source});
      const url = '/projects/'+project.id+'/settings/project/data-connection';
      assert.equal((await page.goto(url)).status(),200);
      await page.getByRole('heading',{name:'数据连接',exact:true}).waitFor();
      return project.id;
    }
    function button(name){return page.getByRole('button',{name,exact:true});}
    async function discovery(id,table){
      await button('测试连接').click();
      await page.getByText('连接成功',{exact:true}).waitFor();
      await button('读取表结构').click();
      const row=page.getByRole('row').filter({hasText:table});
      await row.getByRole('checkbox').check();
      await button('将所选表导入为模型').click();
      await page.getByText('已导入模型草稿',{exact:true}).waitFor();
      const project=await request('GET','/projects/'+id);
      const imported=project.models.find(model=>model.key===table);
      assert.ok(imported);
      assert.equal(imported.definition.primary_key,'id');
      await request('POST','/projects/'+id+'/lifecycle/publish',{base_revision:project.draft_revision});
      const run=await request('POST','/runs',{project_id:id,mode:'query',sql:'SELECT id FROM '+table});
      for(let attempts=0;attempts<28;attempts++){
        const status=await request('GET','/runs/'+run.id);
        if(status.status==='completed'){assert.deepEqual(status.result.rows,[[1]]);return;}
        if(['failed','cancelled','expired'].includes(status.status))throw Error(JSON.stringify(status.error));
        await new Promise(resolve=>setTimeout(resolve,300));
      }
      throw Error('查询等待超时');
    }

    const duck = await open('duckdb');
    await button('上传 DuckDB 文件（最大 10 MiB）').waitFor();
    assert.equal(await button('保存配置').count(),0);
    assert.ok(await button('测试连接').isDisabled());
    await page.locator('input[type=file]').setInputFiles(process.env.WREN_TEST_DUCKDB);
    await page.getByText('数据文件已导入',{exact:true}).waitFor();
    await discovery(duck,'ui_duck_orders');
    await page.reload();
    await page.getByText('如要导入另一份 DuckDB 文件，请新建 DuckDB 项目。',{exact:true}).waitFor();
    await button('读取表结构').click();
    await page.getByRole('cell',{name:'ui_duck_orders',exact:true}).waitFor();
    console.log('PASS DuckDB: upload, connect, discover, import, publish, query, and revisit');

    const postgres = await open('postgres');
    await page.getByLabel('主机',{exact:true}).fill(process.env.WREN_TEST_PGHOST);
    await page.getByLabel('端口',{exact:true}).fill(process.env.WREN_TEST_PGPORT);
    await page.getByLabel('用户名',{exact:true}).fill('wren_ui');
    await page.getByLabel('数据库',{exact:true}).fill('postgres');
    await button('保存配置').click();
    await page.getByText('连接配置已保存',{exact:true}).waitFor();
    await discovery(postgres,'ui_pg_orders');
    await page.reload();
    await page.getByLabel('主机',{exact:true}).waitFor();
    await button('测试连接').click();
    await page.getByText('连接成功',{exact:true}).waitFor();
    console.log('PASS PostgreSQL: save, connect, discover, import, publish, query, and revisit');
  } finally {
    await browser.close();
  }
}
main().catch(error=>{console.error(error);process.exitCode=1;});
