// Engineering-only process fixture; no Python runtime, market feed or account.
const http=require('node:http'),crypto=require('node:crypto');
const args=process.argv.slice(2),get=k=>args[args.indexOf(k)+1];
const nonce=process.env.VT_DESKTOP_NONCE;
const server=http.createServer((req,res)=>{
  if(req.url==='/api/desktop/shutdown'&&req.method==='POST'&&req.headers['x-vt-desktop-nonce']===nonce){res.setHeader('Connection','close');res.end('{}');server.close(()=>process.exit(0));return;}
  if(req.url==='/fixture-path'){res.setHeader('Content-Type','application/json');res.end(JSON.stringify({dataDir:get('--data-dir')}));return;}
  res.setHeader('Content-Type','application/json');res.end(JSON.stringify({app:'VILLAINTRADE',instance_id:process.env.VT_TEST_BAD_ID?'wrong':crypto.createHash('sha256').update(nonce).digest('hex')}));
});
server.listen(Number(get('--port')),'127.0.0.1',()=>{
  if(process.env.VT_TEST_EXIT_AFTER_MS)setTimeout(()=>process.exit(9),Number(process.env.VT_TEST_EXIT_AFTER_MS));
});
