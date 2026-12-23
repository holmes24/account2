const {test,expect}=require('./fixture.cjs');

test('private phone link opens drafts and sends complete sheets to Accounts',async({page,request})=>{
 const post=async(url,data)=>{
  const r=await request.post(url,{data});
  expect(r.ok(),await r.text()).toBeTruthy();
  return r.json();
 };
 const session=await (await request.get('/api/session')).json();
 await post(session.setup?'/api/setup':'/api/login',{login:'browser-qa',password:'local-browser-fixture',name:'Test accounts'});
 const sup=await post('/api/supervisor-expenses/supervisors',{name:'Field Portal QA',pc_name:'Demo PC',ulb:'North'});
 const {path}=await post('/api/supervisor-links/'+sup.id,{action:'create'});
 const forms=path+'/api/forms';
 const read=async id=>(await request.get(forms+'/'+id)).json();
 async function draft(kind,data){
  const {id}=await post(forms,{kind,ulb:'North',period_start:'2026-03-01',period_end:kind==='expense'?'2026-03-10':'2026-03-07'});
  await post(forms+'/'+id,{version:(await read(id)).version,data});
  return id;
 }
 const expense=await draft('expense',{entries:[1,2].map(n=>({id:'e'+n,date:'2026-03-0'+n,category:'Xerox',amount:'30',description:'',km:'',paid:'me',bill:'none',photos:[]}))});
 const wage=await draft('wage',{split:false,teams:['First','Second'].map(name=>({id:name,names:[name],days:{'2026-03-02':{t:'20'}}}))});
 await page.setViewportSize({width:375,height:812});
 await page.goto(path);
 await page.getByRole('button',{name:'English'}).click();
 await page.getByRole('button',{name:/Type on the phone/}).click();
 await expect(page.locator('.hero h1')).toHaveText('Field Portal QA');
 for(const name of ['Send bills','Payment QR','Paper sheet'])await expect(page.getByRole('button',{name:new RegExp(name)})).toBeVisible();
 const send=async()=>{
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
  await page.getByRole('button',{name:'Check and send'}).click();
  await page.getByRole('button',{name:'Send to Accounts'}).click();
  await expect(page.getByRole('heading',{name:'Sent to Accounts'})).toBeVisible();
 };
 const file={name:'practice.png',mimeType:'image/png',buffer:await page.locator('.hero').screenshot()};
 const bill=await request.post(path+'/api/bills',{multipart:{file}});
 expect(bill.ok()).toBeTruthy();
 const qr=await request.post(path+'/api/qr',{multipart:{file,date:'2026-03-02',key:'browser-practice-12345'}});
 expect(qr.ok()).toBeTruthy();
 await page.reload();
 await expect(page.locator('.history-tabs')).toBeVisible();
 await page.locator('.history-tabs').getByText('QR 1').click();
 await expect(page.locator('.upload-list')).toContainText('Pending');
 await page.locator('.history-tabs').getByText('Unclear 1').click();
 await expect(page.locator('.upload-list')).toContainText('practice');
 await page.goto(path+'#/form/'+expense);
 const cell=page.getByLabel('Xerox 2026-03-02');
 await page.locator('.missing-count').click();
 await expect(page.getByRole('dialog').locator('.item')).toHaveCount(2);
 await page.getByRole('dialog').locator('.btn.line').click();
 await cell.fill('35');
 await expect(page.locator('.ledger tfoot td').last()).toHaveText('₹65');
 await page.locator('.cell-actions button').click();
 await expect(page.locator('.quick-expense')).toBeVisible();
 await page.locator('.expense-picks button').first().click();
 await page.locator('.hits button').first().click();
 await page.locator('.date-pick').click();
 await page.locator('.days button').nth(1).click();
 await page.locator('.past-bills summary').click();
 await page.locator('.past-bills button').first().click();
 await expect(page.locator('.thumbs img')).toBeVisible();
 await page.locator('.rupee input').fill('30');
 await page.locator('.foot .main').click();
 await send();
 expect((await read(expense)).total).toBe('60');
 await page.goto(path+'#/form/'+wage);
 await page.getByLabel('Go to a team').selectOption({index:2});
 await expect(page.locator('#team-1')).toBeFocused();
 await page.locator('#team-1 .grid input').nth(1).fill('25');
 await send();
 expect((await read(wage)).total).toBe('45');
});



test('Accounts can import an offline WhatsApp QR and receive it as pending',async({page})=>{
 const req=page.request;
 const post=async(path,data)=>{
  const res=await req.post(path,{data});
  expect(res.ok(),await res.text()).toBeTruthy();
  return res.json();
 };
 const session=await (await req.get('/api/session')).json();
 await post(session.setup?'/api/setup':'/api/login',{login:'browser-qa',password:'local-browser-fixture',name:'Test accounts'});
 const sup=await post('/api/supervisor-expenses/supervisors',{name:'Interakt Browser',pc_name:'PC QA',ulb:'North'});
 const {path}=await post('/api/supervisor-links/'+sup.id,{action:'create'});
 await page.goto('/#Expenses');
 await page.getByRole('button',{name:'Supervisor links',exact:true}).click();
 await page.locator('summary').filter({hasText:'WhatsApp · Interakt'}).click();
 await page.getByLabel('Interakt webhook secret').fill('browser-test-secret');
 await page.getByRole('button',{name:'Save webhook secret'}).click();
 await expect(page.getByText('Webhook secret saved locally.',{exact:false})).toBeVisible();
 await page.getByRole('row').filter({hasText:'Interakt Browser'}).getByRole('button',{name:'WhatsApp setup'}).click();
 const box=page.locator('#wa-setup');
 await box.getByLabel('Verified WhatsApp number').fill('919999999994');
 page.once('dialog',dialog=>dialog.accept());
 await box.getByRole('button',{name:'Link number'}).click();
 await expect(box).toContainText('WhatsApp number linked');
 const png=Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=','base64');
 await box.locator('input[type=file]').setInputFiles({name:'test.png',mimeType:'image/png',buffer:png});
 await box.getByLabel('Caption').fill('QR');
 await box.getByRole('button',{name:'Import attachment'}).click();
 await expect(box).toContainText('pending payment confirmation');
 const home=await(await req.get(path+'/api/home')).json();
 expect(home.qrs[0].status).toBe('pending');
});
