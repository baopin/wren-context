const {chromium}=require('../web/node_modules/playwright');
const fs=require('fs');
(async()=>{
 const browser=await chromium.launch({executablePath:'/usr/bin/chromium',headless:true,args:['--no-sandbox']});
 try {
 const page=await browser.newPage();
 await page.goto('http://127.0.0.1:3018');
 const auth=JSON.parse(fs.readFileSync('data/bootstrap-admin.json'));
 await page.getByLabel('用户名',{exact:true}).fill(auth.username);
 await page.getByLabel('密码',{exact:true}).fill(auth.password);
 await page.getByRole('button',{name:'登录',exact:true}).click();
 await page.getByRole('menuitem',{name:'语义建模'}).click();
 await page.locator('.ant-select[aria-label="选择模型进入提问"] .ant-select-selector').click();
 const option=page.locator('.ant-select-dropdown:visible .ant-select-item-option-content').first();
 const model=await option.textContent();await option.click();
 const question=page.getByPlaceholder('输入业务问题，例如：各地区扣除退款后的有效销售额是多少？');
 if(!(await question.inputValue()).includes(model))throw Error('Model scope missing');
 await page.getByRole('menuitem',{name:'项目与设置'}).click();
 await page.getByRole('tab',{name:'项目与备份'}).click();
 const [download]=await Promise.all([page.waitForEvent('download'),page.getByRole('link',{name:'下载对应版本源码'}).click()]);
 await download.saveAs('work/source-browser-download.zip');
 const result=await page.evaluate(async()=>{const r=await fetch('/api/legal');const v=await r.json();return r.ok&&v.license.includes('GNU AFFERO')&&v.sources.includes('0.29.1')});
 if(!result)throw Error('License entry');
 console.log('PASS model scope navigation, source download and license entry');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)});