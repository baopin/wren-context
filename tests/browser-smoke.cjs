const {chromium}=require('../web/node_modules/playwright');
const fs=require('fs');
(async()=>{const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH || '/usr/bin/chromium',headless:true,args:['--no-sandbox','--disable-dev-shm-usage']});const page=await browser.newPage({viewport:{width:1440,height:1000}});const errors=[];page.on('pageerror',e=>errors.push(e.message));page.on('response',r=>{if(r.status()>=400&&!(r.status()===401&&r.url().endsWith('/api/auth/me'))&&!([404,410].includes(r.status())&&/\/api\/runs\/[a-f0-9]+\/result$/.test(r.url())))errors.push(r.status()+' '+r.url())});
 await page.goto(process.env.BASE_URL || 'http://127.0.0.1:3018',{timeout:180000,waitUntil:'domcontentloaded'});
 await page.getByLabel('用户名',{exact:true}).waitFor({timeout:90000});await page.screenshot({path:'work/login.png',fullPage:true});
 const cred=JSON.parse(fs.readFileSync(process.env.AUTH_FILE || 'data/bootstrap-admin.json'));
 await page.getByLabel('用户名',{exact:true}).fill(cred.username);await page.getByLabel('密码',{exact:true}).fill(cred.password);await page.getByRole('button',{name:'登录',exact:true}).click();
 await page.locator('.ant-select[aria-label="当前项目"]').waitFor({timeout:60000});await page.locator('.ant-select[aria-label="当前项目"] .ant-select-selector').click();await page.locator('.ant-select[aria-label="当前项目"] input').fill('销售演示');await page.locator('.ant-select-item-option-content').filter({hasText:'销售演示（合成数据）'}).click();await page.locator('.ant-select[aria-label="查询模式"] .ant-select-selector').click();await page.locator('.ant-select-dropdown:visible .ant-select-item-option-content').getByText('SQL 查询',{exact:true}).click();await page.getByRole('button',{name:'运行',exact:true}).waitFor();
 await page.getByRole('button',{name:'运行',exact:true}).click();await page.getByText('已完成',{exact:true}).first().waitFor({timeout:60000});
 if(!await page.getByText('华东',{exact:true}).count())throw new Error('Query result missing');
 await page.screenshot({path:'work/query.png',fullPage:true});
 await page.getByRole('tab',{name:'图表',exact:true}).click();await page.locator('.adm-chart svg').first().waitFor({timeout:60000});await page.screenshot({path:'work/chart.png',fullPage:true});
 const marks=[['柱状图','rect'],['折线图','line'],['散点图','symbol'],['环形图','arc']];
 for(const [label,mark] of marks){
   if(label!=='柱状图'){
     await page.locator('.ant-select[aria-label="图表类型"] .ant-select-selector').click();
     await page.locator('.ant-select-dropdown:visible .ant-select-item-option-content').filter({hasText:label}).click();
   }
   await page.locator('.adm-chart svg .mark-'+mark+'.role-mark path').first().waitFor({timeout:10000});
 }

 await page.getByRole('button',{name:'加入看板',exact:true}).click();await page.getByText('已加入 我的分析看板').waitFor({timeout:30000});
 await page.getByRole('menuitem',{name:'分析看板'}).click();await page.getByRole('button',{name:'刷新结果',exact:true}).first().click();await page.getByText('华东',{exact:true}).first().waitFor({timeout:60000});await page.screenshot({path:'work/dashboard.png',fullPage:true});
 await page.getByRole('menuitem',{name:'语义建模'}).click();await page.locator('.react-flow__node').first().waitFor({timeout:60000});
 await page.screenshot({path:'work/modeling.png',fullPage:true});
 await page.getByRole('tab',{name:'模型与字段',exact:true}).click();await page.getByRole('button',{name:'编辑',exact:true}).first().click();await page.getByRole('dialog').waitFor();await page.getByRole('button',{name:'Close'}).click();
 await page.getByRole('menuitem',{name:'业务知识'}).click();await page.getByText('业务规则、术语、指标、注意事项和已确认 SQL 示例随上下文版本发布。').waitFor();
 await page.getByRole('menuitem',{name:'数据接入'}).click();await page.getByRole('button',{name:'测试连接',exact:true}).click();await page.getByText('连接成功',{exact:true}).waitFor();
 await page.getByRole('button',{name:'读取表结构',exact:true}).click();await page.getByText('raw_orders',{exact:true}).waitFor();
 fs.writeFileSync('work/browser-result.json',JSON.stringify({status:errors.length?'review_errors':'passed',checks:['login','native SQL query','Classic results table','Classic bar, line, scatter, donut marks','dashboard refresh','Classic relationship graph','model editor','knowledge','connection test','schema discovery'],errors},null,2));await browser.close();console.log(JSON.stringify({errors}));if(errors.length)process.exitCode=1;})().catch(e=>{console.error(e);process.exit(1)});
