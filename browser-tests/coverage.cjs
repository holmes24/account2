const {CoverageReport}=require('monocart-coverage-reports');
function report(){
 return new CoverageReport({
  name:'FieldLedger browser coverage',
  outputDir:'outputs/quality/browser',
  reports:['v8','lcovonly'],
  sourceFilter:path=>/(^|\/)ui\/.*\.tsx?$/.test(path),
  sourcePath:path=>path.replace(/^.*?\bui\//,'ui/')
 });
}
module.exports=async function setup(){
 const coverage=report();
 coverage.cleanCache();
 return async()=>{
  await coverage.generate();
  // Sonar runs on Linux, even when the browser tests run on Windows.
  const fs=require('node:fs');
  const lcov='outputs/quality/browser/lcov.info';
  const data=fs.readFileSync(lcov,'utf8').replace(/^SF:.*$/gm,line=>line.replaceAll('\\','/'));
  if(!data.includes('SF:ui/main.tsx'))throw new Error('No FieldLedger source coverage collected');
  fs.writeFileSync(lcov,data);
 };
};
module.exports.report=report;
