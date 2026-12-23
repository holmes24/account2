const {test,expect}=require('./fixture.cjs');
const START='2026-08-03',NEXT='2026-08-10';
test('weekly fooding list: prepare, coordinator, approve, pay, then last week’s leave comes off the next list',async({page})=>{
 const errors=[];page.on('pageerror',e=>errors.push(e.message));
 const session=await (await page.request.get('/api/session')).json();
 expect((await page.request.post(session.setup?'/api/setup':'/api/login',{data:{name:'Test accounts',login:'browser-qa',password:'local-browser-fixture'}})).ok()).toBeTruthy();
 expect((await page.request.post('/api/records/people',{data:{name:'Fooding Coordinator',role:'PCS'}})).ok()).toBeTruthy();
 await page.goto('/');
 const goTo=async name=>{await page.getByRole('button',{name:'Find a page'}).click();const q=page.getByRole('combobox',{name:'Search pages'});await q.fill(name);await q.press('Enter')};
 const box=page.getByRole('dialog');
 const week=async d=>{await page.getByLabel('Week of',{exact:true}).fill(d);await expect(page.getByText(d.split('-').reverse().join('/')+' to')).toBeVisible()};
 const act=async(names,button,note)=>{for(const n of names)await page.getByLabel('Select '+n).check();await page.getByRole('button',{name:button}).click();if(String(button).includes('Send'))await box.getByRole('checkbox').check();if(note)await box.locator('textarea').fill(note);await box.getByRole('button',{name:'Save',exact:true}).click();await expect(box).toHaveCount(0)};

 await goTo('fooding staff');
 for(const [name,dinner] of [['Fooding One','100'],['Fooding Two','80']]){
  await page.getByRole('button',{name:'Add fooding staff'}).click();
  await box.getByLabel('Name of new person').fill(name);
  await box.getByLabel('ULB / place').fill('Sample Town');
  await box.getByLabel('Coordinator').selectOption({label:'Fooding Coordinator'});
  await box.getByLabel('Breakfast rate').fill('50');await box.getByLabel('Lunch rate').fill('100');await box.getByLabel('Dinner rate').fill(dinner);
  await box.getByRole('button',{name:'Save',exact:true}).click();
  await expect(page.getByText(name+' saved.')).toBeVisible();
 }

 await goTo('weekly list');
 await week(START);
 await page.getByRole('button',{name:/Add 2 staff members to this week/}).click();
 const one=page.getByRole('row',{name:/Select Fooding One/}),two=page.getByRole('row',{name:/Select Fooding Two/});
 await expect(one).toContainText('₹1,750');await expect(two).toContainText('₹1,610');
 // One day less for the second person.
 await page.getByRole('button',{name:'Fooding Two',exact:true}).click();
 for(const m of ['Breakfast','Lunch','Dinner'])await box.getByLabel(m+' 2026-08-09').uncheck();
 await box.getByRole('button',{name:'Save changes'}).click();
 await expect(two).toContainText('₹1,380');

 await act(['Fooding One','Fooding Two'],/^Send to coordinator/);
 await act(['Fooding One'],/^Coordinator approves/,'WhatsApp, 3 Aug');
 await act(['Fooding Two'],/^Coordinator holds/,'On leave, will confirm');
 await expect(two).toContainText('Held by coordinator');
 await act(['Fooding Two'],/^Coordinator releases hold/,'Joined back');
 // The same week waits on Approvals, and after approval on Payments; both open the right week.
 await goTo('Approvals');
 await expect(page.getByRole('row',{name:/Weekly fooding list 2 staff/})).toContainText('₹3,130');
 await page.getByRole('row',{name:/Weekly fooding list 2 staff/}).click();
 await expect(page.getByText('03/08/2026 to')).toBeVisible();
 await act(['Fooding One','Fooding Two'],/^Approve for payment/);
 await expect(one).toContainText('Accounts to pay');
 await goTo('Payments');
 await expect(page.getByRole('row',{name:/Weekly fooding 2 staff to pay/})).toContainText('₹3,130');
 await page.getByRole('row',{name:/Weekly fooding 2 staff to pay/}).click();
 await expect(page.getByText('03/08/2026 to')).toBeVisible();
 await act(['Fooding Two'],/^Cancel \(not to pay\)/,'Left the work');
 await expect(two).toContainText('Cancelled');

 await page.getByLabel('Select Fooding One').check();
 await page.getByRole('button',{name:'Record payment (1)'}).click();
 await expect(box.getByText('No bank account: Fooding One')).toBeVisible();
 await box.getByLabel('Paid by').selectOption('UPI');
 await box.getByLabel('Reference for Fooding One').fill('FOODUPI0001');
 await box.getByRole('button',{name:'Save payment'}).click();
 await expect(one).toContainText('FOODUPI0001');

 // Leave in the paid week comes off the next list by itself.
 await page.getByRole('button',{name:'Fooding One',exact:true}).click();
 await box.getByRole('button',{name:'Full day'}).nth(1).click();
 await box.getByLabel(/Who confirmed the leave/).fill('Attendance sheet');
 await box.getByRole('button',{name:'Save leave (₹250)'}).click();
 await expect(one).toContainText('Leave recorded: ₹250');
 const [file]=await Promise.all([page.waitForEvent('download'),page.getByRole('button',{name:'Download list for signing'}).click()]);
 const path=await file.path();
 await week(NEXT);
 await page.getByRole('button',{name:/Add 2 staff members/}).click();
 await expect(one).toContainText('Leave 04/08/2026');await expect(one).toContainText('₹1,500');

 // The list in the office format can be read back; people already on the week are not added twice.
 await page.getByRole('button',{name:/Upload fooding list/}).click();
 await box.getByLabel('Fooding list (.xlsx)').setInputFiles({name:'fooding.xlsx',mimeType:'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',buffer:require('fs').readFileSync(path)});
 await expect(box.getByText(/Already on this week/).first()).toBeVisible();
 await box.getByLabel('Close',{exact:true}).first().click();
 expect(errors).toEqual([]);
});
