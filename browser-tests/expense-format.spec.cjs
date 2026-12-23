const {test,expect}=require('./fixture.cjs');

test('expense form keeps dates across columns and totals across heads',async({page})=>{
  const credentials={login:'browser-qa',password:'local-browser-fixture'};
  const session=await (await page.request.get('/api/session')).json();
  const login=await page.request.post(session.setup?'/api/setup':'/api/login',{data:{...credentials,name:'Test accounts'}});
  expect(login.ok()).toBe(true);
  await page.goto('/#Expenses');
  await page.getByRole('button',{name:'Enter bill',exact:true}).first().click();
  await expect(page.getByRole('combobox',{name:'Expense line',exact:true})).toHaveCount(0);
  await page.getByRole('button',{name:'Add Train fare',exact:true}).click();
  await page.getByLabel('Train fare amount, line 1',{exact:true}).fill('120');
  await page.getByLabel('Train fare company QR, line 1').fill('30');
  await page.getByRole('button',{name:'Add Medical',exact:true}).click();
  await page.getByLabel('Medical amount, line 1').fill('50');
  await page.getByLabel('Medical company QR, line 1').fill('15');
  const payer = await page.getByLabel('Medical who paid, line 1').boundingBox();
  const qrBox = await page.getByLabel('Medical company QR, line 1').boundingBox();
  expect(Math.abs(payer.y - qrBox.y)).toBeLessThan(5);
  expect(qrBox.x).toBeGreaterThanOrEqual(payer.x + payer.width);
  await expect(page.locator('.bill-line')).toContainText('Company QR \u20b945');
  await expect(page.getByLabel('Train fare company QR, line 1')).toHaveValue('30');
  const med=page.getByLabel('Medical deduction, line 1');
  await med.fill('40');
  await expect(page.getByRole('alert')).toContainText('Company QR exceeds');
  await expect(page.getByRole('button',{name:'Save sheet',exact:true})).toBeDisabled();
  await med.fill('5');
  await expect(page.locator('.bill-line')).toContainText('Balance before advances ₹120');
  await expect(page.getByLabel('Medical who paid, line 1')).toHaveValue('split');
  await page.getByRole('button',{name:'Browse all'}).click();
  await page.getByRole('button',{name:'Add Petrol',exact:true}).click();
  await page.getByLabel('Petrol amount, line 1').fill('90');
  await expect(page.getByPlaceholder('Tracko',{exact:true})).toBeVisible();
  await page.getByRole('button',{name:'Remove Petrol'}).click();
  await expect(page.locator('.bill-line')).toContainText('Balance before advances ₹120');
  await page.setViewportSize({width:390,height:844});
  const entry=page.locator('.bill-entry');
  expect(await entry.evaluate(e=>e.scrollWidth<=e.clientWidth+1)).toBe(true);
  await page.setViewportSize({width:1280,height:800});
  await page.getByRole('button',{name:'Add line',exact:true}).click();
  await page.getByRole('button',{name:'Add Xerox',exact:true}).click();
  await page.getByLabel('Xerox amount, line 2',{exact:true}).fill('20');
  await page.getByLabel('Xerox who paid, line 2').selectOption({label:'Company QR'});
  await expect(page.getByLabel('Xerox company QR, line 2')).toHaveValue('20');
  await page.getByLabel('Find expense head').fill('room acc');
  await page.getByRole('button',{name:'Add Room accessories',exact:true}).click();
  await page.getByLabel('Room accessories amount, line 2').fill('40');
  await expect(page.getByLabel('Room accessories company QR, line 2')).toHaveValue('');
  await page.getByLabel('Room accessories who paid, line 2').selectOption('Cash');
  await expect(page.getByLabel('Xerox company QR, line 2')).toHaveValue('20');
  await page.getByLabel('Room accessories amount, line 2').fill('');
  await page.getByRole('group',{name:'Choose a date'}).getByRole('button').first().click();
  await expect(page.getByLabel('Train fare amount, line 1',{exact:true})).toHaveValue('120');
  await page.getByRole('button',{name:'Full sheet',exact:true}).click();
  const grid=page.getByRole('table',{name:'Expense sheet by date'});
  await expect(grid).toBeVisible();
  await grid.getByLabel('Lunch amount, line 1',{exact:true}).fill('80');
  await expect(grid.getByLabel('Medical company QR, line 1')).toHaveValue('15');
  await expect(grid.getByLabel('Train fare company QR, line 1')).toHaveValue('30');
  await expect(grid.locator('tfoot')).toContainText('270');
  await page.getByLabel('Find expense head').fill('Xerox');
  await expect(grid.getByLabel('Xerox amount, line 2',{exact:true})).toHaveValue('20');
  await expect(grid.locator('tfoot')).toContainText('270');
});

test('editing a company-paid photo keeps QR on its original category only', async({page})=>{
  const credentials={login:'browser-qa',password:'local-browser-fixture'};
  const session=await (await page.request.get('/api/session')).json();
  const login=await page.request.post(session.setup?'/api/setup':'/api/login',{data:{...credentials,name:'Test accounts'}});
  expect(login.ok()).toBe(true);
  const url='/api/supervisor-expenses';
  const created=await page.request.post(url,{data:{
    new_supervisor:{name:'Mixed payments',pc_name:'Fixture PC',ulb:'East'},
    period_start:'2026-12-01',period_end:'2026-12-10',
    lines:[{date:'2026-12-05',description:'2.png',amounts:{Xerox:'40'},payment_mode:'Company QR (paid by company)'}]
  }});
  const {id}=await created.json();
  await page.goto('/#Expenses');
  await page.getByRole('button',{name:'All dates',exact:true}).click();
  await page.getByRole('button',{name:'Mixed payments',exact:true}).click();
  const dialog=page.getByRole('dialog');
  await dialog.getByLabel('Find expense head').fill('room acc');
  await dialog.getByRole('button',{name:'Add Room accessories',exact:true}).click();
  await dialog.getByLabel('Room accessories amount, line 1').fill('40');
  await dialog.getByLabel('Room accessories who paid, line 1').selectOption('Cash');
  await dialog.getByRole('button',{name:'Add Medical',exact:true}).click();
  await dialog.getByLabel('Medical amount, line 1').fill('30');
  await dialog.getByLabel('Medical company QR, line 1').fill('10');
  await expect(dialog.getByLabel('Xerox company QR, line 1')).toHaveValue('40');
  await dialog.getByRole('button',{name:'Full sheet',exact:true}).click();
  const foot=dialog.locator('.matrix-scroll tfoot');
  await expect(foot).toContainText(/Total submitted\D*110/);
  await expect(foot).toContainText(/Paid by company QR\D*50/);
  await expect(foot).toContainText(/To pay supervisor\D*60/);
  await expect(foot).not.toContainText('Less deductions');
  const saved=page.waitForResponse(r=>r.url().endsWith(url+'/'+id)&&r.request().method()==='POST');
  await dialog.getByRole('button',{name:'Save expense lines'}).click();
  expect((await saved).ok()).toBe(true);
  const result=await (await page.request.get(url+'/'+id)).json();
  expect(result.lines[0].details.category_modes).toEqual({'Room accessories':'Cash'});
  expect(result.lines[0].details.category_qr).toEqual({Xerox:'40',Medical:'10'});
  expect(Number(result.settlement.payable)).toBe(60);
});

test('the full sheet keeps one column for each date and every expense inside it',async({page})=>{
  const credentials={login:'browser-qa',password:'local-browser-fixture'};
  const session=await (await page.request.get('/api/session')).json();
  expect((await page.request.post(session.setup?'/api/setup':'/api/login',{data:{...credentials,name:'Test accounts'}})).ok()).toBe(true);
  const url='/api/supervisor-expenses',errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  const {id}=await (await page.request.post(url,{data:{new_supervisor:{name:'One column a day',pc_name:'Fixture PC',ulb:'East'},period_start:'2026-12-01',period_end:'2026-12-10',
    lines:[{date:'2026-12-04',description:'Site visit',amounts:{Petrol:'100'},details:{km:'20'}},{date:'2026-12-05',description:'Registers',amounts:{Stationery:'260'}},
      {date:'2026-12-05',description:'Copies',amounts:{Xerox:'120'}},{date:'2026-12-05',description:'More copies',amounts:{Xerox:'30'}}]}})).json();
  const before=await (await page.request.get(url+'/'+id)).json();
  await page.goto('/#Expenses');
  await page.getByRole('button',{name:'All dates',exact:true}).click();
  await page.getByRole('button',{name:'One column a day',exact:true}).click();
  // Quick entry: one button for each date, then the expenses of that date.
  const dates=page.getByRole('group',{name:'Choose a date'}),sameDay=page.getByRole('group',{name:'Expenses of this date'});
  await expect(dates.getByRole('button')).toHaveText([/04\/12\/2026 · ₹100/,/05\/12\/2026 · ₹410/]);
  await expect(sameDay).toHaveCount(0);
  await dates.getByRole('button').nth(1).click();
  await expect(sameDay.getByRole('button')).toHaveText([/Registers · ₹260/,/^Copies · ₹120/,/More copies · ₹30/]);
  await sameDay.getByRole('button').nth(1).click();
  await expect(page.getByLabel('Xerox amount, line 3',{exact:true})).toHaveValue('120');
  if(process.env.SHOTS){await dates.scrollIntoViewIfNeeded();await page.screenshot({path:process.env.SHOTS+'/quick.png'})}
  await page.getByRole('button',{name:'Full sheet',exact:true}).click();
  const grid=page.getByRole('table',{name:'Expense sheet by date'}),head=grid.locator('thead tr').first(),foot=grid.locator('tfoot');
  await expect(head.locator('input[type=date]')).toHaveCount(2);
  await expect(foot).toContainText('410');await expect(foot).toContainText('510');
  await expect(grid.getByLabel('Xerox amount, line 3',{exact:true})).toHaveValue('120');
  await expect(grid.getByLabel('Xerox amount, line 4',{exact:true})).toHaveValue('30');
  // Clearing and typing again stays with the same expense.
  const copies=grid.getByLabel('Xerox amount, line 3',{exact:true});
  await copies.fill('');await copies.pressSequentially('125');await expect(copies).toHaveValue('125');
  if(process.env.SHOTS){await grid.scrollIntoViewIfNeeded();await page.screenshot({path:process.env.SHOTS+'/day.png'})}
  // Typing a date on the way past another day does not join them.
  const first=head.locator('input[type=date]').first();
  await first.fill('2026-12-05');await expect(head.locator('input[type=date]')).toHaveCount(2);
  await first.fill('2026-12-03');await first.blur();
  await expect(head.locator('input[type=date]')).toHaveCount(2);
  await page.getByRole('button',{name:'Add day',exact:true}).click();
  await expect(head.locator('input[type=date]')).toHaveCount(3);
  await expect(head.locator('input[type=date]').last()).toHaveValue('2026-12-06');
  await grid.getByLabel('Description, line 5').fill('Tea');
  await grid.getByLabel('Lunch amount, line 5',{exact:true}).fill('45');
  await expect(foot).toContainText('560');
  await page.getByRole('button',{name:'Save expense lines'}).click();
  await expect.poll(async()=>(await (await page.request.get(url+'/'+id)).json()).lines.length).toBe(5);
  const after=await (await page.request.get(url+'/'+id)).json();
  expect(after.lines.map(l=>[l.date,l.description,l.amounts])).toEqual([['2026-12-03','Site visit',{Petrol:'100'}],['2026-12-05','Registers',{Stationery:'260'}],
    ['2026-12-05','Copies',{Xerox:'125'}],['2026-12-05','More copies',{Xerox:'30'}],['2026-12-06','Tea',{Lunch:'45'}]]);
  expect(after.lines.slice(0,4).map(l=>l.id)).toEqual(before.lines.map(l=>l.id));
  const paper=await (await page.request.get(url+'/'+id+'/print')).text();
  expect(paper.split('<th>05/12/2026</th>').length).toBe(2);
  expect(paper).toContain('Copies (₹125');expect(paper).toContain('₹155');expect(paper).toContain('₹415');
  expect(errors).toEqual([]);
});

test('an amount typed on a day whose only expense has a bill becomes its own expense',async({page})=>{
  const session=await (await page.request.get('/api/session')).json(),url='/api/supervisor-expenses';
  await page.request.post(session.setup?'/api/setup':'/api/login',{data:{login:'browser-qa',password:'local-browser-fixture',name:'Test accounts'}});
  const {id}=await (await page.request.post(url,{data:{new_supervisor:{name:'Bill on its own',pc_name:'Fixture PC',ulb:'East'},period_start:'2026-12-01',period_end:'2026-12-10',
    bill:'Bill 7',lines:[{date:'2026-12-05',description:'Copies',amounts:{Xerox:'120'}}]}})).json();
  await page.goto('/#Expenses');
  await page.getByRole('button',{name:'All dates',exact:true}).click();
  await page.getByRole('button',{name:'Bill on its own',exact:true}).click();
  await page.getByRole('button',{name:'Full sheet',exact:true}).click();
  const grid=page.getByRole('table',{name:'Expense sheet by date'}),row=grid.getByRole('row').filter({hasText:'Lunch'}).first();
  await row.locator('input').first().click();
  await page.keyboard.type('45',{delay:40});
  await expect(row.locator('input').first()).toHaveValue('45');
  await expect(grid.locator('input[type=date]')).toHaveCount(1);
  await page.getByRole('button',{name:'Save expense lines'}).click();
  await expect.poll(async()=>(await (await page.request.get(url+'/'+id)).json()).lines.map(l=>[l.date,l.amounts])).toEqual([['2026-12-05',{Xerox:'120'}],['2026-12-05',{Lunch:'45'}]]);
});
