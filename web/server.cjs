const http = require('http');
const path = require('path');
const next = require('next');
const port = Number(process.env.WREN_WEB_PORT || 3018);
const apiPort = Number(process.env.WREN_API_PORT || 8018);
const {isIPv4, BlockList} = require('node:net');
const lanHost = process.env.WREN_LAN_HOST;
const lanPort = Number(process.env.WREN_LAN_PORT || 13018);
const clients = new BlockList();
if (lanHost) {
  const privateV4 = /^(10\.|192\.168\.|172\.(1[6-9]|2[0-9]|3[01])\.)/;
  if (!isIPv4(lanHost) || !privateV4.test(lanHost) ||
      !Number.isInteger(lanPort) || lanPort < 1024 || lanPort > 65535) {
    throw new Error('Invalid private LAN address or port');
  }
  // Restrict the optional listener to the local /24, or to one test client.
  const network = lanHost.slice(0,lanHost.lastIndexOf('.')+1);
  const client = process.env.WREN_LAN_CLIENT;
  if (client) {
    if (!isIPv4(client) || !client.startsWith(network)) throw new Error('Invalid LAN client');
    clients.addAddress(client);
  } else {
    clients.addSubnet(network+'0', 24);
  }
}
const app = next({dev:false, dir:__dirname});
app.prepare().then(() => {
  const handle = app.getRequestHandler();
  function serve(req, res) {
    const requestPath = req.url.split('?')[0];
    const oauthMetadata = ['/.well-known/oauth-protected-resource', '/.well-known/oauth-protected-resource/api/mcp',
      '/.well-known/oauth-authorization-server'];
    if (!requestPath.startsWith('/api/') && !oauthMetadata.includes(requestPath)) return handle(req, res);
    const upstream = http.request({
      hostname:'127.0.0.1', port:apiPort, path:req.url,
      method:req.method, headers:req.headers
    }, incoming => {
      res.writeHead(incoming.statusCode, incoming.headers);
      incoming.pipe(res);
    });
    upstream.on('error', () => {
      if (!res.headersSent) res.writeHead(502, {'Content-Type':'application/json'});
      res.end(JSON.stringify({error:{message:'API 服务暂不可用'}}));
    });
    req.on('aborted', () => upstream.destroy());
    res.on('close', () => upstream.destroy());
    req.pipe(upstream);
  }
  http.createServer(serve).listen(port, '127.0.0.1');
  if (lanHost) {
    const authority = lanHost + ':' + lanPort;
    http.createServer((req,res) => {
      if (!clients.check(req.socket.remoteAddress) || req.headers.host !== authority ||
          !req.url.startsWith('/') || req.url.startsWith('//') ||
          (req.headers.origin && req.headers.origin !== 'http://' + authority)) {
        res.writeHead(403);
        return res.end();
      }
      for (const name of Object.keys(req.headers)) {
        if (name === 'forwarded' || name.startsWith('x-forwarded-') || name === 'x-real-ip') {
          delete req.headers[name];
        }
      }
      req.headers['x-forwarded-for'] = req.socket.remoteAddress;
      req.headers['x-forwarded-proto'] = 'http';
      serve(req,res);
    }).listen(lanPort,lanHost);
  }
}).catch(error => { console.error(error); process.exit(1); });
