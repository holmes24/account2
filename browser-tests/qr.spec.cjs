const {test,expect}=require('@playwright/test');

test('QR register links a payment to an existing Xerox line',async({page})=>{
  const credentials={login:'browser-qa',password:'local-browser-fixture'};
  const session=await (await page.request.get('/api/session')).json();
  const login=await page.request.post(session.setup?'/api/setup':'/api/login',{data:{...credentials,name:'Test accounts'}});
  expect(login.ok()).toBe(true);
  const sheet=await page.request.post('/api/supervisor-expenses',{data:{
    new_supervisor:{name:'QR Supervisor',pc_name:'Fixture PC',ulb:'East'},
    period_start:'2026-12-01',period_end:'2026-12-10',
    lines:[{date:'2026-12-04',description:'Copies',amounts:{Xerox:'20'}}]
  }});
  expect(sheet.ok()).toBe(true);
  await page.goto('/#Expenses');
  await page.getByRole('button',{name:'QR payments',exact:true}).click();
  await page.getByLabel('Payment date').fill('2026-12-04');
  await page.getByRole('combobox',{name:'Field supervisor'}).selectOption({label:await page.locator('option').filter({hasText:'QR Supervisor'}).first().innerText()});
  await page.getByLabel('Expense head').selectOption('Xerox');
  await page.getByLabel('Amount (₹)').fill('10');
  await page.getByLabel('Expense line').selectOption({index:1});
  await page.getByRole('button',{name:'Link payment to expense'}).click();
  await expect(page.getByText('Payment recorded.',{exact:false})).toBeVisible();
  await expect(page.getByRole('cell',{name:'Copies'})).toBeVisible();
  await page.getByRole('button',{name:'Against QR advance'}).click();
  await expect(page.getByRole('button',{name:'Record advance given'})).toBeEnabled();
});
