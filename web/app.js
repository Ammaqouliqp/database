"use strict";

const $ = id => document.getElementById(id);
const roles = {passenger:"مسافر",driver:"راننده"};
const states = {requested:"در انتظار راننده",accepted:"راننده پذیرفت",in_progress:"در حال سفر",completed:"پایان‌یافته",cancelled:"لغوشده"};
const kinds = {demo_credit:"اعتبار اولیه",reserve:"رزرو کرایه",refund:"بازگشت کرایه",payout:"درآمد سفر"};
const activeStates = new Set(["requested","accepted","in_progress"]);
const sessions = {passenger:null,driver:null};
let role="passenger", page="home", busy=false, loading=false, epoch=0, quote=null, snapshot=null;
const number = new Intl.NumberFormat("fa-IR",{maximumFractionDigits:2});
const fmt = value => number.format(value);
const money = value => fmt(value)+" ریال";
const date = value => new Date(value).toLocaleString("fa-IR",{dateStyle:"medium",timeStyle:"short"});
const session = () => sessions[role];

function node(tag,cls,text){
  const el=document.createElement(tag);
  if(cls) el.className=cls;
  if(text!==undefined) el.textContent=text;
  return el;
}
function button(text,cls,fn){
  const el=node("button",cls,text);el.type="button";el.addEventListener("click",fn);return el;
}
function notice(text="",error=false){
  $("notice").textContent=text;$("notice").hidden=!text;$("notice").classList.toggle("error",error);
}
const messages = {
  "Invalid credentials.":"توکن ورود معتبر نیست.",
  "Insufficient wallet funds.":"اعتبار کیف پول برای این سفر کافی نیست.",
  "Passenger already has an active ride.":"شما یک سفر فعال دارید.",
  "Driver already has an active ride.":"ابتدا سفر فعلی را به پایان برسان.",
  "Ride is no longer available.":"این سفر دیگر قابل پذیرش نیست.",
  "Invalid ride state transition.":"وضعیت سفر تغییر کرده است. دوباره بررسی کن.",
  "Ride cannot be cancelled in this state.":"امکان لغو در این مرحله وجود ندارد.",
  "Ride not found.":"سفر در دسترس نیست."
};
async function api(path,token,method="GET",body){
  const headers={Accept:"application/json"};
  if(token) headers.Authorization="Bearer "+token;
  if(body!==undefined) headers["Content-Type"]="application/json";
  let res;
  try{
    res=await fetch(path,{method,headers,cache:"no-store",body:body===undefined?undefined:JSON.stringify(body),signal:AbortSignal.timeout(15000)});
  }catch(error){throw new Error("ارتباط با سرور برقرار نشد؛ دوباره تلاش کن.");}
  let data;
  try{data=await res.json();}catch{throw new Error("پاسخ سرور قابل خواندن نیست.");}
  if(!res.ok){
    const detail=typeof data.detail==="string"?data.detail:"";
    const error=new Error(messages[detail]||({401:"توکن ورود معتبر نیست.",403:"اجازه این عملیات را نداری.",422:"اطلاعات واردشده معتبر نیست.",409:"وضعیت تغییر کرده است؛ دوباره بررسی کن."}[res.status]||"درخواست انجام نشد. دوباره تلاش کن."));
    error.status=res.status;throw error;
  }
  return data;
}
function lock(value){
  busy=value;
  document.querySelectorAll("button[data-role], #logout, #login-form button, #quote-button, #request-button, #refresh, .action").forEach(el=>el.disabled=value);
  if(!value) updateQuote();
}
function invalidateQuote(){
  quote=null;$("quote-box").hidden=true;$("quote-button").hidden=false;$("request-button").hidden=true;
}
function updateQuote(){
  if(!quote) return;
  const balance=snapshot?.wallet.balance;
  $("quote-balance").textContent=balance===undefined?"—":money(balance);
  $("request-button").disabled=busy||balance===undefined||balance<quote.fare;
}
function switchRole(next){
  if(busy||!roles[next]||next===role)return;
  role=next;epoch++;loading=false;snapshot=null;invalidateQuote();$("token").value="";
  notice();showSession();
}
function showSession(){
  const signed=Boolean(session());
  document.querySelectorAll("[data-role]").forEach(el=>el.setAttribute("aria-pressed",String(el.dataset.role===role)));
  $("login-title").textContent="ورود "+roles[role];
  $("login").hidden=signed;$("app").hidden=!signed;$("nav").hidden=!signed;$("refresh").hidden=!signed;
  $("greeting").textContent=role==="passenger"?"مسیر بعدی تو کجاست؟":"آماده حرکت هستی؟";
  $("subtitle").textContent=role==="passenger"?"سفر شهری را از درخواست تا رسیدن تجربه کن.":"سفرهای موجود را ببین و سفر فعال را مدیریت کن.";
  $("hero-title").textContent=role==="passenger"?"یک قدم تا حرکت":"آماده سفر بعدی";
  $("hero-subtitle").textContent=role==="passenger"?"مبدأ و مقصدت را مشخص کن.":"درخواست‌های جدید را بررسی کن.";
  if(signed){
    $("account-name").textContent=session().user.display_name+" · "+roles[role];
    clearData();showPage("home");refresh(true);
  }
}
function clearData(){
  ["active-panel","request-panel","offers-panel"].forEach(id=>$(id).hidden=true);
  ["quick-balance","wallet-balance"].forEach(id=>$(id).textContent="—");
  ["active-content","offers","trips-list","wallet-list"].forEach(id=>$(id).replaceChildren());
}
function showPage(next){
  if(!["home","trips","wallet"].includes(next))return;
  page=next;
  document.querySelectorAll(".page").forEach(el=>el.hidden=el.id!==page);
  document.querySelectorAll("#nav [data-page]").forEach(el=>{if(el.dataset.page===page)el.setAttribute("aria-current","page");else el.removeAttribute("aria-current");});
  window.scrollTo({top:0,behavior:"instant"});
}
function expire(){
  sessions[role]=null;epoch++;loading=false;snapshot=null;invalidateQuote();showSession();notice("جلسه معتبر نیست؛ دوباره وارد شو.",true);
}
async function refresh(report=false){
  if(!session()||loading)return;
  const currentEpoch=epoch,token=session().token, currentRole=role;
  loading=true;
  try{
    const [rides,wallet,offers]=await Promise.all([api("/rides",token),api("/wallet",token),currentRole==="driver"?api("/rides/available",token):Promise.resolve([])]);
    if(currentEpoch!==epoch)return;
    const updated={rides,wallet,offers};
    if(JSON.stringify(snapshot)!==JSON.stringify(updated)){snapshot=updated;render();}
    if(report)notice("اطلاعات به‌روز شد.");
  }catch(error){
    if(currentEpoch!==epoch)return;
    if(error.status===401)expire();else if(report||!snapshot)notice(error.message,true);
  }finally{if(currentEpoch===epoch)loading=false;}
}
async function login(event){
  event.preventDefault();if(busy)return;
  const token=$("token").value.trim();
  if(!token){notice("توکن را وارد کن.",true);return;}
  lock(true);notice();
  try{
    const user=await api("/me",token);
    if(user.role!==role)throw new Error("این توکن متعلق به نقش "+roles[user.role]+" است. نقش درست را انتخاب کن.");
    sessions[role]={token,user};$("token").value="";epoch++;snapshot=null;showSession();
  }catch(error){notice(error.message,true);}
  finally{lock(false);}
}
function render(){
  const {rides,wallet,offers}=snapshot;
  const active=rides.find(r=>activeStates.has(r.status));
  $("active-panel").hidden=!active;$("active-content").replaceChildren();
  if(active)$("active-content").append(rideCard(active,true));
  $("request-panel").hidden=role!=="passenger"||Boolean(active);
  $("offers-panel").hidden=role!=="driver"||Boolean(active);
  if(active)invalidateQuote();
  $("offers").replaceChildren();
  if(!offers.length)$("offers").append(node("p","empty","فعلاً سفری برای پذیرش وجود ندارد."));
  else for(const offer of offers){
    const card=node("article","offer"),head=node("div","offer-head");
    head.append(node("strong","","سفر #"+fmt(offer.id)),node("b","",money(offer.fare)));
    card.append(head,node("p","",fmt(offer.distance_m/1000)+" کیلومتر · "+date(offer.created_at)),button("پذیرش سفر","primary action",()=>action(offer.id,"accept")));
    $("offers").append(card);
  }
  $("trips-list").replaceChildren();
  if(!rides.length)$("trips-list").append(node("p","empty","هنوز سفری ثبت نشده است."));
  else rides.forEach(ride=>$("trips-list").append(rideCard(ride,false)));
  $("quick-balance").textContent=fmt(wallet.balance);$("wallet-balance").textContent=fmt(wallet.balance);
  $("wallet-list").replaceChildren();
  if(!wallet.entries.length)$("wallet-list").append(node("p","empty","هنوز تراکنشی ثبت نشده است."));
  for(const entry of wallet.entries){
    const row=node("div","ledger-row"),desc=node("div");
    desc.append(node("strong","",kinds[entry.kind]||entry.kind),node("small","",date(entry.created_at)+(entry.ride_id?" · سفر "+fmt(entry.ride_id):"")));
    row.append(desc,node("b",entry.amount>0?"positive":"negative",(entry.amount>0?"+":"−")+money(Math.abs(entry.amount))));$("wallet-list").append(row);
  }
  if(busy)lock(true);else updateQuote();
}
function rideCard(ride,isActive){
  const card=node("article","ride-card"),head=node("div","card-head");
  head.append(node("span","ride-id","سفر #"+fmt(ride.id)),node("span","status-chip "+ride.status,states[ride.status]||ride.status));card.append(head);
  const route=node("div","route-summary");
  route.append(node("small","","مبدأ"),node("strong","",ride.pickup),node("small","","مقصد"),node("strong","",ride.destination));card.append(route);
  const meta=node("div","ride-meta");meta.append(node("span","",fmt(ride.distance_m/1000)+" کیلومتر"),node("b","",money(ride.fare)));card.append(meta);
  if(isActive){
    const timeline=node("div","timeline"),order=["requested","accepted","in_progress","completed"];
    const captions=["درخواست","پذیرش","حرکت","پایان"];
    order.forEach((s,i)=>{const item=node("div",i<=order.indexOf(ride.status)?"done":"");item.append(node("i"),node("span","",captions[i]));timeline.append(item);});card.append(timeline);
    if(role==="passenger"&&["requested","accepted"].includes(ride.status))card.append(button("لغو سفر","danger action",()=>action(ride.id,"cancel")));
    if(role==="driver"&&ride.status==="accepted")card.append(button("شروع سفر","primary action",()=>action(ride.id,"start")));
    if(role==="driver"&&ride.status==="in_progress")card.append(button("پایان سفر و تسویه","primary action",()=>action(ride.id,"complete")));
  }else{
    card.append(node("small","ride-id",date(ride.created_at)));
    const details=node("div","events");details.hidden=true;
    const btn=button("جزئیات وضعیت","text-button",async()=>{
      if(!details.hidden){details.hidden=true;return;}
      const token=session()?.token, currentEpoch=epoch;if(!token)return;
      btn.disabled=true;
      try{
        const events=await api("/rides/"+ride.id+"/events",token);
        if(currentEpoch!==epoch)return;
        details.replaceChildren();
        events.forEach(event=>{const row=node("div","event-row");row.append(node("span","",states[event.status]),node("small","",date(event.created_at)));details.append(row);});
        details.hidden=false;
      }catch(error){if(currentEpoch===epoch)notice(error.message,true);}
      finally{btn.disabled=false;}
    });card.append(btn,details);
  }
  return card;
}
function readForm(){
  const pickup=$("pickup").value.trim(),destination=$("destination").value.trim(),distance_m=Math.round(Number($("distance").value)*1000);
  if(!pickup||!destination||pickup.toLowerCase()===destination.toLowerCase())throw new Error("مبدأ و مقصد متفاوت وارد کن.");
  if(!Number.isInteger(distance_m)||distance_m<100||distance_m>200000)throw new Error("مسافت باید بین ۰٫۱ تا ۲۰۰ کیلومتر باشد.");
  return {pickup,destination,distance_m};
}
async function getQuote(event){
  event.preventDefault();if(busy||!session())return;
  let form;try{form=readForm();}catch(error){notice(error.message,true);return;}
  lock(true);notice();
  try{
    const result=await api("/fare?distance_m="+form.distance_m,session().token);
    if(JSON.stringify(readForm())!==JSON.stringify(form))return;
    quote={form,fare:result.fare};$("quote-value").textContent=fmt(result.fare);$("quote-box").hidden=false;$("quote-button").hidden=true;$("request-button").hidden=false;
    if(snapshot&&snapshot.wallet.balance<quote.fare)notice("اعتبار کیف پول کافی نیست.",true);
  }catch(error){notice(error.message,true);}
  finally{lock(false);}
}
function confirm(title,text,yes){
  const dialog=$("confirm-dialog");
  $("confirm-title").textContent=title;$("confirm-text").textContent=text;$("confirm-yes").textContent=yes;
  if(typeof dialog.showModal!=="function")return Promise.resolve(window.confirm(text));
  dialog.returnValue="no";
  return new Promise(resolve=>{dialog.addEventListener("close",()=>resolve(dialog.returnValue==="yes"),{once:true});dialog.showModal();});
}
async function mutate(path,body,success){
  if(busy||!session())return;
  lock(true);notice();epoch++;loading=false;
  try{
    await api(path,session().token,"POST",body);
    invalidateQuote();
    await refresh(false);notice(success);
  }catch(error){
    if(error.status===401){expire();return;}
    await refresh(false);notice(error.message,true);
  }finally{lock(false);}
}
async function requestRide(){
  if(busy||!quote||!session())return;
  const current=quote;
  if(!await confirm("تأیید سفر","مبلغ "+money(current.fare)+" از اعتبار آزمایشی شما رزرو می‌شود.","درخواست خودرو"))return;
  if(quote!==current)return;
  await mutate("/rides",current.form,"درخواست سفر ثبت شد.");
}
async function action(id,kind){
  if(busy)return;
  if(kind==="cancel"&&!await confirm("لغو سفر","سفر لغو می‌شود و کرایه به کیف پول آزمایشی برمی‌گردد.","لغو سفر"))return;
  if(kind==="complete"&&!await confirm("پایان سفر","سفر به پایان می‌رسد و کرایه آزمایشی به راننده پرداخت می‌شود.","پایان و تسویه"))return;
  await mutate("/rides/"+id+"/"+kind,undefined,{accept:"سفر پذیرفته شد.",start:"سفر شروع شد.",complete:"سفر پایان یافت و تسویه شد.",cancel:"سفر لغو شد."}[kind]);
}
document.querySelectorAll("[data-role]").forEach(el=>el.addEventListener("click",()=>switchRole(el.dataset.role)));
document.querySelectorAll("[data-page]").forEach(el=>el.addEventListener("click",()=>showPage(el.dataset.page)));
$("login-form").addEventListener("submit",login);
$("ride-form").addEventListener("submit",getQuote);
$("ride-form").addEventListener("input",invalidateQuote);
$("request-button").addEventListener("click",requestRide);
$("refresh").addEventListener("click",()=>refresh(true));
$("logout").addEventListener("click",()=>{if(busy)return;sessions[role]=null;epoch++;loading=false;snapshot=null;invalidateQuote();clearData();notice();showSession();});
setInterval(()=>{if(!busy&&!document.hidden)refresh(false);},5000);
document.addEventListener("visibilitychange",()=>{if(!document.hidden&&!busy)refresh(false);});
showSession();
