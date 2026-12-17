const base=require('@playwright/test');
let bundle;
const test=base.test.extend({
 page:async({page},use)=>{
  if(!process.env.FIELDLEDGER_BROWSER_COVERAGE)return use(page);
  // Serve a source-mapped build in this browser context only.
  bundle??=require('esbuild').buildSync({
   entryPoints:['ui/main.tsx'],bundle:true,define:{'process.env.NODE_ENV':'"production"'},sourcemap:'inline',
   write:false,outfile:'app.js'
  }).outputFiles[0].text;
  await page.route('**/static/app.js',route=>route.fulfill({contentType:'application/javascript',body:bundle}));
  await page.coverage.startJSCoverage({resetOnNavigation:false});
  try{await use(page)}finally{
   const entries=await page.coverage.stopJSCoverage();
   const app=entries.filter(e=>e.url.endsWith('/static/app.js'));
   if(app.length)await require('./coverage.cjs').report().add(app);
  }
 }
});
module.exports={test,expect:base.expect};
