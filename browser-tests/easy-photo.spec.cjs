const {test,expect}=require('./fixture.cjs');

test('a supervisor who hardly uses a phone sends four photos without typing',async({page})=>{
 const post=async(url,data)=>{const r=await page.request.post(url,{data});expect(r.ok(),await r.text()).toBe(true);return r.json()};
 const session=await (await page.request.get('/api/session')).json();
 await post(session.setup?'/api/setup':'/api/login',{name:'Test accounts',login:'browser-qa',password:'local-browser-fixture'});
 const {id}=await post('/api/supervisor-expenses/supervisors',{name:'Easy Photo QA',pc_name:'Demo PC',ulb:'Example ULB'});
 const {path}=await post('/api/supervisor-links/'+id,{action:'create'});
 const errors=[];page.on('pageerror',e=>errors.push(e.message));
 await page.setViewportSize({width:360,height:640});
 await page.goto(path);
 await expect(page.getByRole('button',{name:'हिंदी'})).toBeVisible();
 // First opening: the language, in Hindi first.
 await page.getByRole('button',{name:'हिंदी'}).click();
 await expect(page.getByText('आपको क्या भेजना है?')).toBeVisible();
 await page.getByRole('button',{name:'English'}).click();
 const fits=async()=>expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(360);
 const photo=n=>page.evaluate(n=>{const c=document.createElement('canvas');c.width=600;c.height=800;const x=c.getContext('2d');x.fillStyle='#fff';x.fillRect(0,0,600,800);x.fillStyle='#000';x.font='40px sans-serif';x.fillText('Sample '+n,60,120+n*30);return c.toDataURL('image/png').split(',')[1]},n);
 const button=name=>page.getByRole('button',{name});
 for(const [n,name] of ['Bill','Shop QR','Wage sheet','Expense sheet'].entries()){
  await fits();
  await page.getByLabel(name+': Take photo').setInputFiles({name:'camera.png',mimeType:'image/png',buffer:Buffer.from(await photo(n),'base64')});
  await expect(page.locator('.easyPhoto')).toBeVisible();
  await fits();
  if(n===1){
   await page.getByLabel(/How much/).fill('250');
   // No internet: nothing is lost, and pressing Send again sends it once.
   await page.context().setOffline(true);
   await page.getByRole('button',{name:'Send',exact:true}).click();
   await expect(page.getByRole('alert')).toContainText('Your photo is still here');
   await page.context().setOffline(false);
  }
  if(n>1)await expect(page.locator('.choices [aria-pressed=true]')).toBeInViewport({ratio:1});
  await page.getByRole('button',{name:'Send',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Sent',exact:true})).toBeVisible({timeout:40000});
  await button('Go to first screen').click();
 }
 await expect(page.locator('.list')).toContainText('With Accounts');
 // Everything reached Accounts, once each.
 const qrs=(await (await page.request.get('/api/qr-inbox?supervisor='+id)).json()).items;
 expect(qrs.length).toBe(1);
 expect(JSON.stringify(qrs)).toContain('250');
 const wages=JSON.stringify(await (await page.request.get('/api/supervisor-submissions/wages')).json());
 expect(wages).toContain('Easy Photo QA');
 const home=await (await page.request.get(path+'/api/home')).json();
 expect([home.bills.length,home.qrs.length,home.forms.length]).toEqual([1,1,2]);
 // The typed pages stay one press away, and the phone remembers the choice.
 await button(/Type on the phone/).click();
 await expect(button(/Add today/)).toBeVisible();
 await page.reload();
 await expect(button(/Add today/)).toBeVisible();
 await button('Send by photo').click();
 await expect(page.getByText('What do you want to send?')).toBeVisible();
 expect(errors).toEqual([]);
});
