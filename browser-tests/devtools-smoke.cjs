// Run the project's installed MCP server with a fresh Chrome profile.
const { spawn } = require('node:child_process');
const path = require('node:path');
const { createInterface } = require('node:readline');
const manifest = require('../node_modules/chrome-devtools-mcp/package.json');
const entry = path.resolve('node_modules/chrome-devtools-mcp', manifest.bin['chrome-devtools-mcp']);
const server = spawn(process.execPath, [entry, '--headless', '--isolated', '--no-usage-statistics'], {
  stdio: ['pipe','pipe','inherit'], windowsHide: true
});
const responses = createInterface({input:server.stdout})[Symbol.asyncIterator]();
const timeout = setTimeout(() => server.kill(), 60000);
let sequence = 0;
function send(message) {
  server.stdin.write(JSON.stringify({jsonrpc:'2.0', ...message}) + '\n');
}
async function rpc(method, params) {
  const id = ++sequence;
  send({id, method, params});
  for (;;) {
    const line = await responses.next();
    if (line.done) throw Error('DevTools closed before responding.');
    const message = JSON.parse(line.value);
    if (message.id !== id) continue;
    if (message.error) throw Error(message.error.message);
    return message.result;
  }
}
async function call(name, args) {
  const value = await rpc('tools/call', {name, arguments:args});
  const text = value.content.map(item=>item.text||'').join('\n');
  if (value.isError) throw Error(text);
  return text;
}
async function inspect() {
  await rpc('initialize', {protocolVersion:'2025-03-26',capabilities:{},clientInfo:{name:'FieldLedger QA',version:'1'}});
  send({method:'notifications/initialized'});
  const pages = await call('new_page', {url:'http://127.0.0.1:8784/'});
  const selected = pages.match(/^(\d+):[^\n]*127\.0\.0\.1:8784/m);
  if (!selected) throw Error('FieldLedger page did not open.');
  const snapshot = await call('take_snapshot', {pageId:Number(selected[1])});
  if (!snapshot.includes('FieldLedger')) throw Error('Workspace missing from browser snapshot.');
  console.log('Chrome DevTools MCP opened the local FieldLedger workspace.');
}
inspect().catch(error=>{console.error(error.message);process.exitCode=1}).finally(()=>{
  clearTimeout(timeout);
  server.stdin.end();
});
