// Run against a separately seeded instance. The test only logs in and reads projects.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {chromium} = require('../web/node_modules/playwright');

const {WREN_WEB_PORT, WREN_UI_DATA, WREN_EVIDENCE, WREN_FIXTURES} = process.env;
const fixtures = JSON.parse(fs.readFileSync(WREN_FIXTURES, 'utf8'));
const suites = process.env.WREN_DB_FLOW_FIXTURE ? ['database'] : ['ecommerce', 'credit-card', 'hotel-reviews', 'human-resources', 'supply-chain', 'csv', 'database'];
const output = name => path.join(WREN_EVIDENCE, name);
const report = {viewport: {width: 1280, height: 630}, deviceScaleFactor: 2, projects: {}, errors: []};
const active = '[data-flow-from][data-flow-to]';
const sortEdges = (a, b) => a.name.localeCompare(b.name);

const dbEdges = [
  ['parcels','clients','buyer_id'],['parcels','clients','recipient_id'],
  ['profile','clients','id'],['offices','agent','agent_id'],['events_log','parcels','parcel_id']
];

function expectedEdges(source, project, id) {
  return project.relationships.filter(r => r.models.includes(id)).map(r => {
    let [from, to] = r.models;
    if (project.setup_source === 'database' && r.join_type === 'ONE_TO_MANY') [from, to] = [to, from];
    if (source === 'ecommerce' && from === 'sellers' && to === 'geolocation' &&
        r.join_type === 'MANY_TO_MANY' && r.condition.includes('geolocation_zip_code_prefix')) {
      [from, to] = [to, from];
    }
    return {name: r.name, from, to};
  }).sort(sortEdges);
}

// Wait for React Flow to measure its nodes and finish viewport transitions.
async function settle(page, models, links, detail, expectedZoom) {
  await page.waitForFunction(({models, links, detail, expectedZoom, active}) => {
    const graph = document.querySelector('.modeling-canvas .react-flow');
    if (!graph) return false;
    const zoom = parseInt(graph.querySelector('[aria-label="缩放比例"]')?.textContent, 10);
    const nodes = [...graph.querySelectorAll('.react-flow__node[data-id]')];
    const edges = graph.querySelectorAll('.react-flow__edge');
    const box = graph.getBoundingClientRect();
    if (nodes.length !== models || edges.length !== links ||
        !(expectedZoom ? zoom === expectedZoom : zoom > 0 && zoom <= 70)) return false;
    if (!detail && graph.querySelector(active)) return false;
    if (detail && graph.querySelectorAll(active).length !== detail.count) return false;
    return nodes.every(node => {
      const rect = node.getBoundingClientRect();
      const compact = !!node.querySelector('.modeling-node--compact');
      if (!rect.width || !rect.height || compact === !!detail) return false;
      if (detail) return node.dataset.id !== detail.id ||
        Math.abs(rect.x + rect.width / 2 - box.x - box.width / 2) < 3;
      return rect.x >= box.x - 1 && rect.right <= box.right + 1 &&
        rect.y >= box.y - 1 && rect.bottom <= box.bottom + 1;
    });
  }, {models, links, detail, expectedZoom, active}, {timeout: 5500});
  await page.evaluate(async () => {
    await document.fonts.ready;
    const viewport = document.querySelector('.modeling-canvas .react-flow__viewport');
    let frames = 0, last;
    for (let i = 0; i < 60 && frames < 4; i++) {
      await new Promise(requestAnimationFrame);
      const transform = getComputedStyle(viewport).transform;
      frames = transform === last ? frames + 1 : 0;
      last = transform;
    }
  });
}

async function positions(page) {
  return page.locator('.react-flow__node[data-id]').evaluateAll(nodes => Object.fromEntries(nodes.map(n => {
    const {x, y, width, height} = n.getBoundingClientRect();
    return [n.dataset.id, {x, y, width, height}];
  })));
}

async function motion(page) {
  return page.locator(active).evaluateAll(async items => {
    if (!items.length) return [];
    const paths = items.map(item => item.querySelector('.react-flow__edge-path'));
    const offset = p => getComputedStyle(p).strokeDashoffset;
    const before = paths.map(offset);
    await new Promise(resolve => setTimeout(resolve, 105));
    return paths.map((p, i) => {
      const {relation, flowFrom, flowTo} = items[i].dataset;
      const {animationDirection, strokeDasharray} = getComputedStyle(p);
      const length = p.getTotalLength();
      const ends = [0, length].map(distance => p.getPointAtLength(distance).matrixTransform(p.getScreenCTM()));
      if (animationDirection === 'reverse') ends.reverse();
      const gap = Math.max(...[flowFrom, flowTo].map((key, j) => {
        const node = document.querySelector('.react-flow__node[data-id="' + CSS.escape(key) + '"]');
        const rect = node.getBoundingClientRect(), {x, y} = ends[j];
        return Math.max(Math.min(Math.abs(x - rect.left), Math.abs(x - rect.right)), rect.top - y, y - rect.bottom);
      }));
      const otherCards = [...document.querySelectorAll('.react-flow__node[data-id]')]
        .filter(node => ![flowFrom, flowTo].includes(node.dataset.id))
        .map(node => [node.dataset.id, node.getBoundingClientRect()]);
      const crossed = new Set();
      const matrix = p.getScreenCTM();
      for (let pos = 0; pos < length; pos += 5) {
        const {x, y} = p.getPointAtLength(pos).matrixTransform(matrix);
        for (const [id, rect] of otherCards) {
          if (x > rect.left && x < rect.right && y > rect.top && y < rect.bottom) crossed.add(id);
        }
      }
      return {name: relation, from: flowFrom, to: flowTo, dash: strokeDasharray, length, crossed: [...crossed],
        gap, animationDirection, label: items[i].querySelector('foreignObject')?.textContent,
        before: before[i], after: offset(p)};
    });
  });
}

async function verify(page, source) {
  const id = fixtures[source];
  assert.ok(id, 'Missing fixture for ' + source);
  const base = '/projects/' + encodeURIComponent(id);
  const response = await page.request.get('/api' + base);
  assert.equal(response.status(), 200);
  const project = await response.json();
  const ids = project.models.map(m => m.definition.name).sort();
  const models = ids.length, links = project.relationships.length;
  assert.ok(models > 0, source);
  if (source === 'csv' || source === 'database') assert.equal(project.setup_source, source);
  else assert.equal(project.sample_dataset, source);
  const entry = report.projects[source] = {models, links, checks: {}};
  assert.equal((await page.goto(base + '/modeling', {waitUntil: 'domcontentloaded'})).status(), 200);
  await page.locator('.modeling-canvas .react-flow').waitFor();
  await page.locator('.react-flow__node[data-id]').first().waitFor();
  await page.waitForTimeout(200); // initial delayed fit consumes the first node measurements
  await settle(page, models, links, null, source === 'ecommerce' ? 70 : null);
  const zoom = page.locator('[aria-label="缩放比例"]');
  entry.zoom = parseInt(await zoom.textContent(), 10);
  entry.overview = await positions(page);
  assert.deepEqual(Object.keys(entry.overview).sort(), ids);
  const fit = page.locator('[title="适应屏幕"]');
  await fit.waitFor();
  if (source === 'ecommerce') {
    assert.equal(models, 9);
    assert.equal(links, 9);
    await page.screenshot({path: output('overview.png')});
  }
  for (const name of ids) {
    const expected = expectedEdges(source, project, name);
    const check = entry.checks[name] = {expected};
    console.log('CHECK', source, name, expected.length);
    const node = page.locator('.react-flow__node[data-id=' + JSON.stringify(name) + ']');
    await node.locator('.modeling-node-name').click();
    await page.mouse.move(2, 2);
    await settle(page, models, links, {id: name, count: expected.length}, 120);
    check.zoom = await zoom.textContent();
    check.active = (await motion(page)).sort(sortEdges);
    assert.deepEqual(check.active.map(({name, from, to}) => ({name, from, to})), expected);
    if (source === 'database' && process.env.WREN_DB_FLOW_FIXTURE) {
      const wanted = dbEdges.filter(([from,to]) => from === name || to === name);
      assert.deepEqual(check.active.map(e => [e.from,e.to,e.label]).sort(), wanted.sort());
      for (const edge of check.active) assert.deepEqual(edge.crossed, [], 'Obscured path ' + edge.name);
      if (['clients','parcels','unrelated'].includes(name)) await page.screenshot({path: output(name + '.png')});
    }
    for (const edge of check.active) {
      assert.ok(edge.length > 0 && edge.dash !== 'none', 'Missing dashed line ' + edge.name);
      assert.notEqual(edge.before, edge.after, 'Stationary line ' + edge.name);
      assert.ok(edge.gap < 9, 'Wrong physical direction or disconnected line ' + edge.name + ', gap ' + edge.gap);
    }
    if (source === 'ecommerce' && ['order_items', 'sellers'].includes(name)) {
      assert.deepEqual(check.active.map(e => e.from + '→' + e.to).sort(), name === 'order_items'
        ? ['order_items→orders', 'order_items→products', 'order_items→sellers']
        : ['geolocation→sellers', 'order_items→sellers']);
      await page.screenshot({path: output(name + '.png')});
    }
    await fit.click();
    await page.mouse.move(2, 2);
    await settle(page, models, links, null, entry.zoom);
    const restored = await positions(page);
    check.restoredZoom = await zoom.textContent();
    check.maxDrift = Math.max(...ids.flatMap(key => ['x', 'y', 'width', 'height'].map(
      field => Math.abs(restored[key][field] - entry.overview[key][field]))));
    assert.ok(check.maxDrift < 2, source + ' ' + name + ' fit drift ' + check.maxDrift);
  }
  console.log('PASS', source, models, 'models', links, 'links', entry.zoom + '%');
}

async function main() {
  fs.mkdirSync(WREN_EVIDENCE, {recursive: true});
  const browser = await chromium.launch({executablePath: '/usr/bin/chromium',
    headless: true, args: ['--no-sandbox', '--disable-dev-shm-usage']});
  const page = await browser.newPage({baseURL: 'http://127.0.0.1:' + WREN_WEB_PORT,
    viewport: report.viewport, deviceScaleFactor: report.deviceScaleFactor, reducedMotion: 'no-preference'});
  page.setDefaultTimeout(12000);
  page.on('pageerror', error => report.errors.push(error.message));
  try {
    const {username, password} = JSON.parse(fs.readFileSync(path.join(WREN_UI_DATA, 'bootstrap-admin.json'), 'utf8'));
    const session = await page.request.post('/api/auth/login', {data: {name: username, password}});
    assert.equal(session.status(), 200);
    for (const source of suites) await verify(page, source);
    assert.deepEqual(report.errors, []);
    report.passed = true;
  } catch (error) {
    report.failure = error.message;
    await page.screenshot({path: output('failure.png')}).catch(() => {});
    throw error;
  } finally {
    fs.writeFileSync(output('modeling-flow.json'), JSON.stringify(report, null, 2));
    await browser.close();
  }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
