const {test,expect}=require('./fixture.cjs');
test('find pages and review desktop and phone layouts',async({page})=>{
 const session=await (await page.request.get('/api/session')).json();
 expect((await page.request.post(session.setup?'/api/setup':'/api/login',{data:{name:'Test accounts',login:'browser-qa',password:'local-browser-fixture'}})).ok()).toBeTruthy();
 const errors=[];
 page.on('pageerror',e=>errors.push(e.message));
 await page.goto('/');
 await page.locator('.shell>aside .navmore').click();
 await expect(page.locator('.morepages nav')).toBeVisible();
 await page.locator('.content h1').click();
 await expect(page.locator('.morepages nav')).toHaveCount(0);
 await expect(page.getByRole('button',{name:'Find a page'})).toBeVisible(); // the shortcut works once the signed-in page is ready
 await page.keyboard.press('Control+k');
 const search=page.getByRole('combobox',{name:'Search pages'});
 await search.fill('qr payments');
 await search.press('Enter');
 await expect(page.getByRole('heading',{name:'QR inbox'})).toBeVisible();
 await page.getByRole('button',{name:'Find a page'}).click();
 await search.fill('bank details');
 await search.press('Enter');
 await expect(page.locator('.content>.tabs button.active')).toHaveText('Bank details');
 const overflow=[];
 for(const width of [1280,390]){
  await page.setViewportSize({width,height:820});
  for(const title of ['Home','Expenses','Wages','Scanify counts','Advances','Checking','Approvals','Payments','Reports','Who did what']){
   if(width<800)await page.getByRole('button',{name:'Open navigation'}).click();
   const item=page.locator('.shell>aside nav button').filter({hasText:title}).first();
   if(!await item.count())await page.locator('.shell>aside .navmore').click();
   await item.click();
   await expect(page.locator('.top .crumb b')).toHaveText(title);
   await expect(page.locator('.content').getByText(/^Loading…$/).first()).toBeHidden();
   await expect(page.locator('.shell>aside')).not.toHaveClass(/shown/);
   if(width<800)await expect.poll(()=>page.locator('.shell>aside').evaluate(el=>el.getBoundingClientRect().right)).toBeLessThanOrEqual(1);
   if(title==='Wages'){
    const fe=page.getByRole('button',{name:'FE wages',exact:true});
    await expect(fe).toBeInViewport({ratio:1});
    await fe.click();
    await expect(page.getByRole('button',{name:'New FE wage sheet'})).toBeVisible();
   }
   const extra=await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth);
   if(extra>1)overflow.push([title,width,extra]);
   if(process.env.LAYOUT_PREVIEW)await page.screenshot({path:'outputs/check-'+width+'-'+title+'.png'});
  }
 }
 await page.setViewportSize({width:1280,height:820});
 await page.locator('aside nav button').filter({hasText:'Expenses'}).first().click();
 await page.getByRole('button',{name:'Bill photos',exact:true}).click();
 await expect(page.getByRole('heading',{name:'Photos to check'})).toBeVisible();
 await expect(page.getByRole('button',{name:'Enter bill'})).toHaveCount(0);
 await page.getByRole('button',{name:'Other claims',exact:true}).click();
 await expect(page.locator('.registerFilter').first()).toBeVisible();
 await page.locator('aside nav button').filter({hasText:'Reports'}).first().click();
 await page.getByRole('button',{name:'Period register',exact:true}).click();
 await expect(page.getByRole('heading',{name:/period wage register/i})).toBeVisible();
 const sample={period_from:'2026-12-11',period_to:'2026-12-17',total:'500',wage_type:'Regular wages'};
 await page.route('**/api/wage-comparisons?status=',route=>route.fulfill({json:[
  {...sample,id:701,ulb:'Sample North',status:'Approved'},
  {...sample,id:702,ulb:'Sample South',status:'Approved'},
  {...sample,id:703,ulb:'Sample East',status:'Submitted'}
 ]}));
 await page.route('**/api/wage-payments/status',route=>route.fulfill({json:{
  701:{paid_amount:'300',state:'Part paid'},702:{paid_amount:'500',state:'Paid'}
 }}));
 await page.locator('aside nav button').filter({hasText:'Payments'}).first().click();
 const status=page.getByLabel('Sheet payment status');
 await status.selectOption('Part paid');
 await expect(page.getByRole('row').filter({hasText:'Sample North'})).toContainText('₹200');
 await expect(page.getByRole('row').filter({hasText:'Sample South'})).toHaveCount(0);
 await status.selectOption('Paid');
 await expect(page.getByRole('row').filter({hasText:'Sample South'})).toBeVisible();
 await page.locator('aside nav button').filter({hasText:'Approvals'}).first().click();
 const queue=page.locator('section').filter({has:page.getByRole('heading',{name:'Sheets awaiting approval'})}).last();
 await expect(queue.getByRole('row').filter({hasText:'Sample East'})).toBeVisible();
 expect(errors).toEqual([]);
 expect(overflow).toEqual([]);
});
