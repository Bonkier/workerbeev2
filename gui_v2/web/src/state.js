/* what the page knows, and everything a click or a key can do to it */
const $=(s,r=document)=>r.querySelector(s),$$=(s,r=document)=>[...r.querySelectorAll(s)];
const esc=s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const clone=o=>JSON.parse(JSON.stringify(o)),F5=[1,2,3,4,5],ROM={1:'I',2:'II',3:'III',4:'IV',5:'V',6:'EX'};
const pk=k=>D.packs[k]||k,mmss=s=>Math.floor(s/60)+':'+String(s%60).padStart(2,'0');
const plural=(n,w)=>n+' '+w+(n===1?'':'s'),AND=' and\u00a0',words=l=>l.length<2?l.join(''):l.slice(0,-1).join(', ')+AND+l.at(-1);
/* pictures as object URLs: short to write, decoded once */
const URLS={};
const src=(kind,key)=>{const d=ART[kind]&&(key==null?ART[kind]:ART[kind][key]);if(!d)return '';const id=kind+'/'+key;if(!URLS[id]){const[h,b]=d.split(','),t=atob(b),u=new Uint8Array(t.length);for(let i=0;i<t.length;i++)u[i]=t.charCodeAt(i);URLS[id]=URL.createObjectURL(new Blob([u],{type:h.slice(5,h.indexOf(';'))}))}return URLS[id]};
const MODES=D.modes.map(m=>m[0]),LABEL=Object.fromEntries(D.modes),ORDERED=['buy','fuse','enhance1','enhance2'],EXCL=[['keep_sell','sell'],['enhance1','enhance2']];
const SIN=D.sinners.map(s=>s[0]),EMB=Object.fromEntries(D.sinners),SWAPS=['1>3','2>3','1>2'];
const INFO={};for(const s of[D.hunt,D.shelf])for(const k in s)for(const t in s[k])for(const g of s[k][t])INFO[g]={k,t:+t};
const noTags=()=>Object.fromEntries(MODES.map(k=>[k,[]]));
/* the custom runs: their sinner, what they are, and the keyword they pick gifts for */
const RUNS=Object.fromEntries(D.runs_scripted.map(([n,e,m,k])=>[n.replace(' [Ryoshu]',''),{e,m,k}])),sheetOf=r=>Object.values(D.sheets).find(s=>s.run===r);
const freshSwap=()=>({on:false,order:[...SWAPS],n:{'1>3':0,'2>3':0,'1>2':0}});
function settings(){return{sec:0,checked:0,monitor:0,jolly:false,legacy:false,theme:'WorkerBee Yellow',accent:'#FFD23F',bg:'#161412',text:'#FFF6D8',font:'WorkerBee Pixel',ownfont:'',scale:0,tabs:'Top',slim:false,lang:'Auto',
 team:'Burn',types:Object.fromEntries(D.aff.map(a=>[a,{order:[...SIN],exclude:SIN.slice(0,7)}])),
 run:'SAIKAI',teams:Object.fromEntries(Object.keys(RUNS).map(r=>[r,{order:[],exclude:r==='SAIKAI'?[]:[...sheetOf(r).exclude],kw:D.aff.includes(sheetOf(r).kw)?RUNS[r].k:sheetOf(r).kw,s3:false,heal:r==='Hollow'?'Yi Sang':sheetOf(r).heal}])),
 profile:'Safe',pauses:true,speed:100,dxgi:true,background:false,skip_ego:false,good_pc:false,debug:false,gray:false,autolc:true,online:true,anim:true,
 hud:true,vision:false,path:false,hudbg:85,keys:{md:'Ctrl+Q',exp:'Ctrl+E',thread:'Ctrl+R',schema:'',pause:'F9',stop:'F2'},
 discord:false,every:15,status:'Disabled',audio:true,vol:70,update:true,quiet:false}}
function mirror(){return{plate:'Custom',applied:null,hf:1,custom:false,script:'SAIKAI [Ryoshu]',
 beh:Object.fromEntries(D.behaviour.flatMap(g=>g[1].map(r=>[r[0],r[2]]))),buy:Object.fromEntries(D.buying.map(r=>[r[0],r[2]])),
 steps:Object.fromEntries(D.steps.map(r=>[r[0],r[1]])),fsteps:{1:{},2:{},3:{},4:{},5:{}},swapF:{1:true,2:true,3:true,4:true,5:true},forfeit:{},
 order:[...D.order],packs:{0:{},...Object.fromEntries(F5.map(f=>[f,avoids(f,1)]))},search:{1:{},2:{},3:{},4:{},5:{}},tags:clone(D.tags),ftags:{1:noTags(),2:noTags(),3:noTags(),4:noTags(),5:noTags()},
 sw:Object.fromEntries(SIN.map(n=>[n,freshSwap()])),swapSinner:'Yi Sang',teams:D.teams.map(t=>({...t,as:''})),
 grace:{...D.grace0},cards:D.cards.map(c=>c[0]),starter:null,hunt:[]}}
function fresh(){return{view:'dashboard',floor:0,sec:'packs',runs:1,loop:false,...mirror(),
 mode:null,tagKw:'Rupture',huntKw:'Burn',run:0,srun:0,open:{},in:{},configs:[],running:false,
 lux:{mode:'EXP',EXP:{runs:1,at:6,team:'Slash',name:''},Thread:{runs:1,at:40,team:'Slash',name:''}},schema:{runs:1,loop:false,week:true,until:'',upto:5,retries:2,route:'Normal'},queue:[],task:{type:'Mirror Dungeon',runs:1,skip:false,wait:300,cfg:''},
 help:0,level:'DEBUG',cleared:false,set:settings()}}
let S=fresh();
/* reading it */
const isHard=f=>f>=S.hf,hardTxt=()=>S.hf===1?'Hard throughout':S.hf>5?'Normal throughout':'Hard from floor '+S.hf;
const code=h=>h===1?'5H':h>5?'5N':`${h-1}N${6-h}H`;
/* picks count in their order. A floor's own ones replace those of All floors; without any it takes those */
const those=(f,s)=>Object.keys(S.packs[f]).filter(k=>S.packs[f][k]===s);
const picksOf=(f=S.floor)=>{const l=those(f,'priority');return l.length||!f?l:those(0,'priority').filter(k=>!S.packs[f][k]&&poolAt(f,S.hf).includes(k))};
const packState=(k,f=S.floor)=>S.packs[f][k]||(f&&(S.packs[0][k]==='avoid'?'avoid':picksOf(f).includes(k)&&'priority'))||null;
const lent=(k,f=S.floor)=>!!f&&!S.packs[f][k]&&!!packState(k,f);
function putPick(k,to,f=S.floor){const l=picksOf(f).filter(x=>x!==k);l.splice(clamp(to,0,l.length),0,k);S.packs[f]={...Object.fromEntries(l.map(x=>[x,'priority'])),...Object.fromEntries(those(f,'avoid').filter(x=>x!==k).map(x=>[x,'avoid']))};dirty()}
const plainPacks=f=>f?avoids(f,S.hf):{},packsSet=(f=S.floor)=>{const a=S.packs[f],b=plainPacks(f);return Object.keys(a).length!==Object.keys(b).length||Object.keys(a).some(k=>a[k]!==b[k])};
/* a floor lists the packs of its own difficulty and leaves that difficulty's bad ones alone */
function poolAt(f,h){return (h<=f?D.pool:D.npool)[f]}
const pool=(f=S.floor)=>f?poolAt(f,S.hf):[...new Set(F5.flatMap(f=>poolAt(f,S.hf)))];
function avoids(f,h){return Object.fromEntries(poolAt(f,h).filter(k=>(h<=f?D.hban:D.ban).includes(k)).map(k=>[k,'avoid']))}
function flip(h){const was=S.hf;S.hf=h;F5.forEach(f=>{if((was<=f)===(h<=f))return;const l=poolAt(f,h);S.packs[f]={...avoids(f,h),...Object.fromEntries(Object.entries(S.packs[f]).filter(([k])=>l.includes(k)))}})}
const tagsOf=(f=S.floor)=>f?S.ftags[f]:S.tags;
const marks=(g,f=S.floor)=>MODES.map(k=>[k,tagsOf(f)[k].indexOf(g)+1]).filter(x=>x[1]);
const configured=()=>new Set(MODES.flatMap(k=>tagsOf()[k])).size;
/* what the shops of a run do until its list is changed */
const ordef=()=>[...(S.custom&&D.orders[S.script]||D.order)];
const swapFloors=()=>{const l=F5.filter(f=>S.swapF[f]);return l.length===5?'Skills will be swapped on every shop.':l.length?`Skills will be swapped on floor${l.length>1?'s':''} ${words(l)}.`:'No skills will be swapped.'};
const graceCost=g=>g.c*(S.grace[g.k]||0),starlight=()=>D.graces.reduce((n,g)=>n+graceCost(g),0);
const starters=()=>{if(!S.starter)return[];const l=Object.values(D.starters).find(l=>l.includes(S.starter)),r=[l.indexOf(S.starter)];if(S.grace['Star Shower'])r.push([0,1].find(i=>!r.includes(i)));if(S.grace['Perfected Possibility'])r.push([2,0,1].find(i=>!r.includes(i)));return r.map(i=>l[i])};
const runName=Object.fromEntries(D.presets.map(p=>[p.key,p.name]));
/* a team of the rotation goes by its first keyword in the game, unless it has a name of its own there */
const KEYS=D.aff.slice(0,10),called=t=>t.as||t.kw.find(k=>KEYS.includes(k))||'';
const ownName=p=>p==='team'?called({kw:S.open.team.kw}):p.startsWith('lux')?S.lux[p.split('.')[1]].team:'';
/* a config holds everything that is set, the look of the window aside */
const held=()=>clone({...Object.fromEntries([...Object.keys(mirror()),'runs','loop'].map(k=>[k,S[k]])),own:{teams:S.set.teams,run:S.set.run,speed:S.set.speed,profile:S.set.profile}});
const put=m=>{const{own,...r}=clone(m);Object.assign(S,r);Object.assign(S.set,own)};
/* looks at a config through the pages' own eyes, then puts back what was there */
const as=(m,f)=>{const was=held();put(m);const r=f();put(was);return r};
const config=n=>{const r=scripted(),t=S.teams.map(t=>t.name);return{n,m:held(),k:r?[S.set.teams[r].kw,RUNS[r].k].find(k=>D.aff.includes(k)):S.teams.length?S.teams[0].kw[0]:'',t:`${r?`${r} run, ${S.set.teams[r].kw} team`:t.length?words(t)+(t.length>1?' teams':' team'):'no team'}, ${code(S.hf)}, ${S.loop?'looped':plural(S.runs,'run')}`}};
let SEE='';
function dirty(){S.plate='Custom';S.applied=null}
function getPath(p){return p.split('.').reduce((o,k)=>o&&o[k],S)}
function setPath(p,v){const a=p.split('.');let o=S;a.slice(0,-1).forEach(k=>o=o[k]);o[a.at(-1)]=v}
const OWN=/^(runs|loop|set|lux|schema|srun|task|queue|help|level|run|mode|tagKw|huntKw|swapSinner|open|in)\b/;
const touched=p=>{if(!OWN.test(p))dirty();const m=p.match(/^set\.teams\.([^.]+)\./);if(m)S.set.teams[m[1]].set=true;if(p==='set.jolly')paint();if(p.startsWith('set.font='))letters()};
function apply(key){const p=D.sheets[key],keep={};['view','floor','sec','runs','configs','set','lux','schema','queue','task','in','tagKw'].forEach(k=>keep[k]=S[k]);
 S={...fresh(),...keep,...mirror()};
 Object.assign(S,{plate:runName[key],applied:key,custom:true,script:p.run==='SAIKAI'?'SAIKAI [Ryoshu]':p.run,hf:p.hard,tags:clone(p.tags),grace:clone(p.grace),cards:p.cards.map(c=>c),starter:p.starter,hunt:[...p.hunt],tagKw:RUNS[p.run].k,huntKw:RUNS[p.run].k});
 for(const f in p.ftags)Object.assign(S.ftags[f],clone(p.ftags[f]));for(const f in p.fsteps)S.fsteps[f]={...p.fsteps[f]};
 for(const k in p.beh)if(k in S.beh)S.beh[k]=p.beh[k];S.buy.refresh=p.buy.refresh_count;S.buy.until=p.buy.refresh_until_cost;S.buy.fuel=p.buy.buy_ego_fuel;
 F5.forEach(f=>S.packs[f]={});for(const f in p.packs)for(const k in p.packs[f])S.packs[f][k]=p.packs[f][k];
 for(const f in p.search)S.search[f]={on:p.search[f][0],pack:p.search[f][1]};
 S.order=ordef();F5.forEach(f=>S.swapF[f]=p.swaps.floors.includes(f));
 SIN.forEach(n=>{S.sw[n]={on:p.swaps.on.includes(n),order:[...(p.swaps.order[n]||SWAPS)],n:{...(p.swaps.n[n]||freshSwap().n)}}});if(p.swaps.on[0])S.swapSinner=p.swaps.on[0];
 S.set.teams[p.run]={order:[...p.order],exclude:[...p.exclude],kw:p.kw,s3:p.s3,heal:p.heal,set:false};S.set.run=p.run}
/* lists that can be put in another order */
const listOf=r=>{const[n,m]=r.split(':');return n==='tag'?tagsOf()[m]:n==='swap'?S.sw[S.swapSinner].order:{order:S.order,cards:S.cards,queue:S.queue,teams:S.teams,hunt:S.hunt}[n]};
function move(ref,to){const p=ref.split(':'),i=+p.pop(),n=p.join(':'),l=n==='pick'?picksOf():listOf(n);if(!l||to<0||to>=l.length||to===i)return;if(n==='pick'){putPick(l[i],to);return}const[x]=l.splice(i,1);l.splice(to,0,x);if(n!=='queue')dirty();CUR=n+':'+to}
function go(v){location.hash='#'+v}
const floorView=(f=S.floor,s=S.sec)=>({gifts:'md-tags',shop:'md-shop',packs:'md-floor'})[s]+(f||(s==='packs'?'s':''));
/* a tab opens the page of it that was used last, and Advanced does too */
const WENT={},openAt=t=>WENT[t]||t;
const clamp=(v,a,b)=>Math.max(a,Math.min(b,v));
const ACT={
 go:v=>go(v),floor:f=>go(floorView(+f)),sec:s=>go(floorView(S.floor,s)),
 tog:p=>{if(p==='set.background'&&!S.set.background){ACT.ask('background');return}setPath(p,!getPath(p));touched(p)},bgon:()=>{S.set.background=true;S.open={}},
 set:v=>{const i=v.indexOf('=');let x=v.slice(i+1);if(/^(run|help|set\.sec|set\.monitor)=/.test(v))x=+x;setPath(v.slice(0,i),x);touched(v);if(v==='set.font=Your own')CUR='in-'+(PEN='ownfont')},
 setn:v=>{const i=v.indexOf('=');setPath(v.slice(0,i),+v.slice(i+1));touched(v)},
 step:v=>{const[p,d,a=0,b=99]=v.split(':');setPath(p,clamp(getPath(p)+ +d,+a,+b));touched(p)},
 bonus:n=>{S.beh.bonuses=S.beh.bonuses===+n?n-1:+n;touched('beh.bonuses')},
 turn:v=>{const[p,d,...l]=v.split(':'),o=l.join(':').split('|'),i=o.indexOf(String(getPath(p)));const x=o[(i+ +d+o.length)%o.length];setPath(p,typeof getPath(p)==='number'?+x:x);touched(p);if(p==='set.theme')theme()},
 hard:f=>{f=+f;flip(isHard(f)?f+1:f);dirty()},diff:v=>{if(v!=='Extreme'){flip(v==='Hard'?1:6);dirty()}},
 script:n=>{if(S.custom&&S.script===n)S.custom=false;else{S.custom=true;S.script=n}dirty()},
 swapf:f=>{S.swapF[f]=!S.swapF[f];dirty()},swapn:v=>{const[k,d]=v.split(':'),s=S.sw[S.swapSinner];s.n[k]=clamp(s.n[k]+ +d,0,99);dirty()},
 pack:k=>{const o=S.packs[S.floor],was=packState(k);delete o[k];if(was!=='avoid')o[k]=was?'avoid':'priority';else if(packState(k)==='avoid')o[k]='priority';dirty()},
 places:(k,t)=>{S.open={place:k};AT='pk'+k},place:v=>{const i=v.lastIndexOf(':');putPick(v.slice(0,i),+v.slice(i+1));S.open={}},
 packto:v=>{const[k,s]=v.split(':'),o=S.packs[S.floor];delete o[k];if(s)o[k]=s;S.open={};dirty()},pkclear:()=>{S.open={};S.packs[S.floor]=plainPacks(S.floor);dirty()},
 fstep:v=>{const[f,d,...r]=v.split(':'),n=r.join(':'),o=['Default','On','Off'],c=o.indexOf(S.fsteps[f][n]||'Default');S.fsteps[f][n]=o[(c+ +d+3)%3];dirty()},
 hunted:v=>{const[f,k]=v.split(':');S.search[f]={on:true,pack:k};S.open={};S.in.pack='';dirty()},unhunt:f=>{S.search[f]={on:false,pack:''};dirty()},
 orderx:i=>{S.order.splice(+i,1);dirty()},orderadd:a=>{S.order.push(a);dirty()},orderdef:()=>{S.order=ordef();dirty()},
 /* gifts and their tags */
 mode:k=>{S.mode=S.mode===k?null:k},
 tag:v=>{const i=v.indexOf(' '),k=v.slice(0,i),g=v.slice(i+1),t=tagsOf(),j=t[k].indexOf(g);if(j>=0)t[k].splice(j,1);else{t[k].push(g);EXCL.filter(p=>p.includes(k)).forEach(p=>p.forEach(o=>{if(o!==k&&t[o].includes(g))t[o].splice(t[o].indexOf(g),1)}))}dirty()},
 gift:(g,t)=>{S.open={gift:g};AT=t.dataset.key},add:(k,t)=>{S.open={add:k};S.in.add='';AT=t.dataset.key},addg:v=>{ACT.tag(v);S.in.add=''},
 gclear:()=>{S.open={};if(S.floor)S.ftags[S.floor]=noTags();else S.tags=noTags();dirty()},gstart:()=>{S.open={};S.tags=clone(D.tags);dirty()},
 hunt:g=>{const i=S.hunt.indexOf(g);if(i>=0)S.hunt.splice(i,1);else if(S.hunt.length<3)S.hunt.push(g);dirty()},huntx:()=>{S.hunt=[];dirty()},
 /* build */
 grace:v=>{const[k,l]=v.split(':');S.grace[k]=l==null?(S.grace[k]?0:1):S.grace[k]===+l?1:+l;dirty()},
 gall:()=>{const full=D.graces.every(g=>S.grace[g.k]);D.graces.forEach(g=>S.grace[g.k]=full?0:S.grace[g.k]||1);dirty()},
 glev:l=>{const on=D.graces.filter(g=>S.grace[g.k]),same=on.length&&on.every(g=>S.grace[g.k]===+l);on.forEach(g=>S.grace[g.k]=same?1:+l);dirty()},
 starter:g=>{S.starter=S.starter===g?null:g;dirty()},
 /* teams of the rotation */
 team:i=>{const t=i===''?{name:'',kw:[],as:''}:S.teams[+i];S.open={team:{i:i===''?-1:+i,kw:[...t.kw],as:t.as||''}};S.in.team=t.name},
 teamkw:k=>{const l=S.open.team.kw,i=l.indexOf(k);if(i>=0)l.splice(i,1);else if(l.length<2)l.push(k)},
 teamok:()=>{const t=S.open.team;if(!t.kw.length)return;const x={name:(S.in.team||'').trim()||t.kw[0],kw:[...t.kw],as:t.as===called({kw:t.kw})?'':t.as};if(t.i<0)S.teams.push(x);else S.teams[t.i]=x;S.open={};dirty()},
 teamx:i=>{S.teams.splice(+i,1);dirty()},
 /* what a team is called in the game: opened from the page or out of the team's own sheet, and back there */
 names:p=>{S.open=p==='team'?{...S.open,names:p}:{names:p}},
 named:n=>{const o=S.open,p=o.names;if(n===ownName(p))n='';if(p==='team'){o.team.as=n;delete o.names;return}setPath(p,n);touched(p);S.open={}},
 /* sheets */
 close:(x,t)=>{if(S.open.names==='team'){delete S.open.names;return}if(S.open.ask===ASKS.speed&&t&&t.dataset.key==='shut')S.set.speed=200;S.open={}},find:()=>{S.open={find:true};S.in.find=''},details:i=>{S.open={det:+i}},runlog:i=>{S.open={log:+i}},preset:k=>{S.open={pre:k}},
 apply:k=>{apply(k);S.open={ask:{t:'Config applied!',p:['Go to custom run settings? There you set the sinner order, which sinners are not swapped for starlight, what the team is called in the game, and others.','Default settings will be applied if you continue anyway.'],yes:['Go to custom run settings','teamset '+D.sheets[k].run],no:'Continue anyway'}}},
 teamset:r=>{S.open={};S.set.run=r;S.set.sec=SETS.findIndex(s=>s[0]==='Custom run teams');go('settings')},
 ask:k=>{const a=typeof ASKS[k]==='function'?ASKS[k]():ASKS[k];S.open=a?{ask:a}:{}},
 srun:v=>{S.srun=+v;SEE='sr'+v},
 save:v=>{const n=named();if(!n)return;if(!v&&taken(n)){ACT.ask('save');return}S.open={};S.plate=n;S.applied=null;S.configs=[...S.configs.filter(c=>c.n!==n),config(n)].sort((a,b)=>a.n.toLowerCase()<b.n.toLowerCase()?-1:1);S.in.save='';SEE=n},
 load:n=>{const c=S.configs.find(c=>c.n===n);if(c){put(c.m);S.plate=n;S.applied=null;S.in.cfg=n;S.open={}}},desc:n=>{S.open={desc:n}},
 look:k=>{S.look=k},del:n=>{S.configs=S.configs.filter(c=>c.n!==n);if(S.plate===n)dirty();S.in.cfg='';S.open={}},
 /* Luxcavation, Scheduler */
 luxteam:v=>{const[m,t]=v.split(':');S.lux.mode=m;S.lux[m].team=t},
 task:t=>{S.task.type=t},addtask:()=>{const t=S.task;S.queue.push({type:t.type,runs:t.runs,skip:t.skip,wait:t.wait,cfg:TASKS[t.type][0]==='md'?t.cfg:'',on:true})},
 plays:v=>{const[i,d]=v.split(':'),t=i==='task'?S.task:S.queue[+i],l=setups(),j=l.indexOf(t.cfg);t.cfg=l[j<0?0:(j+ +d+l.length)%l.length]},
 qon:i=>{S.queue[+i].on=!S.queue[+i].on},qx:i=>{S.queue.splice(+i,1)},
 /* Settings, Logs */
 check:()=>{S.set.checked=1},copyrep:()=>{S.set.checked=2},theme:n=>{S.set.theme=n;theme()},
 swatch:v=>{const[k,c]=v.split(':');S.set[k]=c;S.set.theme='Custom';paint()},
 themereset:()=>{S.set.theme='WorkerBee Yellow';S.set.bg='#161412';S.set.text='#FFF6D8';theme()},
 pick:v=>{const[l,n]=v.split(':'),o=owner()[l],i=o.indexOf(n);if(i>=0)o.splice(i,1);else o.push(n);if(S.view==='settings'&&SETS[S.set.sec][0]!=='Sinners')S.set.teams[S.set.run].set=true},
 rescale:d=>{S.set.scale=clamp(Math.round(scale()*100)+ +d,50,roomy())},bar:v=>{const[p,x]=v.split(':');setPath(p,+x);if(p==='set.speed'&&+x>200)S.open={ask:ASKS.speed}},slow:()=>{S.set.speed=200;S.open={}},grab:k=>{S.open={key:k}},fillfont:()=>{const g=guess();if(g){S.set.ownfont=g;letters()}},
 discord:()=>{const s=S.set;s.discord=!s.discord;s.status=s.discord?'Enabled (not connected)':'Disabled'},
 distest:()=>{S.set.status=!(S.in.token||'').trim()?'Enter a bot token first.':!/^\d+$/.test((S.in.channel||'').trim())?'Enter a valid channel ID first.':'Testing bot...'},dissave:()=>{S.set.status='Saved.'},
 defaults:()=>{const v=S.view;S={...fresh(),view:v};S.set.sec=SETS.findIndex(s=>s[0]==='Application');S.open={};theme()},
 clearlog:()=>{S.cleared=true;S.open={}},reload:()=>{S.cleared=false},level:l=>{S.level=l},
 refresh:()=>{},start:()=>{const k={lux:S.lux.mode,scheduler:'',schema:'schema'}[S.view]??'md';if(k)S.open={go:{k,n:10}};else ACT.now()},now:()=>{const q=S.queue.find(q=>q.on&&hasRuns(q.type));S.qruns=!S.open.go&&S.view==='scheduler'&&q?q.runs:0;const k=S.open.go?S.open.go.k:S.view==='scheduler'&&q?{exp:'EXP',thread:'Thread',schema:'schema'}[TASKS[q.type][0]]||'md':'md';S.open={};S.running=k;go('overlay')},copyfix:()=>{S.open.copied=true},upnow:()=>{Object.assign(LOAD,{p:0,run:true,dl:true});go('loading')},stop:()=>{S.running=false;S.live=null},none:()=>{}};
const owner=()=>S.view==='settings'&&SETS[S.set.sec][0]==='Sinners'?S.set.types[S.set.team]:S.set.teams[S.set.run];
/* the name in the field for configs, and whether another setup is saved under it already */
const named=()=>(S.view==='settings'?S.in.cfg||'':S.in.save||'').trim(),taken=n=>S.plate!==n&&S.configs.some(c=>c.n===n);
/* tags that Starter tags would not bring back */
const ownTags=()=>MODES.some(k=>S.tags[k].some(g=>!(D.tags[k]||[]).includes(g)));
/* loss: the answer throws something away or isn't recommended, so the cursor waits on the other button */
const ASKS={stats:{t:'Clear stats?',p:["This deletes all runs and their logs. There's no way to bring them back."],yes:['Clear stats','close'],no:'Back',loss:1},logfile:{t:'Clear file?',p:['This empties game.log, the file behind this page.'],yes:['Clear file','clearlog'],no:'Back',loss:1},speed:{t:'High mouse speed',p:['Are you sure you want to increase the mouse speed that high?'],yes:['Yes','close'],no:'No'},background:{t:'Not recommended',p:["WorkerBee does NOT recommend this feature, as it isn't safe.","It's much better to download the required driver."],yes:['Turn on anyway','bgon'],no:'Keep it off',loss:1},reset:{t:'Reset to defaults?',p:['Puts every setting back to how it came.'],yes:['Reset to defaults','defaults'],no:'Back',loss:1},
 del:()=>{const n=S.in.cfg||'';return S.configs.some(c=>c.n===n)&&{t:'Delete config?',p:[`This deletes ${n}. There's no way to bring it back.`],yes:['Delete','del '+n],no:'Back',loss:1}},
 save:()=>({t:'Replace config?',p:[`There's already a config called ${named()}. This puts the current setup in its place.`],yes:['Replace','save now'],no:'Back',loss:1}),
 gclear:()=>{const n=configured(),all=n>1?`all ${n} gifts`:'1 gift';return{t:'Clear all tags?',p:[S.floor?`This takes the tags off ${all} on floor ${S.floor}. The ones from All floors stay.`:`This takes the tags off ${all}. Only the starter tags can be brought back.`],yes:['Clear all','gclear'],no:'Back',loss:1}},
 gstart:()=>({t:'Bring back the starter tags?',p:["They take the place of all current tags. The ones added by hand can't be brought back."],yes:['Starter tags','gstart'],no:'Back',loss:1}),
 pkclear:()=>({t:'Clear selection?',p:[S.floor?`This clears the picks for floor ${S.floor}. Packs that are always avoided stay avoided.`:'This clears the picks under All floors. Single floors keep theirs.'],yes:['Clear selection','pkclear'],no:'Back',loss:1})};
/* the cursor, the ground and the letters follow the theme */
function theme(){const s=S.set;if(s.theme!=='Custom')s.accent=(s.theme==='WorkerBee Yellow'?'#FFD23F':D.themes[s.theme]).toUpperCase();paint()}
const mix=(a,b,t)=>'#'+[1,3,5].map(i=>Math.round(parseInt(a.slice(i,i+2),16)*(1-t)+parseInt(b.slice(i,i+2),16)*t).toString(16).padStart(2,'0')).join('');
const parts=c=>[1,3,5].map(i=>parseInt(c.slice(i,i+2),16)/255),lum=c=>{const[r,g,b]=parts(c).map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4);return .2126*r+.7152*g+.0722*b},apart=(a,b)=>{const x=lum(a),y=lum(b);return(Math.max(x,y)+.05)/(Math.min(x,y)+.05)};
/* the lower edge of a button: darker, and a step towards orange or blue, as honey does it */
function edge(c){const[r,g,b]=parts(c),x=Math.max(r,g,b),n=Math.min(r,g,b),d=x-n,l=(x+n)/2,s=d?d/(1-Math.abs(2*l-1)):0;let h=!d?0:x===r?((g-b)/d+6)%6:x===g?(b-r)/d+2:(r-g)/d+4;h=(h+(h<1.5||h>5.5?-.1:.1)+6)%6;const L=l*.76,A=s*.85*Math.min(L,1-L);return'#'+[0,8,4].map(k=>{const q=(k+h*2)%12;return Math.round((L-A*Math.max(-1,Math.min(q-3,9-q,1)))*255).toString(16).padStart(2,'0')}).join('')}
/* the cursor's frame leans towards the lettering until it stands clear of the ground */
const clear=(c,g,t)=>{let r=c;for(let i=1;i<=10&&apart(r,g)<3;i++)r=mix(c,t,i/10);return r};
function paint(){letters();const s=S.set,g=s.jolly&&s.bg==='#161412'?'#10141E':s.bg,r=document.documentElement.style,set=(k,v)=>r.setProperty(k,v),c=clear(s.accent,g,s.text);const r2=clear('#FF6A5C',g,s.text);set('--r',r2);set('--rl',edge(r2));set('--y',s.accent);set('--a',mix(s.accent,'#000000',.18));set('--c',c);set('--l',edge(c));set('--i',apart(s.accent,g)>apart(s.accent,s.text)?g:s.text);set('--k',g);set('--w',s.text);set('--d',mix(g,s.text,.08));set('--e',mix(g,s.text,.24));set('--m',mix(g,s.text,.63));set('--t',mix(g,s.text,.78))}
/* events */
let DRAG=null;
document.addEventListener('click',e=>{const t=e.target.closest('[data-act]');if(!t){if($('.pop')&&!e.target.closest('.pop')){S.open={};draw()}return}
 if($('.pop')&&!t.closest('.pop')&&!/^(gift|add|huntpick|places) /.test(t.dataset.act)){S.open={};draw();return}
 e.preventDefault();const b=t.closest('[data-key]');HIT=b?b.dataset.key:'';const[a,...r]=t.dataset.act.split(' ');ACT[a](r.join(' '),t);if(!['go','now','floor','sec','teamset','setsec','goto','upnow'].includes(a))draw()});
/* a bar follows the pointer, also outside the window */
function slide(x){const s=SLIDE,e=$(`[data-slide^="${s.p}:"]`);if(!e)return;const r=e.getBoundingClientRect(),n=(s.b-s.a)/s.st,v=s.a+s.st*clamp(Math.ceil((x-r.left)/r.width*n-.01),0,n);if(v!==s.v){s.v=v;draw()}}
document.addEventListener('pointerdown',e=>{const t=e.button?null:e.target.closest('[data-slide]');if(!t)return;const[p,a,b,st]=t.dataset.slide.split(':');SLIDE={p,a:+a,b:+b,st:+st};document.body.setPointerCapture(e.pointerId);slide(e.clientX)});
document.addEventListener('pointermove',e=>{if(SLIDE)slide(e.clientX)});
document.addEventListener('pointerup',()=>{if(!SLIDE)return;const{p,v}=SLIDE;SLIDE=null;ACT.bar(p+':'+v);draw()});
document.addEventListener('pointercancel',()=>{if(SLIDE){SLIDE=null;draw()}});
/* a right click, or the menu key, opens what a tile has to offer */
document.addEventListener('contextmenu',e=>{if(e.target.closest('input,pre'))return;e.preventDefault();const t=e.target.closest('[data-ctx]');if(t&&!$('.sheet')){run(t.dataset.ctx,t)}else if($('.pop')&&!e.target.closest('.pop')){S.open={};draw()}});
document.addEventListener('dragstart',e=>{const t=e.target.closest('[data-drag]');if(t){DRAG=t.dataset.drag;e.dataTransfer.effectAllowed='move';e.dataTransfer.setData('text/plain','x')}});
const same=t=>t&&DRAG&&t.dataset.drag.replace(/\d+$/,'')===DRAG.replace(/\d+$/,'');
document.addEventListener('dragover',e=>{const t=e.target.closest('[data-drag]');$$('.drop').forEach(x=>x.classList.remove('drop'));if(same(t)){e.preventDefault();t.classList.add('drop')}});
document.addEventListener('drop',e=>{const t=e.target.closest('[data-drag]');if(same(t)){e.preventDefault();move(DRAG,+t.dataset.drag.match(/\d+$/)[0]);DRAG=null;draw()}});
document.addEventListener('dragend',()=>{DRAG=null;$$('.drop').forEach(x=>x.classList.remove('drop'))});
document.addEventListener('input',e=>{const t=e.target,k=t.dataset&&t.dataset.in;if(k==='ownfont'){S.set.ownfont=t.value;GUESS=true;letters();draw()}else if(k){S.in[k]=t.value;draw()}});
const act=a=>` data-act="${esc(a)}"`;
/* windows that come up on their own have an address too, to look at them */
const WIN={countdown:['md-basic',{go:{k:'md',n:10,still:1}}],'overlay-start':['overlay-start',{go:{k:'md',n:10}}],ghub:['settings',{fix:'ghub'}],ratio:['md-basic',{fix:'ratio'}],error:['dashboard',{fix:'error'}]};
let BOOT=false;
function route(){let h=decodeURIComponent(location.hash.slice(1));if(!h){h=BOOT?'loading':'dashboard';if(BOOT)Object.assign(LOAD,{p:0,run:true})}BOOT=false;const[a,mod]=h.split('@');
 let v=a;const m=a.match(/^md-(floor|tags|shop)s?(\d)?$/);if(m){S.floor=+(m[2]||0);S.sec={tags:'gifts',shop:'shop',floor:'packs'}[m[1]];v='md-floors'}S.view=v;if(V[v]){const at=m?floorView():v;WENT[tabOf()]=at;if(isMd()&&v!=='md-basic')WENT.adv=at}if(v==='overlay')openOver(mod==='schema'&&mod);else if(mod==='run')S.running='schema';if(WIN[v]){S.view=WIN[v][0];S.open=clone(WIN[v][1]);LAST=''}draw()}
let KEEP='',HIT='',PEN='';
function draw(){const go=leave(),sc=$$('[data-scroll]').map(e=>[e.dataset.scroll,e.scrollTop]),f=document.activeElement,fi=f&&f.dataset&&f.dataset.in,sel=fi?[f.selectionStart,f.selectionEnd]:null,v=S.view+S.floor+S.sec;
 render();whole();if(v===KEEP)sc.forEach(([k,t])=>{const e=$(`[data-scroll="${k}"]`);if(e)e.scrollTop=t});KEEP=v;if(SEE){const e=$(`[data-cfg="${CSS.escape(SEE)}"]`)||$(`[data-key="${CSS.escape(SEE)}"]`);if(e)bring(e);SEE=''}
 const i=$('.pop [data-in],.sheet [data-in]')||((PEN||fi)&&!$('.sheet')&&$(`main [data-in="${PEN||fi}"]`));PEN='';if(i){i.focus();const n=fi===i.dataset.in&&sel?sel:[i.value.length,i.value.length];try{i.setSelectionRange(...n)}catch(e){}}
 place();trim();setCur($(`[data-key="${CSS.escape(CUR)}"]`)||$('.cur'));if(HIT){const e=$('.cur');if(e&&e.dataset.key===HIT&&moving())e.classList.add('hit');HIT=''}arrive(go);SHOWN=shown()}
