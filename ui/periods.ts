export function wageWeek(){
 const date=new Date();
 date.setDate(date.getDate()-(date.getDay()+6)%7);
 const iso=()=>[date.getFullYear(),String(date.getMonth()+1).padStart(2,'0'),String(date.getDate()).padStart(2,'0')].join('-');
 const monday=iso();
 date.setDate(date.getDate()+6);
 return [monday,iso()];
}

export function expensePeriod(date:string){
 const [year,month,day]=date.split('-').map(Number);
 const last=new Date(year,month,0).getDate();
 const range=day<=10?[1,10]:day<=20?[11,20]:[21,last];
 return range.map(n=>date.slice(0,8)+String(n).padStart(2,'0'));
}
