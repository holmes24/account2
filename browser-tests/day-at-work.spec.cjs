const {test,expect}=require('./fixture.cjs');

test.beforeEach(async({page})=>{
 const {setup}=await (await page.request.get('/api/session')).json();
 const data={name:'Test accounts',login:'browser-qa',password:'local-browser-fixture'};
 expect((await page.request.post(setup?'/api/setup':'/api/login',{data})).ok()).toBeTruthy();
});

async function post(page,url,data){
 const r=await page.request.post(url,{data});
 expect(r.ok(),await r.text()).toBeTruthy();
 return r.json();
}
async function fits(page){
 expect(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth)).toBeLessThanOrEqual(1);
}

test('management compares two periods, downloads and navigates on a phone',async({page})=>{
 const pcs=await post(page,'/api/records/people',{name:'River coordinator',role:'PCS',ulb:'River Town'});
 const {id}=await post(page,'/api/records/people',{name:'Comparison worker',role:'FS',pcs:pcs.id,ulb:'River Town'});
 for(const [date,amount] of [['2025-03-01','10.25'],['2025-03-08','12.50']]){
  await post(page,'/api/records/payments',{type:'Company QR',person:id,date,amount,ref:'COMPARE-'+date,purpose:'Test supplies'});
 }
 await page.goto('/');
 await page.getByRole('button',{name:'Management',exact:true}).click();
 await expect(page.getByRole('heading',{name:'Payment comparison'})).toBeVisible();
 await page.locator('.management select').selectOption('7');
 await page.locator('.management input[type=date]').fill('2025-03-08');
 await page.getByPlaceholder('All locations').fill('River Town');
 await page.getByRole('button',{name:'Apply ULB'}).click();
 await expect(page.locator('.compareStats')).toContainText('10.25');
 await expect(page.locator('.compareStats')).toContainText('2.25');
 await expect(page.locator('.compareGroups')).toContainText('River Town');
 await fits(page);
 const downloading=page.waitForEvent('download');
 await page.getByRole('link',{name:'ULB comparison'}).click();
 expect(await (await downloading).failure()).toBeNull();
 await page.setViewportSize({width:360,height:800});
 await fits(page);
 await page.getByRole('navigation',{name:'Frequent pages'}).getByText('Reports').click();
 await expect(page.getByRole('button',{name:'Advance reconciliation',exact:true})).toBeVisible();
});

test('private phone link sends expenses and wages, then shows both in history',async({page})=>{
 await page.setViewportSize({width:390,height:844});
 const {id}=await post(page,'/api/supervisor-expenses/supervisors',{name:'Phone QA',pc_name:'Demo PC',ulb:'Example ULB'});
 const {path}=await post(page,'/api/supervisor-links/'+id,{action:'create'});
 await page.context().clearCookies();
 await page.goto(path);
 const button=name=>page.getByRole('button',{name,exact:typeof name==='string'});
 const send=async()=>{
  await button('Send to Accounts').click();
  await expect(page.getByRole('heading',{name:'Sent to Accounts'})).toBeVisible();
  await button('Go to first screen').click();
 };
 await button('English').click();
 await button(/Type on the phone/).click();
 await expect(button(/Add today/)).toBeVisible();
 await fits(page);
 await button(/Add today/).click();
 await button('Xerox').click();
 await page.getByPlaceholder('0',{exact:true}).first().fill('42.25');
 await button('Save').click();
 await button('Check and send').click();
 await expect(page.locator('.payerBreakdown')).toContainText('₹42.25');
 await send();
 await button(/Wage sheet/).click();
 await button('Start').click();
 await button('Add team').click();
 await page.getByPlaceholder('Worker name').first().fill('Sample Worker');
 await page.locator('.grid input:not(:disabled)').first().fill('48');
 await fits(page);
 await button('Check and send').click();
 await send();
 await button('History').click();
 await expect(page.locator('.list')).toContainText('₹42.25');
 await expect(page.locator('.list')).toContainText('48 plates');
 await button('Expense sheet').click();
 await expect(page.locator('.list')).not.toContainText('48 plates');
 await fits(page);
});
