const {test,expect}=require('./fixture.cjs');

test('filtered payment details never show an older result after an error',async({page})=>{
 const {setup}=await (await page.request.get('/api/session')).json();
 const data={name:'Test accounts',login:'browser-qa',password:'local-browser-fixture'};
 expect((await page.request.post(setup?'/api/setup':'/api/login',{data})).ok()).toBeTruthy();
 await page.goto('/#Reports');
 await page.getByRole('button',{name:'Open balances',exact:true}).click();
 await expect(page.getByRole('heading',{name:'Open balances',exact:true})).toBeVisible();
 await expect(page.getByText(/payable · .* to recover/)).toBeVisible();
 await page.getByRole('button',{name:'Payment checks',exact:true}).click();
 await expect(page.getByRole('heading',{name:'Payment checks',exact:true})).toBeVisible();
 await expect(page.locator('.wb-section input[type=date]')).toHaveCount(0);
 await page.getByRole('button',{name:'Recorded payments by source',exact:true}).click();
 await expect(page.getByRole('heading',{name:'Recorded payments by source'})).toBeVisible();
 const dates=page.locator('.wb-section input[type=date]');
 await dates.first().fill('2026-02-01');
 await dates.last().fill('2026-01-01');
 await expect(page.getByText('From date must be on or before To date.')).toBeVisible();
 await expect(page.locator('a[href*="recorded-payments"]')).toHaveCount(0);
 await page.getByRole('button',{name:'Clear filters',exact:true}).click();
 await expect(page.locator('a[href*="recorded-payments"]')).toHaveCount(2);
});

test('phone preserves version conflicts and retries a network failure',async({page})=>{
 await page.setViewportSize({width:390,height:840});
 const key='fl-form-abcdefgh-1';
 await page.addInitScript(key=>localStorage.setItem(key,JSON.stringify({version:1,ulb:'Town',data:{entries:[],note:'Check fuel bill'}})),key);
 const form={version:2,kind:'expense',editing:true,period_start:'2026-05-01',period_end:'2026-05-03',ulb:'Town',data:{entries:[{id:'1',date:'2026-05-02',amount:'50',category:'Auto',photos:[]}],note:'Verify taxi'}};
 await page.route('**/api/home',r=>r.fulfill({json:{today:'2026-05-10'}}));
 let saves=0;
 await page.route('**/api/forms/1',r=>{
  if(r.request().method()==='GET')return r.fulfill({json:form});
  if(++saves===1)return r.abort('internetdisconnected');
  return r.fulfill({json:{version:3}});
 });
 await page.goto('/f/abcdefgh-test#/form/1');
 await expect(page.getByText('Check fuel bill')).toBeVisible();
 await expect(page.getByText('Verify taxi')).toBeVisible();
 expect(saves).toBe(0);
 page.on('dialog',d=>d.accept());
 await page.getByText('Discard phone draft and open saved sheet').click();
 await page.locator('textarea').fill('Taxi verified');
 await expect(page.getByRole('button',{name:'Try again',exact:true})).toBeVisible();
 expect(await page.evaluate(k=>localStorage.getItem(k),key)).toContain('Taxi verified');
 await page.evaluate(()=>window.dispatchEvent(new Event('online')));
 await expect(page.getByRole('status')).toHaveText('Saved');
 expect(await page.evaluate(k=>localStorage.getItem(k),key)).toBeNull();
 expect(saves).toBe(2);
});
