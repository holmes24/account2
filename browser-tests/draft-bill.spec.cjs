const {test,expect}=require('./fixture.cjs');
test('upload bill directly on draft',async({page})=>{
 const session=await (await page.request.get('/api/session')).json();
 const login=await page.request.post(session.setup?'/api/setup':'/api/login',{data:{login:'browser-qa',password:'local-browser-fixture',name:'Test accounts'}});
 expect(login.ok()).toBe(true);
 const url='/api/supervisor-expenses';
 const {id}=await (await page.request.post(url,{data:{new_supervisor:{name:'Draft Bill QA',pc_name:'Finance PC',ulb:'North'},
 period_start:'2026-12-11',period_end:'2026-12-20',lines:[{date:'2026-12-15',amounts:{Xerox:'30'}}]}})).json();
 await page.goto('/#Expenses');
 await page.getByRole('button',{name:'All dates',exact:true}).click();
 await page.getByRole('button',{name:'Draft Bill QA',exact:true}).click();
 const chooser=page.waitForEvent('filechooser');
 await page.getByRole('dialog').getByRole('button',{name:'Upload bill',exact:true}).click();
 const response=page.waitForResponse(r=>r.url().endsWith(url+'/bills')&&r.request().method()==='POST');
 await expect(page.getByRole('dialog')).toHaveCount(1);
 await (await chooser).setFiles({name:'blank.png',mimeType:'image/png',buffer:Buffer.from(await page.evaluate(()=>document.createElement('canvas').toDataURL().split(',')[1]),'base64')});
 const r=await (await response).json();
 expect(r.id).toBeTruthy();
 if(!r.added){
  const card=page.locator('.billcard');
  await card.locator('input[type=date]').fill('2026-12-15');
  await card.locator('select').first().selectOption('Xerox');
  await card.getByPlaceholder('0',{exact:true}).fill('50');
  await card.getByRole('button',{name:'Add to sheet'}).click();
 }
 await expect.poll(async()=>Number((await (await page.request.get(url+'/'+id)).json()).total)).toBe(80);
});
