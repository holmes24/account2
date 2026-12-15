const {test,expect}=require('@playwright/test');

test('expense form keeps dates across columns and totals across heads',async({page})=>{
  const credentials={login:'browser-qa',password:'local-browser-fixture'};
  const session=await (await page.request.get('/api/session')).json();
  const login=await page.request.post(session.setup?'/api/setup':'/api/login',{data:{...credentials,name:'Test accounts'}});
  expect(login.ok()).toBe(true);
  await page.goto('/#Expenses');
  await page.getByRole('button',{name:'Enter bill',exact:true}).first().click();
  const grid=page.getByRole('table',{name:'Expense sheet by date'});
  await expect(grid).toBeVisible();
  await grid.getByLabel('Train fare amount, line 1',{exact:true}).fill('120');
  await grid.getByLabel('Lunch amount, line 1',{exact:true}).fill('80');
  await expect(grid.locator('tfoot')).toContainText('200');
  await page.getByRole('button',{name:'Add line',exact:true}).click();
  await grid.getByLabel('Xerox amount, line 2',{exact:true}).fill('20');
  await expect(grid.locator('tfoot')).toContainText('220');
  await page.getByLabel('Find expense head').fill('Xerox');
  await expect(grid.getByLabel('Xerox amount, line 2',{exact:true})).toHaveValue('20');
  await expect(grid.locator('tfoot')).toContainText('220');
});
