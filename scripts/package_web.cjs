// Collect Next's production traces plus startup modules for our custom server.
// Run from the repository root after next build, in the Debian build stage.
const fs = require('node:fs');
const path = require('node:path');
const {createRequire} = require('node:module');

const root = path.resolve('web');
const output = path.resolve(process.argv[2] || '/runtime/web');
const files = new Set(['package.json', 'server.cjs', 'next.config.js']);
process.chdir(root);
process.env.NODE_ENV = 'production';
process.env.NEXT_TELEMETRY_DISABLED = '1';

function add(file) {
  const rel = path.relative(root, file);
  if (!rel || rel.startsWith('../') || path.isAbsolute(rel)) throw new Error('Outside web: ' + file);
  files.add(rel);
}

async function collect() {
  const built = fs.readdirSync('.next', {recursive:true});
  if (!built.includes('next-server.js.nft.json')) throw new Error('Missing Next server trace');
  for (const name of built) {
    if (/^(cache|diagnostics|trace|types)(\/|$)/.test(name)) continue;
    const file = path.join('.next', name);
    add(file);
    if (name.endsWith('.nft.json')) {
      const trace = JSON.parse(fs.readFileSync(file, 'utf8'));
      for (const dep of trace.files) add(path.resolve(path.dirname(file), dep));
    }
  }
  // The Pages Router traces omit modules required by next({dev:false}).prepare().
  const webRequire = createRequire(path.join(root, 'server.cjs'));
  const app = webRequire('next')({dev:false, dir:root});
  await app.prepare();
  for (const file of Object.keys(require.cache)) {
    if (file.startsWith(root + '/node_modules/')) add(file);
  }
  await app.close();
  // Next resolves these aliases lazily during production configuration.
  add('node_modules/next/dist/compiled/@babel/runtime/package.json');
  for (const dir of ['public', 'node_modules/next/dist/compiled/webpack']) {
    for (const name of fs.readdirSync(dir, {recursive:true})) add(path.join(dir, name));
  }
  const visited = new Set();
  for (const file of files) {
    if (!file.startsWith('node_modules/')) continue;
    for (let dir = path.dirname(file); dir !== '.' && !visited.has(dir); dir = path.dirname(dir)) {
      visited.add(dir);
      for (const name of fs.readdirSync(dir)) {
        if (/^(package\.json|licen[cs]e(\..+)?|notice(\..+)?)$/i.test(name)) add(path.join(dir, name));
      }
    }
  }
  let bytes = 0;
  for (const file of files) {
    // Debian uses glibc. Never copy Alpine-only binary variants.
    if (file.includes('linuxmusl-') || file.startsWith('node_modules/typescript/')) continue;
    const stat = fs.statSync(file);
    if (!stat.isFile()) continue;
    const dest = path.join(output, file);
    fs.mkdirSync(path.dirname(dest), {recursive:true});
    fs.copyFileSync(file, dest);
    bytes += stat.size;
  }
  console.log('Web runtime bytes:', bytes);
}

collect().catch(error => { console.error(error); process.exitCode = 1; });
