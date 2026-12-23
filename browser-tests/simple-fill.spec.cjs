const {test,expect}=require('./fixture.cjs');

test('a supervisor types values beside each expense, day and team, and sends both sheets',async({page})=>{
 const post=async(url,data)=>{const r=await page.request.post(url,{data});expect(r.ok(),await r.text()).toBe(true);return r.json()};
 const session=await (await page.request.get('/api/session')).json();
 await post(session.setup?'/api/setup':'/api/login',{name:'Test accounts',login:'browser-qa',password:'local-browser-fixture'});
 const {id}=await post('/api/supervisor-expenses/supervisors',{name:'Simple Fill QA',pc_name:'Demo PC',ulb:'Example ULB'});
 const {path}=await post('/api/supervisor-links/'+id,{action:'create'});
 const errors=[];page.on('pageerror',e=>errors.push(e.message));
 await page.setViewportSize({width:360,height:640});
 const button=(name,exact=true)=>page.getByRole('button',{name,exact});
 const fits=async()=>expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(360);
 const shot=async(n,fullPage=false)=>{if(process.env.SHOTS)await page.screenshot({path:process.env.SHOTS+'/'+n+'.png',fullPage})};
 await page.goto(path);await button('English').click();await fits();await shot('f1',true);

 // Expense sheet for the earlier dates, so every day of it can be filled.
 await page.locator('.fillCard.expense').click();
 await page.locator('.choices button').nth(1).click();
 const {periods,weeks}=await (await page.request.get(path+'/api/home')).json();
 await page.getByRole('button',{name:/^Start/}).click();
 await expect(page.locator('.fillRows')).toBeVisible();await fits();
 await page.getByLabel('Auto',{exact:true}).fill('40');
 await page.getByLabel('Auto',{exact:true}).press('Enter');
 await expect(page.getByLabel('Petrol',{exact:true})).toBeFocused();
 await page.getByLabel('Lunch',{exact:true}).fill('90.50');
 await expect(page.locator('.fillSum')).toContainText('₹130.5');await shot('f2');
 // A mistake can be cleared, and the same expense can be typed for many days.
 await page.getByLabel('Petrol',{exact:true}).fill('7');await page.getByLabel('Petrol',{exact:true}).fill('');
 await button('By expense').click();
 await page.locator('.strip button',{hasText:'Auto'}).click();
 await page.locator('.fillRows input.box').first().fill('30');
 await expect(page.locator('.fillSum')).toContainText('₹70');await fits();await shot('f3');
 const png=Buffer.from(await page.evaluate(()=>{const c=document.createElement('canvas');c.width=c.height=300;const x=c.getContext('2d');x.fillStyle='#fff';x.fillRect(0,0,300,300);x.fillStyle='#000';x.fillText('Auto bill',50,50);return c.toDataURL('image/png').split(',')[1]}),'base64');
 await page.locator('.fillBill input').first().setInputFiles({name:'bill.png',mimeType:'image/png',buffer:png});
 await expect(page.locator('.fillBill.ok')).toHaveCount(1);
 await expect(page.locator('.saved.ok')).toBeVisible();
 // What was typed is still there after the page is opened again.
 await page.reload();
 await expect(page.getByLabel('Lunch',{exact:true})).toHaveValue('90.50');
 const send=async()=>{await button('Check and send').click();await button('Send to Accounts').click();await expect(page.getByRole('heading',{name:'Sent to Accounts'})).toBeVisible();await button('Go to first screen').click()};
 await send();

 // Wage sheet: two teams by day, then one team by day of the week.
 await page.locator('.fillCard.wage').click();
 await page.locator('.choices button').nth(1).click();
 await page.getByRole('button',{name:/^Start/}).click();
 for(const [n,name,plates] of [[1,'Ravi','25'],[2,'Sunil','30']]){
  await button('Add team').click();
  await expect(page.getByLabel('Worker name '+n,{exact:true})).toBeFocused(); // The new row takes the cursor by itself.
  await page.getByLabel('Worker name '+n,{exact:true}).fill(name);
  await page.getByLabel(name,{exact:true}).fill(plates);
 }
 await button('Add team').click();
 await expect(page.getByLabel('Worker name 3',{exact:true})).toBeFocused();
 await page.locator('.fillRow',{has:page.getByLabel('Worker name 3',{exact:true})}).locator('input.box').fill('4');
 await expect(page.locator('.fillSum')).toContainText('59 plates');await fits();await shot('f4');
 await button('By team').click();await button('Sunil').click();
 await page.locator('.fillRows input.box').first().fill('12');
 await expect(page.locator('.fillSum')).toContainText('42 plates');await fits();await shot('f5');
 await send();

 // Accounts receive exactly what was typed.
 const home=await (await page.request.get(path+'/api/home')).json();
 const form=async kind=>{const f=home.forms.find(x=>x.kind===kind);expect(f.sent).toBeTruthy();return (await (await page.request.get(path+'/api/forms/'+f.id)).json())};
 const e=await form('expense'),w=await form('wage');
 expect([e.period_start,w.period_start]).toEqual([periods[1][0],weeks[1][0]]);
 expect(e.data.entries.map(x=>[x.date,x.category,Number(x.amount),x.photos.length]).sort()).toEqual([[e.period_start,'Auto',30,1],[e.period_end,'Auto',40,0],[e.period_end,'Lunch',90.5,0]].sort());
 expect(w.data.teams.map(x=>[x.names[0],Object.values(x.days).map(d=>d.t).sort()])).toEqual([['Ravi',['25']],['Sunil',['12','30']],['',['4']]]);
 expect(errors).toEqual([]);
});
