const fs = require('fs');
const assert = require('node:assert/strict');
const {chromium} = require('../web/node_modules/playwright');

(async()=>{
 const browser = await chromium.launch({executablePath:'/usr/bin/chromium',headless:true,args:['--no-sandbox','--disable-dev-shm-usage']});
 try {
  const page = await browser.newPage({viewport:{width:1400,height:900}});
  page.setDefaultTimeout(18000);
  const errors = [];
  page.on('pageerror',error=>errors.push(error.message));
  await page.goto('http://127.0.0.1:3018');
  const auth = JSON.parse(fs.readFileSync('data/bootstrap-admin.json'));
  await page.getByLabel('用户名',{exact:true}).fill(auth.username);
  await page.getByLabel('密码',{exact:true}).fill(auth.password);
  await page.getByRole('button',{name:'登录',exact:true}).click();
  await page.locator('.ant-select[aria-label="当前项目"] .ant-select-selector').click();await page.locator('.ant-select[aria-label="当前项目"] input').fill('销售演示');
  await page.locator('.ant-select-dropdown:visible .ant-select-item-option-content').filter({hasText:'销售演示（合成数据）'}).first().click();
  await page.getByRole('menuitem',{name:'语义建模'}).click();
  await page.getByRole('tab',{name:'模型与字段',exact:true}).click();
  const search=page.getByPlaceholder('搜索名称、说明或字段');
  await search.fill('Orders');
  await page.getByRole('row',{name:/Orders/}).getByRole('button',{name:'预览数据'}).click();
  const preview=page.getByRole('dialog',{name:/已发布数据预览/});
  await preview.getByRole('cell',{name:'paid',exact:true}).first().waitFor();
  await preview.getByRole('button',{name:'Close'}).click();
  await page.getByRole('button',{name:'发布回归',exact:true}).click();
  const regression=page.getByRole('dialog',{name:'发布回归',exact:true});
  assert.match(await regression.getByLabel('回归定义 YAML').inputValue(),/cases:/);
  await regression.getByRole('button',{name:'Close'}).click();
  await page.getByRole('menuitem',{name:'业务知识'}).click();
  await page.getByRole('button',{name:'检索设置',exact:true}).click();
  await page.getByRole('dialog',{name:'知识检索设置'}).getByRole('combobox',{name:'检索方式'}).waitFor();
  await page.getByRole('dialog',{name:'知识检索设置'}).getByRole('button',{name:'Close'}).click();
  await page.getByRole('menuitem',{name:'项目与设置'}).click();
  const timeout=page.getByLabel('单次模型请求超时（秒）');
  const timeoutId=await timeout.getAttribute('id');
  await page.waitForFunction(id=>Number(document.getElementById(id)?.value)>0,timeoutId);
  await page.getByRole('menuitem',{name:'提问与 SQL'}).click();
  await page.locator('.ace_content').click();
  await page.keyboard.press('Control+A');
  await page.keyboard.insertText('SELECT * FROM Ord');
  await page.keyboard.press('Control+Space');
  await page.locator('.ace_autocomplete').getByText('Orders',{exact:true}).first().waitFor();
  await page.keyboard.press('Escape');
  assert.deepEqual(errors,[]);
  console.log('PASS model search and sample rows, release regression editor, retrieval settings, provider timeout and published SQL completion');
 } finally { await browser.close(); }
})().catch(error=>{console.error(error);process.exit(1)});
