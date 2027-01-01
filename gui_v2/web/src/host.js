/* ---------- the app behind the page: what is set here goes out to be saved, what changes there comes back ----------
   Messages wait in BOX. A visit to "wb:" rings for them and HOST.take() hands them over; HOST.push() brings the answers. */
const BOX=[],SENT={},NUM={},ALONE=['sec','checked','team','run','status','discord','every'];
const MKEYS=['loop','runs','hf','custom','script','beh','buy','steps','fsteps','swapF','forfeit','order','packs','search','tags','ftags','sw','teams','grace','cards','starter','hunt'];
const PART={mirror:()=>Object.fromEntries(MKEYS.map(k=>[k,S[k]])),set:()=>Object.fromEntries(Object.entries(S.set).filter(([k])=>!ALONE.includes(k))),lux:()=>S.lux,schema:()=>S.schema,queue:()=>S.queue};
let RUNG=false,BELL=0,SEQ=0,HOLD=0,SINCE=0,READY=false,COUNTS=false,BLOCK=false,MUTE=false,SEEN='';
const post=(t,x)=>{BOX.push([t,x]);if(!RUNG){RUNG=true;location.href='wb:'+(++BELL)}};
const seal=()=>{for(const k in PART)SENT[k]=JSON.stringify(PART[k]())};
const send=(name,x='')=>post('act',[++SEQ,name,x]);
/* the parts that are not what the app has last heard of */
function sync(){if(!READY)return;for(const k in PART){const j=JSON.stringify(PART[k]());if(j!==SENT[k]){SENT[k]=j;NUM[k]=++SEQ;post('state',[SEQ,k,JSON.parse(j)])}}
 if(COUNTS&&!S.open.go){COUNTS=false;send('cancel')}
 if(!!S.open.key!==MUTE){MUTE=!MUTE;send('mute',MUTE?1:0)}
 if(S.view!==SEEN){SEEN=S.view;post('view',SEEN)}}
/* something the app has to do: until it has answered the page takes no other click */
const ask=(name,x='')=>{sync();send(name,x);HOLD=SEQ;SINCE=Date.now()};
/* what follows rules of the app's: shown at once, and set right by its answer */
const rule=(name,f,x)=>{ask(name,x);f();seal()};
const busy=()=>BLOCK||HOLD&&Date.now()-SINCE<5000;
['click','keydown','pointerdown','contextmenu','input','dragstart'].forEach(n=>addEventListener(n,e=>{if(busy()){e.preventDefault();e.stopImmediatePropagation()}},true));
['click','keydown','input','change','drop','contextmenu'].forEach(n=>addEventListener(n,()=>setTimeout(sync,0)));
setInterval(sync,120);
setInterval(()=>{const e=S.view==='schema'&&S.running==='schema'&&XC.live&&$('[data-key="sf3"] b');if(e)e.textContent=soFar(XC.live)},1000);
/* a key and what is held with it, by the names the app's hotkeys go by; '' for one that cannot be a hotkey */
const KEYN={' ':'Space',ArrowUp:'Up',ArrowDown:'Down',ArrowLeft:'Left',ArrowRight:'Right',PageUp:'PgUp',PageDown:'PgDown',Insert:'Ins',Delete:'Del',Home:'Home',End:'End'};
function combo(e){const k=e.key,n=/^Digit\d$/.test(e.code)?e.code.slice(5):/^[a-z0-9]$/i.test(k)?k.toUpperCase():/^F([1-9]|1\d|2[0-4])$/.test(k)?k:/^[-=[\];'\\./`]$/.test(k)?k:KEYN[k]||'';return n&&[e.ctrlKey&&'Ctrl',e.altKey&&'Alt',e.shiftKey&&'Shift',n].filter(x=>x).join('+')}
/* the browser's own keys do nothing here, and a hotkey that is bound is the app's alone */
const OWNKEY=e=>{const k=e.key.toLowerCase(),c=e.ctrlKey||e.metaKey;return /^f\d+$/.test(k)||c&&(/^[prfgsuojdhnt+\-=0]$/.test(k)||e.shiftKey&&/^[ijcr]$/.test(k))||e.altKey&&/^arrow(left|right)$/.test(k)||k==='browserback'||k==='browserforward'};
addEventListener('keydown',e=>{if(OWNKEY(e))e.preventDefault();
 if(S.open.key){e.preventDefault();e.stopImmediatePropagation();const k=S.open.key;if(e.key!=='Escape'){const n=e.key==='Backspace'?settings().keys[k]:combo(e);if(!n&&e.key!=='Backspace')return;S.set.keys[k]=n}S.open={};draw();setTimeout(sync,0);return}
 const n=combo(e);if(n&&Object.values(S.set.keys).some(k=>k.toLowerCase().replace(/\s/g,'')===n.toLowerCase())){e.preventDefault();e.stopImmediatePropagation();return}
 if((e.ctrlKey||e.metaKey)&&!e.shiftKey&&!e.altKey&&e.key.toLowerCase()==='f'){e.stopImmediatePropagation();ACT.find();draw()}},true);
addEventListener('wheel',e=>{if(e.ctrlKey)e.preventDefault()},{passive:false,capture:true});
['dragover','drop'].forEach(n=>addEventListener(n,e=>{if(e.dataTransfer&&[...e.dataTransfer.types].includes('Files')){e.preventDefault();e.stopImmediatePropagation();e.dataTransfer.dropEffect='none'}},true));
/* the bar at the top moves the window, and so do the row with the title and the tabs wherever they are */
let BAR=null;
addEventListener('mousedown',e=>{BAR=null;if(e.button||BLOCK)return;const t=e.target.closest('.top,.head,.rail,.dock');if(t&&!e.target.closest('[data-act],input')){e.preventDefault();if(e.detail===2)send('wmax');else if(FULL)BAR=[e.screenX,e.screenY];else send('drag')}});
/* one that fills the screen only comes along once the pointer really moves */
addEventListener('mousemove',e=>{if(!BAR)return;if(!(e.buttons&1))BAR=null;else if(Math.hypot(e.screenX-BAR[0],e.screenY-BAR[1])>7){BAR=null;send('drag')}});
/* ---------- what the app does itself ---------- */
const was={...ACT};
const what=()=>({lux:S.lux.mode,scheduler:'sched',schema:'schema'})[S.view]||'md';
const bot=()=>({on:S.set.discord,every:S.set.every,token:S.in.token||'',channel:(S.in.channel||'').trim()});
Object.assign(ACT,{start:()=>ask('start',what()),now:()=>ask('now'),stop:()=>ask('stop'),pause:()=>send('pause'),
 tog:p=>p==='custom'?rule('custom',()=>was.tog(p),S.custom?0:1):was.tog(p),
 script:n=>rule('script',()=>was.script(n),S.custom&&S.script===n?'':n),
 hard:f=>rule('hard',()=>was.hard(f),f+':'+(isHard(+f)?0:1)),
 diff:v=>{if(v!=='Extreme')rule('diff',()=>was.diff(v),v)},
 apply:k=>rule('apply',()=>was.apply(k),k),
 save:v=>{const n=named();if(!n)return;if(!v&&taken(n)){ACT.ask('save');return}rule('save',()=>was.save(1),n)},load:n=>{if(S.configs.some(c=>c.n===n))rule('load',()=>was.load(n),n)},del:n=>{if(S.configs.some(c=>c.n===n))rule('del',()=>was.del(n),n)},
 cimport:()=>ask('cimport'),cexport:()=>ask('cexport',named()),
 defaults:()=>{S.open={};ask('defaults')},check:()=>{D.conn='Checking...';S.set.checked=0;send('check')},copyrep:()=>{S.set.checked=2;send('copyrep')},debugtool:()=>send('debugtool'),debugdir:()=>send('debugdir'),logdir:()=>send('logdir'),
 discord:()=>{S.set.discord=!S.set.discord;S.set.status='Press Save and apply to turn it '+(S.set.discord?'on.':'off.')},distest:()=>{S.set.status='Testing bot...';send('distest',bot())},dissave:()=>{ask('dissave',bot());S.in.token=''},
 vtest:()=>send('vtest'),discname:()=>{S.open={named:true};send('discname');setTimeout(()=>{if(S.open.named){S.open={};draw()}},1500)},update:()=>ask('update'),
 refresh:()=>send('refresh'),csv:()=>ask('csv'),clearstats:()=>{S.open={};ask('clearstats')},
 runlog:i=>{S.open={log:+i};D.rlog=null;send('runlog',+i)},savelog:()=>ask('savelog',S.open.log),
 reload:()=>{S.cleared=false;send('reload')},clearlog:()=>{S.cleared=true;S.open={};D.log=[];send('clearlog')},clearfile:()=>{S.open={};D.log=[];ask('clearfile')},level:l=>{S.level=l;send('level',l)},
 wmin:()=>send('wmin'),wmax:()=>send('wmax'),wclose:()=>send('wclose')});
ASKS.logfile.yes[1]='clearfile';ASKS.stats.yes[1]='clearstats';ASKS.reset.p=['This puts every setting on every page back to how it came. Saved configs, runs and the Discord bot stay.'];
JO['Stop Scheduler']='Stop Jolly Scheduler';
/* ---------- the texts the design had samples for ---------- */
const dayTxt=d=>{const[a,b,c]=d.split('/').map(Number),t=new Date();t.setHours(0,0,0,0);const n=Math.round((t-new Date(c,b-1,a))/864e5);return d+(n===0?', today':n===1?', yesterday':n>1?`, ${n} days ago`:'')};
const runLines=()=>D.rlog==null?'<p class="none">Reading the log...</p>':D.rlog.length?logLines('rl',500,D.rlog):`<p class="none">There's no log for this run.</p>`;
/* ---------- the answers ---------- */
/* packs and gifts go by the names this page gives them */
const letter=s=>s.toLowerCase().replace(/[^a-z0-9]/g,''),GIFTS=Object.fromEntries(D.nart.map(n=>[letter(n),n]));
const nameRuns=l=>l.forEach(r=>{r.floors.forEach(f=>f.n=D.packs[f.p]||f.n);r.gifts.forEach(g=>g.n=GIFTS[letter(g.n)]||g.n)}),nameAll=o=>Object.values(o).flat().forEach(e=>e.n=D.packs[e.p]||e.n);
/* a saved config arrives as the values it holds; the page looks into it with its own eyes */
const told=({n,m})=>as({...held(),...m},()=>config(n));
/* the log stays at its end while it stands there */
const plain=draw;
draw=function(){const at=()=>$('[data-scroll="log"]'),e=at(),end=!e||e.scrollTop+e.clientHeight>=e.scrollHeight-4;plain();const n=S.view==='logs'&&end&&at();if(n&&n.scrollTop+n.clientHeight<n.scrollHeight){n.scrollTop=n.scrollHeight;trim()}};
let LATE=0;
const redraw=()=>{if(MOVE){clearTimeout(LATE);LATE=setTimeout(redraw,60)}else draw()};
function push(m){const first=!READY;let look=false,hit=first;if(m.ack!=null&&m.ack>=HOLD)HOLD=0;if('block'in m)BLOCK=!!m.block;if('full'in m&&FULL!==!!m.full){FULL=!!m.full;hit=true}if(m.adv&&!WENT['md-basic']){WENT['md-basic']='md-general';hit=true}
 for(const k in m.part||{}){if(!first&&(JSON.stringify(PART[k]())!==SENT[k]||(NUM[k]||0)>((m.at||{})[k]||0)))continue;const v=m.part[k];if(k==='mirror')Object.assign(S,v);else if(k==='set'){look=true;Object.assign(S.set,v)}else S[k]=v;SENT[k]=JSON.stringify(PART[k]());hit=true}
 if(m.s){if(m.s.configs)m.s.configs=m.s.configs.map(told);Object.assign(S,m.s);hit=true}if(m.set){Object.assign(S.set,m.set);hit=hit||S.view==='settings'}if(m.in){Object.assign(S.in,m.in);hit=true}
 if('lang'in m){speak(m.lang);document.documentElement.lang=LANG?LANG.code:'en';look=hit=true}
 if(m.checks)CHECKS.splice(0,99,...m.checks);
 if(m.d){for(const k in m.d)if(k==='schema'){Object.assign(XC,m.d[k]);if(XC.live)XC.live.at=Date.now()}else D[k]=m.d[k];if(m.d.runs)nameRuns(D.runs);if(m.d.overall)nameAll(D.overall);hit=true;S.run=clamp(S.run,0,Math.max(0,D.runs.length-1));S.srun=clamp(S.srun,0,Math.max(0,XC.runs.length-1))}
 /* how long ago each run was */
 if(m.ages){m.ages.forEach((a,i)=>{if(D.runs[i])D.runs[i].age=a});if(m.ages[0])D.record.last=m.ages[0];hit=true}
 if(m.sages){m.sages.forEach((a,i)=>{if(XC.runs[i])XC.runs[i].age=a});hit=true}
 if(m.log){D.log=m.log.all?m.log.lines:D.log.concat(m.log.lines).slice(-600);if(m.log.lines.length)S.cleared=false;hit=hit||S.view==='logs'}
 if('go'in m){const g=S.open.go;if(!m.go){if(g){S.open={};hit=true}COUNTS=false}else if(g&&g.k===m.go.k){g.n=m.go.n;const e=$('.cd');if(e)e.outerHTML=cdCell(g.n)}else{S.open={go:{...m.go,still:1}};COUNTS=true;hit=true}}
 if('rest'in m)document.body.classList.toggle('rest',!!m.rest);
 if(m.see)SEE=m.see;
 if(first){if(!D.season){const i=FIND.findIndex(f=>f[3]==='set.jolly');if(i>=0)FIND.splice(i,1)}seal();READY=true;document.documentElement.style.visibility=''}
 if(first||look)paint();
 if(m.goto){const[h,k,sec,run]=m.goto;S.open={};if(sec!=null)S.set.sec=SETS.findIndex(s=>s[0]===sec);if(run)S.set.run=run;NEXT=k||'';if(location.hash==='#'+h)redraw();else go(h)}
 else if(hit)redraw();
 if(first)requestAnimationFrame(()=>requestAnimationFrame(()=>send('shown')))}
window.HOST={take(){RUNG=false;return JSON.stringify(BOX.splice(0))},push,flush(){sync();return HOST.take()}};
document.documentElement.style.visibility='hidden';
setTimeout(()=>post('hello',''),0);
