const { test, expect } = require('@playwright/test');
const AxeBuilder = require('@axe-core/playwright').default;

test('accounts workspace, wage navigation and claim analytics', async ({ page, request }) => {
  const account = { login: 'browser-qa', password: 'local-browser-fixture', name: 'Test accounts' };
  const session = await request.get('/api/session');
  if ((await session.json()).setup) expect((await request.post('/api/setup', { data: account })).ok()).toBe(true);
  await page.goto('/');
  await page.getByRole('button', { name: 'Open wage example' }).click();
  await expect(page.getByRole('heading', { name: 'Wages', exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Home', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Accounts workspace' })).toBeVisible();
  await page.locator('.signin').getByRole('button', { name: 'Sign in' }).click();
  const dialog = page.getByRole('dialog');
  await dialog.getByLabel('Login', { exact: true }).fill(account.login);
  await dialog.getByLabel('Password', { exact: true }).fill(account.password);
  await dialog.getByRole('button', { name: 'Sign in' }).click();
  await expect(page.getByRole('heading', { name: 'Financial overview' })).toBeVisible();
  await checkAccessibility(page);
  await page.getByRole('button', { name: 'Reports', exact: true }).click();
  await page.getByRole('button', { name: 'Claim analytics' }).click();
  await expect(page.getByText('0 matching claims')).toBeVisible();
  await checkAccessibility(page);

  const sheet = await page.request.post('/api/supervisor-expenses', {data:{
    new_supervisor:{name:'Audit fixture',pc_name:'Fixture PC'}, period_start:'2026-08-01',period_end:'2026-08-31',
    lines:[{date:'2026-08-05',description:'Pending original receipt',amounts:{Xerox:'35.50'},details:{bill_pending:true}},
           {date:'2026-08-06',description:'Receipt already filed',amounts:{Xerox:'12.20'}}]
  }});
  expect(sheet.ok()).toBe(true);
  await page.getByRole('button',{name:'Expenses',exact:true}).click();
  await page.getByRole('button',{name:'All dates',exact:true}).click();
  await page.getByRole('button',{name:'Missing bills 1',exact:true}).click();
  await page.getByRole('button',{name:'Audit fixture',exact:true}).click();
  const review=page.getByRole('dialog');
  await expect(review.getByRole('button',{name:'Missing bills (1)'})).toHaveAttribute('aria-pressed','true');
  const lines=review.getByRole('table',{name:'Expense lines'});
  await expect(lines.getByText('Pending original receipt',{exact:false}).first()).toBeVisible();
  await expect(lines.getByText('Receipt already filed',{exact:false})).toHaveCount(0);
  await review.getByRole('button',{name:'All lines (2)'}).click();
  await review.getByRole('button',{name:/^Line 2 ·/}).click();
  await expect(review.getByLabel('Description, line 2')).toHaveValue('Receipt already filed');
  const second = await page.request.post('/api/supervisor-expenses', { data: {
    new_supervisor: {name:'Audit fixture', pc_name:'Second coordinator', ulb:'Second ULB'},
    period_start:'2026-08-01', period_end:'2026-08-31',
    lines:[{date:'2026-08-05',description:'Second supervisor receipt',amounts:{Xerox:'10'}}]
  }});
  expect(second.ok()).toBe(true);
  const ambiguous = await page.request.post('/api/supervisor-expenses/resolve', {data:{fs_name:'Audit fixture'}});
  expect(ambiguous.status()).toBe(400);
  await page.reload();
  await page.getByRole('button', {name:'Enter bill', exact:true}).click();
  await dialog.getByLabel('Field supervisor name').fill('Audit fixture');
  const choices = dialog.getByRole('group', {name:'Supervisors named Audit fixture'});
  await expect(choices.getByRole('button')).toHaveCount(2);
  await choices.getByRole('button', {name:/Second coordinator/}).click();
  await expect(dialog.getByLabel('ULB', {exact:true})).toHaveValue('Second ULB');
  await choices.getByRole('button', {name:/Fixture PC/}).click();
  await expect(dialog.getByLabel('ULB', {exact:true})).toHaveValue('');
  await expect(dialog.getByLabel('Project Coordinator (PC)')).toHaveValue('Fixture PC');
  await dialog.getByRole('button',{name:'Add Xerox',exact:true}).click();
  const amount = dialog.getByLabel('Xerox amount, line 1');
  await amount.fill('1e2');
  await expect(amount).toHaveAttribute('aria-invalid','true');
  await expect(dialog.getByRole('alert')).toContainText('Enter amounts');
  const save = dialog.getByRole('button', {name:'Save sheet',exact:true});
  await expect(save).toBeDisabled();
  await amount.fill('35.50');
  await expect(save).toBeEnabled();
  await expect(dialog.locator('.bill-line')).toContainText('35.50');
  await page.setViewportSize({width:390,height:844});
  await expect(choices).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true);
  const start = await dialog.getByLabel('Expense period from').inputValue();
  await dialog.getByLabel('Date, line 1', {exact:true}).fill(start);
  await dialog.getByLabel('Description, line 1').fill('Photocopy for field office');
  const created = page.waitForResponse(r => r.request().method() === 'POST' && r.url().endsWith('/api/supervisor-expenses'));
  await save.click();
  const response = await created;
  expect(response.ok()).toBe(true);
  const {id} = await response.json();
  const savedSheet = await (await page.request.get('/api/supervisor-expenses/' + id)).json();
  expect(savedSheet.pc_name).toBe('Fixture PC');
  expect(Number(savedSheet.total)).toBe(35.50);
});

async function checkAccessibility(page) {
  const audit = await new AxeBuilder({ page }).withTags(['wcag2a','wcag2aa','wcag21a','wcag21aa']).analyze();
  const findings = audit.violations.map(v => ({rule:v.id, nodes:v.nodes.map(n => n.target)}));
  expect(findings).toEqual([]);
}
