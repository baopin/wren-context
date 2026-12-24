const assert = require('node:assert/strict');
const fs = require('node:fs');
const {chromium} = require('../web/node_modules/playwright');

const dir = process.argv[2];
if (!dir) throw new Error('Usage: node tests/browser-usable.cjs EVIDENCE_DIR');
const url = process.env.BASE_URL || 'http://127.0.0.1:3518';
const credentials = JSON.parse(fs.readFileSync(process.env.AUTH_FILE || dir+'/data/bootstrap-admin.json'));
const demo = '销售演示（合成数据）';
async function main() {
 const browser = await chromium.launch({executablePath:'/usr/bin/chromium',headless:true,
   args:['--no-sandbox','--disable-dev-shm-usage']});
 const page = await browser.newPage({viewport:{width:1440,height:1000},acceptDownloads:true});
 const errors = [];
 page.on('pageerror',error => errors.push(error.message));
 page.setDefaultTimeout(15000);
 const history = () => page.getByRole('region',{name:'查询任务'});
 const input = page.getByRole('textbox',{name:'业务问题',exact:true});
 const send = async question => {
   await input.fill(question);
   const index = await history().count();
   await page.getByRole('button',{name:'运行',exact:true}).click();
   return history().nth(index);
 };
 const rows = async run => {
   const table = run.getByRole('tab',{name:'结果表格',exact:true});
   await run.getByText('已完成',{exact:true}).waitFor({timeout:85000});
   await table.click();
   return await run.getByRole('table').locator('tbody tr').allTextContents();
 };
 const verifySales = async run => {
   const result = await rows(run);
   assert.ok(result.some(row => /华东.*90/.test(row)),result.join('|'));
   assert.ok(result.some(row => /华南.*200/.test(row)),result.join('|'));
   const sqlTab = run.getByRole('tab',{name:'SQL 与执行计划',exact:true});
   await sqlTab.click();
   const pane = run.getByRole('tabpanel',{name:'SQL 与执行计划'});
   assert.match(await pane.locator('pre').first().textContent(),/SELECT/i);
   await pane.getByRole('button',{name:'在编辑器中打开',exact:true}).waitFor();
   await run.getByRole('tab',{name:'建议图表',exact:true}).click();
   const svg = run.getByRole('tabpanel',{name:'建议图表'}).locator('svg.marks');
   await svg.waitFor();
   assert.match(await svg.textContent(),/华东.*华南/);
 };
 try {
   await page.goto(url,{waitUntil:'domcontentloaded'});
   await page.getByLabel('用户名',{exact:true}).fill(credentials.username);
   await page.getByLabel('密码',{exact:true}).fill(credentials.password);
   await page.getByRole('button',{name:'登录',exact:true}).click();
   await page.locator('.topbar strong').getByText(demo,{exact:true}).waitFor();
   await input.waitFor();
   await page.getByRole('button',{name:/试问/}).waitFor();
   assert.equal(await page.getByRole('tab',{name:'SQL 与执行计划',exact:true}).getAttribute('aria-disabled'),'true');
   let run = await send('各地区的有效销售额是多少？');
   await verifySales(run);
   await run.screenshot({path:dir+'/results.png'});
   console.log('PASS first-login project and original Chinese question → 90/200, SQL, rendered chart');

   run = await send('只看华东地区，按同一口径的有效销售额是多少？');
   assert.ok((await rows(run)).join(' ').includes('90'));
   run = await send('沿用相同口径，去掉地区筛选，合计是多少？');
   assert.ok((await rows(run)).join(' ').includes('290'));
   console.log('PASS follow-up filters one region, then explicitly removes filter: 90 and 290');

   await page.reload({waitUntil:'domcontentloaded'});
   await history().last().getByText('已完成',{exact:true}).waitFor();
   assert.equal(await history().count(),3);
   const downloadWait = page.waitForEvent('download');
   await history().last().getByRole('link',{name:'导出 CSV'}).click();
   const download = await downloadWait;
   assert.match(fs.readFileSync(await download.path(),'utf8'),/290/);
   await history().last().getByRole('button',{name:'加入看板',exact:true}).click();
   await page.getByText(/已加入 /).waitFor();
   await page.getByRole('menuitem',{name:'分析看板'}).click();
   await page.getByText('沿用相同口径，去掉地区筛选，合计是多少？',{exact:true}).waitFor();
   console.log('PASS refresh restores same conversation, CSV matches, saved dashboard card reopens');

   await page.getByRole('menuitem',{name:'提问与 SQL'}).click();
   await page.getByRole('button',{name:'新会话',exact:true}).click();
   run = await send('算一下占比，我还没有决定分子和分母。');
   await run.getByText('等待澄清',{exact:true}).waitFor({timeout:85000});
   assert.equal(await run.getByRole('tab',{name:'SQL 与执行计划',exact:true}).getAttribute('aria-disabled'),'true');
   assert.equal(await run.getByRole('table').count(),0);
   await run.screenshot({path:dir+'/clarification.png'});
   await run.getByRole('textbox',{name:'补充业务口径'}).fill(
     '改为查询各地区的有效销售额，不计算占比。仅统计已支付订单，汇总订单原始金额减去退款金额。');
   await run.getByRole('button',{name:'继续查询',exact:true}).click();
   await verifySales(history().nth(1));
   await run.getByText('澄清已提交',{exact:true}).waitFor();
   assert.deepEqual(errors,[]);
   console.log('PASS no execution before clarification, then table and SQL and chart after continuing');
 } catch(error) {
   await page.screenshot({path:dir+'/failure.png',fullPage:true}).catch(()=>{});
   throw error;
 } finally {
   await browser.close();
 }
}
main().catch(error => {console.error(error.message);process.exit(1);});
