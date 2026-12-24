const { test, expect } = require('./fixture.cjs');

test('All dates preserves the repeating expense cycle', async ({ page }) => {
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  page.on('console', message => {
    if (message.type() === 'error') errors.push(message.text());
  });
  const credentials = {login:'browser-qa', password:'local-browser-fixture'};
  const session = await (await page.request.get('/api/session')).json();
  const login = session.setup
    ? await page.request.post('/api/setup', {data:{...credentials, name:'Test accounts'}})
    : await page.request.post('/api/login', {data:credentials});
  expect(login.ok()).toBe(true);
  for (const ulb of ['East ULB','West ULB']) {
    const sheet = await page.request.post('/api/supervisor-expenses', {data:{
      new_supervisor:{name:ulb+' supervisor',pc_name:'Fixture PC',ulb},
      period_start:'2026-12-03',period_end:'2026-12-09',
      lines:[{date:'2026-12-04',amounts:{Xerox:'20'}}]
    }});
    expect(sheet.ok()).toBe(true);
  }
  await page.goto('/#Expenses');
  const ulb = page.getByLabel('ULB', {exact:true});
  const supervisor = page.getByLabel('Supervisor for expense cycle', {exact:true});
  await page.getByText(/^More filters/).click();
  await ulb.selectOption('East ULB');
  await expect(supervisor.locator('option')).toHaveCount(2);
  await supervisor.selectOption({index:1});
  await expect(supervisor.locator('option:checked')).toContainText('East ULB supervisor');
  await ulb.selectOption('West ULB');
  await expect(supervisor).toHaveValue('');
  await expect(supervisor.locator('option').last()).toContainText('West ULB supervisor');
  await ulb.selectOption('');
  await ulb.selectOption('East ULB');
  const save = page.getByRole('button', {name:'Use as repeating cycle'});
  await expect(page.getByLabel('Period from', {exact:true})).not.toHaveValue('');
  const from = page.getByLabel('Period from', {exact:true});
  const to = page.getByLabel('Period to', {exact:true});
  await from.fill('2026-12-03');
  await to.fill('2026-12-09');
  const allSheets = page.waitForResponse(response => {
    const url = new URL(response.url());
    return url.pathname === '/api/supervisor-expenses' && url.searchParams.get('start') === '' && url.searchParams.get('end') === '';
  });
  await page.getByRole('button', {name:'All dates', exact:true}).click();
  expect((await allSheets).ok()).toBe(true);
  await expect(from).toHaveValue('2026-12-03');
  await expect(to).toHaveValue('2026-12-09');
  await save.click();
  await expect(page.getByText('Repeating cycle saved.')).toBeVisible();
  await page.getByRole('button', {name:'Show selected period'}).click();
  await expect(page.getByRole('button', {name:'All dates', exact:true})).toHaveAttribute('aria-pressed','false');
  // Simulate a slow period request completing after a newer All dates response.
  const previous=url=>url.pathname==='/api/supervisor-expenses' && url.searchParams.get('start')==='2025-12-03';
  let release;
  const hold=new Promise(resolve=>{release=resolve});
  await page.route(previous,async route=>{
    await hold;
    await route.fulfill({json:{items:[]}});
  });
  const pending=page.waitForRequest(r=>previous(new URL(r.url())));
  await from.fill('2025-12-03');
  await pending;
  const latest=page.waitForResponse(r=>new URL(r.url()).searchParams.get('start')===''
    && new URL(r.url()).pathname==='/api/supervisor-expenses');
  await page.getByRole('button',{name:'All dates',exact:true}).click();
  await latest;
  const east=page.getByRole('button',{name:'East ULB supervisor',exact:true});
  await expect(east).toBeVisible();
  const delayed=page.waitForResponse(r=>previous(new URL(r.url())));
  release();
  await (await delayed).finished();
  await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
  await expect(east).toBeVisible();
  await page.getByRole('button',{name:'Reset cycle'}).click();
  await expect(page.getByText('Cycle reset to inherited default.')).toBeVisible();
  await expect(page.getByText(/Monthly cycle/)).toBeVisible();
  expect(errors).toEqual([]);
});
