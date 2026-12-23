const {test,expect}=require('./fixture.cjs');

test('supervisor sheet by link and by handwritten photo is compared with recorded expenses',async({page})=>{
 const request=page.request;
 const post=async(url,data)=>{const r=await request.post(url,{data});expect(r.ok(),await r.text()).toBeTruthy();return r.json()};
 const session=await (await request.get('/api/session')).json();
 await post(session.setup?'/api/setup':'/api/login',{login:'browser-qa',password:'local-browser-fixture',name:'Test accounts'});
 const period={period_start:'2026-03-01',period_end:'2026-03-10'};
 const make=async name=>{
  const sup=await post('/api/supervisor-expenses/supervisors',{name,pc_name:'Demo PC',ulb:'North'});
  await post('/api/supervisor-expenses',{supervisor:sup.id,...period,bill:'Bills',overlap:'separate',lines:[
   {date:'2026-03-02',description:'Copies',amounts:{Xerox:'30'}},{date:'2026-03-02',description:'To site',amounts:{Auto:'60'}},{date:'2026-03-05',description:'Tea',amounts:{Other:'15'}}]});
  return {...sup,...await post('/api/supervisor-links/'+sup.id,{action:'create'})};
 };
 // The link opens the sheet with everything Accounts have.
 const one=await make('Link Cycle QA');
 await page.setViewportSize({width:375,height:812});
 await page.goto(one.path+'#/sheet/2026-03-01/2026-03-10');
 await expect(page.getByText('3 expenses are already here')).toBeVisible();
 await expect(page.getByLabel('Xerox 2026-03-02')).toHaveValue('30');
 await page.getByLabel('Xerox 2026-03-02').fill('35');
 await expect(page.getByText('Accounts have ₹30')).toBeVisible();
 await page.getByLabel('Auto 2026-03-04').fill('80');
 await page.locator('.item',{hasText:'Tea'}).click();
 page.once('dialog',d=>d.accept());
 await page.getByRole('button',{name:'Remove',exact:true}).click();
 await expect(page.getByText('1 removed from what Accounts have.')).toBeVisible();
 await page.getByRole('button',{name:'Put back'}).click();
 await expect(page.locator('.item',{hasText:'Tea'})).toBeVisible();
 await expect(page.locator('.saved.ok')).toBeVisible();
 expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
 await page.getByRole('button',{name:'Check and send'}).click();
 await page.getByRole('button',{name:'Send to Accounts'}).click();
 await expect(page.getByRole('heading',{name:'Sent to Accounts'})).toBeVisible();

 // A handwritten sheet is read, checked beside the photo and compared.
 const two=await make('Paper Cycle QA');
 await page.goto(two.path+'#/paper');
 const picture={name:'sheet.png',mimeType:'image/png',buffer:await page.screenshot()};
 const sent=await request.post(two.path+'/api/paper',{multipart:{kind:'expense',...period,file:picture}});
 expect(sent.ok(),await sent.text()).toBeTruthy();
 await page.setViewportSize({width:1360,height:900});
 await page.goto('/#Expenses');
 const card=page.locator('.billcard',{hasText:'Paper Cycle QA'});
 await card.getByRole('button',{name:'Check this sheet'}).click();
 const box=page.getByRole('dialog');
 await expect(box.getByLabel('Expense amount')).toHaveCount(3,{timeout:20000});
 await expect(box.locator('.sheetbox')).toHaveCount(3);
 await expect(box.locator('tr',{hasText:'differs'})).toContainText('Xerox');
 await expect(box.getByText('1 recorded expense is not on this sheet:')).toBeVisible();
 await box.getByLabel('Expense amount').nth(2).fill('11');
 await expect(box.locator('tr',{hasText:'differs'})).toHaveCount(0);
 await box.getByRole('button',{name:'Compare with our expenses'}).click();
 await expect(box.getByText('Handwritten sheet checked by')).toBeVisible();
 for(const text of ['Different amount','Same','Only on supervisor','Not on supervisor'])await expect(box.locator('tbody .pill',{hasText:text}).first()).toBeVisible();
 await box.getByRole('button',{name:"Different amounts: use supervisor's"}).click();
 await box.getByRole('button',{name:'Add remaining supervisor-only lines'}).click();
 await box.getByRole('button',{name:'Keep remaining records missing from their sheet'}).click();
 await box.getByRole('button',{name:'Save final sheet'}).click();
 await expect(box.getByText('Comparison done.')).toBeVisible();
 await expect(box).toContainText('₹121');
});
