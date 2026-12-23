const {test,expect}=require('./fixture.cjs');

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
  await page.getByRole('button',{name:'Company QR',exact:true}).click();
  await page.getByLabel('Payment date').fill('2026-12-04');
  await page.getByRole('combobox',{name:'Field supervisor'}).selectOption({label:await page.locator('option').filter({hasText:'QR Supervisor'}).first().innerText()});
  await page.getByLabel('Expense head').selectOption('Xerox');
  await page.getByLabel('Amount (₹)').fill('10');
  await page.getByLabel('Expense line').selectOption({index:1});
  await page.getByRole('button',{name:'Link payment to expense'}).click();
  await expect(page.getByText('Payment recorded.',{exact:false})).toBeVisible();
  await expect(page.getByRole('cell',{name:'Copies'})).toBeVisible();
  await page.getByRole('button',{name:'Against QR advance'}).click();
  await page.getByRole('combobox',{name:'Field supervisor'}).selectOption({label:await page.locator('option').filter({hasText:'QR Supervisor'}).first().innerText()});
  await expect(page.getByRole('button',{name:'Record advance given'})).toBeEnabled();
  const {id}=await sheet.json();
  const submitted=await page.request.post('/api/supervisor-expenses/'+id+'/action',{data:{action:'Submit'}});
  expect(submitted.ok()).toBe(true);
  await page.reload();
  await page.getByRole('button',{name:'QR payments',exact:true}).click();
  await page.getByRole('button',{name:'Company QR',exact:true}).click();
  await page.getByRole('button',{name:'#'+id+' · Submitted',exact:true}).click();
  const dialog=page.getByRole('dialog');
  for(const name of ['Expense sheet by date','Expense lines']){
    await expect(dialog.getByRole('table',{name,exact:true}).getByText('Company QR ₹10',{exact:true})).toBeVisible();
  }
  await dialog.getByRole('button',{name:'Edit expense lines',exact:true}).click();
  await expect(dialog.getByRole('cell',{name:/Xerox Company QR/}).first()).toBeVisible();
});

test('merchant inbox confirms an external payment and allocates a partial amount across weeks',async({page})=>{
  const credentials={login:'browser-qa',password:'local-browser-fixture'};
  const session=await (await page.request.get('/api/session')).json();
  const login=await page.request.post(session.setup?'/api/setup':'/api/login',{data:{...credentials,name:'Test accounts'}});
  expect(login.ok()).toBe(true);
  const url='/api/supervisor-expenses';
  const {id}=await (await page.request.post(url,{data:{
    new_supervisor:{name:'Inbox example',pc_name:'Finance PC',ulb:'South'},
    period_start:'2026-12-01',period_end:'2026-12-10',
    lines:[{date:'2026-12-02',description:'Print shop',amounts:{Xerox:'50'}}]
  }})).json();
  const sheet=async()=> (await page.request.get(url+'/'+id)).json();
  // Other tests leave QRs of their own supervisors in this shared workspace. This test counts QRs, so clear those first.
  for(const old of (await (await page.request.get('/api/qr-inbox')).json()).items)
    expect((await page.request.post('/api/qr-inbox/'+old.id+'/dismiss',{data:{reason:'Left by another test'}})).ok()).toBe(true);
  await page.goto('/#Expenses');
  await page.getByRole('button',{name:'QR payments',exact:true}).click();
  await page.getByRole('button',{name:'All dates',exact:true}).click();
  await page.getByLabel('QR to').fill('2026-02-20');
  await page.getByRole('button',{name:'Next period'}).click();
  await expect(page.getByLabel('QR from')).toHaveValue('2026-02-21');
  await expect(page.getByLabel('QR to')).toHaveValue('2026-02-28');
  await page.getByRole('button',{name:'All dates',exact:true}).click();
  await page.getByRole('button',{name:'+ Upload QR'}).click();
  const form=page.locator('.qri-upload');
  await form.getByText('+ New supervisor').click();
  const dialog=page.getByRole('dialog');
  await dialog.locator('input').first().fill('Inline QR supervisor');
  await dialog.getByPlaceholder('Select or type a new PC').fill('Fixture PC');
  await dialog.getByRole('button',{name:'Save',exact:true}).click();
  await expect(form.locator('[name=supervisor] option:checked')).toContainText('Inline QR supervisor');
  await form.locator('[name=supervisor]').selectOption(String((await sheet()).supervisor));
  await form.locator('[name=date]').fill('2026-12-10');
  await expect(form.locator('[name=category]')).toHaveCount(0);
  const img=await page.evaluate(()=>{
    const c=document.createElement('canvas');c.width=100;c.height=100;
    c.getContext('2d').fillRect(20,20,50,50);
    return c.toDataURL().split(',')[1];
  });
  await form.locator('input[type=file]').setInputFiles({name:'example.png',mimeType:'image/png',buffer:Buffer.from(img,'base64')});
  await form.getByRole('button',{name:'Send QR'}).click();
  await expect(page.getByText(/pending confirmation/)).toBeVisible();
  expect(Number((await sheet()).settlement.payable)).toBe(50);
  await page.getByRole('button',{name:/View QR #/}).click();
  await expect(page.getByRole('dialog').locator('img')).toBeVisible();
  await page.getByRole('dialog').getByRole('button',{name:'Close'}).click();
  await page.getByLabel(/^Reference for QR/).fill('TEST-UTR-30');
  await page.getByLabel(/^Paid for QR/).fill('30');
  page.once('dialog',d=>d.accept());
  await page.getByRole('button',{name:'Confirm selected (1)'}).click();
  await expect(page.getByText(/1 awaiting allocation/)).toContainText('₹30.00 confirmed');
  await page.getByRole('button',{name:'Confirmed 1',exact:true}).click();
  await expect(page.getByText('TEST-UTR-30',{exact:true})).toBeVisible();
  await expect(page.getByRole('button',{name:/Confirm selected/})).toHaveCount(0);
  await expect(page.getByText('All supervisors · 1 confirmed · ₹30.00')).toBeVisible();
  async function pending(date){
    const r=await page.request.post('/api/qr-inbox',{multipart:{
      date,token:'test-inline-'+date,supervisor:String((await sheet()).supervisor),
      file:{name:'blank.png',mimeType:'image/png',buffer:Buffer.from(img,'base64')}
    }});
    expect(r.ok()).toBe(true);
    return (await r.json()).id;
  }
  const direct=await pending('2026-12-08');
  await page.getByRole('button',{name:'Supervisor expenses',exact:true}).click();
  await page.getByRole('button',{name:'All dates',exact:true}).click();
  await page.getByRole('button',{name:'Inbox example',exact:true}).click();
  await page.getByRole('button',{name:'Select QR'}).click();
  await expect(page.getByLabel('Use QR '+direct)).toBeDisabled();
  await page.getByLabel(/^Use QR/).first().check();
  await page.getByRole('button',{name:/^Split QR/}).click();
  await page.getByLabel(/^Allocate QR/).fill('20');
  await page.getByLabel('Actual paid for QR '+direct).fill('5');
  await page.getByLabel('UPI ID or bank for QR '+direct).fill('Test Bank');
  await page.getByLabel('Use QR '+direct).check();
  await page.getByRole('button',{name:'Apply selection'}).click();
  await expect(page.getByLabel('Xerox company QR, line 1')).toHaveValue('25');
  expect((await sheet()).qr_inbox.pending).toBe(1);
  const saved=page.waitForResponse(r=>r.url().endsWith(url+'/'+id)&&r.request().method()==='POST');
  await page.getByRole('button',{name:'Save expense lines'}).click();
  expect((await saved).ok()).toBe(true);
  expect(Number((await sheet()).settlement.payable)).toBe(25);
  expect((await sheet()).qr_inbox.pending).toBe(0);
  const bank=await (await page.request.get('/api/qr-inbox?search=Test%20Bank')).json();
  expect(bank.items[0].id).toBe(direct);
  const atComparison=await pending('2026-12-09');
  const result=await (await page.request.get('/api/qr-inbox?status=unlinked')).json();
  expect(result.items[0].available).toBe(1000);
  // The same supervisor's final Excel can use the remaining balance from another week.
  const xlsx=await (await page.request.get(url+'/'+id+'/xlsx')).body();
  await page.getByRole('button',{name:"Compare with supervisor's sheet"}).click();
  await page.getByLabel('Excel file (.xlsx)').setInputFiles({name:'report.xlsx',mimeType:'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',buffer:xlsx});
  await page.getByRole('button',{name:'Upload and compare'}).click();
  const picker=page.getByLabel('Expense for QR '+result.items[0].id);
  await expect(picker).toBeVisible();
  await picker.selectOption({index:1});
  await expect(page.getByText('Company QR selected ₹10.00')).toBeVisible();
  await page.getByLabel('Actual paid for QR '+atComparison).fill('7');
  await page.getByLabel('Expense for QR '+atComparison).selectOption({index:1});
  await expect(page.getByText('Company QR selected ₹17.00')).toBeVisible();
  await page.getByRole('button',{name:'Save final sheet'}).click();
  await expect(page.getByText('Comparison done.',{exact:false})).toBeVisible();
  expect(Number((await sheet()).settlement.payable)).toBe(8);
  expect((await sheet()).qr_inbox.pending).toBe(0);
  expect((await sheet()).qr_inbox.unallocated).toBe(0);
});

test('linking a pending QR reuses the manual company amount exactly once',async({page})=>{
  const credentials={login:'browser-qa',password:'local-browser-fixture'};
  const session=await (await page.request.get('/api/session')).json();
  expect((await page.request.post(session.setup?'/api/setup':'/api/login',{data:{...credentials,name:'Test accounts'}})).ok()).toBe(true);
  const url='/api/supervisor-expenses';
  const {id}=await (await page.request.post(url,{data:{
    new_supervisor:{name:'Match existing Xerox',pc_name:'Finance PC',ulb:'North'},
    period_start:'2026-12-11',period_end:'2026-12-20',
    lines:[{date:'2026-12-16',amounts:{Xerox:'50'},details:{category_qr:{Xerox:'40'}}}]
  }})).json();
  const sheet=async()=> (await page.request.get(url+'/'+id)).json();
  const before=await sheet();
  expect(Number(before.settlement.payable)).toBe(10);
  await page.goto('/#Expenses');
  const img=await page.evaluate(()=>document.createElement('canvas').toDataURL().split(',')[1]);
  await page.getByRole('button',{name:'All dates',exact:true}).click();
  const open=()=>page.getByRole('button',{name:'Match existing Xerox',exact:true}).click();
  await open();
  const amount=page.getByLabel('Xerox company QR, line 1');
  await amount.fill('50');
  await page.getByRole('dialog').getByRole('button',{name:'Upload bill',exact:true}).click();
  await expect(page.getByText('Save expense lines before uploading a bill.')).toBeVisible();
  const {id:qr}=await (await page.request.post('/api/qr-inbox',{multipart:{
    date:'2026-12-16',token:'pending-for-existing',supervisor:String(before.supervisor),
    file:{name:'example.png',mimeType:'image/png',buffer:Buffer.from(img,'base64')}
  }})).json();
  await expect(amount).toHaveValue('50');
  await page.getByRole('button',{name:'Select QR'}).click();
  const use=page.getByLabel('Use QR '+qr);
  await expect(use).toBeEnabled();
  await amount.fill('40');
  await expect(page.getByLabel(/^Actual paid for QR/)).toHaveCount(0);
  await use.check();
  await expect(page.getByLabel(/^Allocate QR/)).toHaveCount(0);
  await expect(page.getByText('Company QR ₹40.00 · Expense balance ₹10.00')).toBeVisible();
  const apply=page.getByRole('button',{name:'Apply selection'});
  await apply.click();
  await expect(amount).toHaveValue('40');
  await page.getByRole('button',{name:'Edit selection'}).click();
  await expect(use).toBeChecked();
  await use.uncheck();
  await use.check();
  await apply.click();
  const saved=page.waitForResponse(r=>r.url().endsWith(url+'/'+id)&&r.request().method()==='POST');
  await page.getByRole('button',{name:'Save expense lines'}).click();
  expect((await saved).ok()).toBe(true);
  const after=await sheet();
  expect(Number(after.settlement.payable)).toBe(10);
  expect(after.lines[0].qr_recorded).toEqual({Xerox:'40'});
  expect(after.lines[0].qr_links.Xerox).toEqual([{id:qr,amount:'40'}]);
  expect(after.qr_inbox).toEqual({pending:0,unallocated:0});
  await page.reload();
  await page.getByRole('button',{name:'All dates',exact:true}).click();
  await open();
  await expect(amount).toHaveValue('40');
  await page.getByRole('button',{name:'Select QR'}).click();
  await expect(page.getByText(/No QRs remaining/)).toBeVisible();
});
