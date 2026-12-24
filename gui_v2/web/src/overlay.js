/* ---------- over the game ---------- */
const over=()=>S.view.startsWith('overlay');
const BUZZ=['pollinating...','buzzing...','making honey','bzzzz','hard at work','found nectar!','to the hive!','tending the grind','beep beep','so many mirrors','the grind never stops','for the swarm','sweet sweet EXP','just one more run','clicking away','stay golden','worker bee reporting','honey incoming','zoom zoom','busy busy busy','another floor down','nectar acquired',"buzzin' along",'good luck!'];
/* the game is 16:9; places on it are counted on 1920 x 1080 */
const game=()=>{const s=Math.min(innerWidth/1920,innerHeight/1080);return{s,w:even(1920*s),h:even(1080*s)}};
const HUD={at:44,w:360,out:18},FB=40;
/* a run to look at: the lines are those a real one writes into its log */
const USUAL={1:'FlatbrokeGamblers',2:'HellsChicken',3:'HatredandDespair',4:'MurderontheWARPExpress',5:'Line2'};
const packOn=(f,o)=>!o.demo&&(S.search[f].on&&S.search[f].pack||picksOf(f)[0])||USUAL[f];
function floorLines(f,o){const p=packOn(f,o),won=n=>['Battle won',`Battle is over (run battles won: ${f*3-3+n})`];
 return [['Floor '+f,`Floor ${f} (run floor-count now ${f}, ${isHard(f)?'HARD':'NORMAL'} difficulty)`,0,''],['Picking pack','Pack: '+pk(p),[960,500],p],['Fighting','Entering Normal fight',[1284,622]],['Fighting','Encounter type: NON-FOCUSED (skill chain)'],won(1),
 ['Event','Entering Event',[1420,402]],['Event','Event check: picked the VeryHigh-odds sinner at (635, 988)',[635,988]],['Fighting','Entering Focused fight',[909,885]],['Fighting','Encounter type: FOCUSED (per-skill targeting)',[1253,415]],won(2),
 ['Shop','Entering Shop',[1165,403]],['Shop',"Market: crafted 'Thrill'.",[1480,742]],['Shop',"Market: uptied 'Thrill' by 2 (level 2 of 2).",[1510,806]],['Boss fight','Entering Boss fight',[1339,415]],won(3)]}
const luxLines=(m,n)=>[['Idle',`${m} Luxcavation`,[880,540]],['Idle',m==='EXP'?`EXP Luxcavation: stage ${n} card located.`:`Thread Luxcavation: difficulty ${n} selected.`,[1296,640]],['Fighting','Entering Normal fight',[1284,622]],['Battle won','Battle is over']];
const scLines=(f,o)=>{const w=f*6-6,on=n=>['Battle won',`Fight ${w+n} won`];return [['Schema '+f,`Schema ${f} of 5`,0],['Drafting','Pack opened, took the strongest of three',[960,500]],['Walking','Rolled 4, walks to the elite fight',[1284,622]],['Fighting',`Fight ${w+1}, Craftpower ${kilo(o.power)}`,[909,885]],on(1),
 ['Event','Event, took the better odds',[635,988]],['Shop','Shop, levels for the team',[1165,403]],['Walking','Rolled 2, walks to the boss',[1339,415]],['Boss fight',`Fight ${w+5}, the boss of Schema ${f}`,[1253,415]],on(5)]};
function* story(o){for(;o.run<=o.of;o.run++){if(!o.demo)Object.assign(o,{t0:Date.now(),floor:0,pack:''});
  if(o.md)for(let f=o.demo?3:1;f<6;f++){const l=floorLines(f,o);for(let i=o.demo?3:0;i<l.length;i++){o.floor=f;o.part=i/l.length;o.demo=false;yield l[i]}}
  else if(o.sc)for(let f=o.demo?3:1;f<=S.schema.upto;f++){if(!o.demo)o.power=[420,690,994,1240,1480][f-1];const l=scLines(f,o);for(let i=o.demo?9:0;i<l.length;i++){o.floor=f;o.part=i/l.length;yield l[i]}o.demo=false}
  else for(const l of luxLines(o.kind,S.lux[o.kind].at))yield l;
  o.part=1;yield ['Run complete',o.md?'Run Completed':o.sc?'Run won, 320 EXP':'Done with Luxcavation!']}o.over=true}
let OV=null;
function openOver(show){const k=show?'':S.running,sc=(show||k)==='schema',md=!sc&&(!k||k==='md'),q=XC.live,o=OV={kind:show||k||'md',md,sc,demo:!k,power:q.power,run:k?1:sc?q.run:2,of:!k?(sc?q.of:5):S.qruns?S.qruns:md?(S.loop?1e9:S.runs):sc?(S.schema.loop?1e9:S.schema.runs):S.lux[k].runs,floor:k?0:3,pack:k?'':'HatredandDespair',part:.2,phase:k?'Idle':'Fighting',log:k?[]:['Picked pack: Hatred and Despair','Skill 2 to Skill 3 (Ryoshu)','Claimed floor bonus','Entering Floor 3','Entering Normal fight'],
  t0:Date.now()-(k?0:754e3),from:[960,1000],target:k?null:[1284,622],seen:{},n:0,bee:{t:0,ph:0,face:1,to:1,tilt:0,tr:[],say:'',next:60}};if(sc&&!k)Object.assign(o,{pack:'',part:.8,phase:'Boss fight',t0:Date.now()-q.sec*1e3,log:['Rolled 2, walks to the shop','Shop, levels for the team','Fight 16 won','Rolled 3, walks to the boss',q.doing]});o.story=story(o)}
const upFor=()=>{const s=Math.max(0,Math.floor(((OV.over?OV.t1:Date.now())-OV.t0)/1e3)),h=Math.floor(s/3600),p=n=>String(n).padStart(2,'0');return (h?h+':':'')+p(Math.floor(s/60)%60)+':'+p(s%60)};
const wordmark=()=>jolly()?[...'Jolly'].map((c,i)=>`<i class="${i%2?'jw':'jr'}">${c}</i>`).join('')+'Bee':'WorkerBee';
const lvOf=f=>f<OV.floor?5:f>OV.floor?0:OV.part>=1?5:1+Math.floor(OV.part*4);
const hudRow=(l,v,k)=>`<span class="dim">${l}</span><span${k?` id="${k}"`:''}>${v}</span>`;
const hudBg=()=>`background:${S.set.bg}${Math.round(S.set.hudbg*2.55).toString(16).padStart(2,'0')}`;
function hudIn(){const o=OV;return `<div class="l1"><b>${wordmark()}</b><b>Run ${o.run}${o.of>1e8?'':'/'+o.of}</b></div>${o.md||o.sc?`<div class="cells">${F5.map(f=>`<img src="${src('cell32',lvOf(f))}">`).join('')}</div>`:''}
 <div class="now${o.md?'':' lx'}">${o.md?`<div class="im">${o.pack?pic('pack',o.pack):''}</div>`:''}<div><b>${o.sc?o.floor?`Schema ${o.floor} of 5`:'No map yet':o.md?o.floor?'Floor '+o.floor:'No floor yet':o.kind+' Luxcavation'}</b><b class="${o.md&&!o.pack?'dim':''}">${o.sc?'Craftpower '+kilo(o.floor?o.power:0):o.md?o.pack?esc(pk(o.pack)):'No pack yet':(o.kind==='EXP'?'Stage ':'Difficulty ')+S.lux[o.kind].at}</b><div class="hr">${hudRow('Phase',o.phase)}${hudRow('Target',o.target?o.target.join(', '):'-')}${hudRow('Path tracer',S.set.path?'On':'Off')}${hudRow('Run time',upFor(),'upf')}</div></div></div>
 <div class="dim">Recent</div><div class="log"><div>${o.log.map(x=>`<p>${esc(x)}</p>`).join('')}</div></div>`}
function wayIn(){const o=OV,{s}=game();if(!S.set.path||!o.target)return '';const[a,b]=o.from,[x,y]=o.target,n=Math.max(4,Math.round(Math.hypot(x-a,y-b)*s/14)),bend=(y-b)*.22-(x-a)*.12;
 return Array.from({length:n},(_,i)=>{const t=i/n;return `<i class="dot" style="left:${even((a+(x-a)*t+bend*Math.sin(Math.PI*t))*s)-2}px;top:${even((b+(y-b)*t-Math.abs(bend)*.6*Math.sin(Math.PI*t))*s)-2}px"></i>`}).join('')+`<img class="aim" src="${src('aim')}" style="left:${even(x*s)-20}px;top:${even(y*s)-20}px">`}
/* what was recognised lately, fading in four places */
const LOOK={pause:[1733,26,72,72],mao_faust:[330,478,120,150],mao_lasso_tile:[424,972,74,84]};
function seeIn(){const o=OV,{s}=game();return Object.entries(o.seen).map(([k,n])=>{const a=Math.ceil((1-(o.n-n)/32)*4)/4;if(a<=0){delete o.seen[k];return ''}const[x,y,w,h]=LOOK[k].map(v=>even(v*s));return `<div class="see${y<30?' low':''}" style="left:${x}px;top:${y}px;width:${w}px;height:${h}px;opacity:${a}"><span>${k}</span></div>`}).join('')}
function vOverlay(){const g=game(),s=S.set;return `<div class="game" style="width:${g.w}px;height:${g.h}px;background-image:url(${src('game')})"><div id="see"></div><div id="way">${wayIn()}</div>${s.hud?`<div class="hud" style="${hudBg()}">${hudIn()}</div>${'<i class="tr"></i>'.repeat(8)}<div class="say" hidden></div><canvas class="fb" width="${FB}" height="${FB}"></canvas>`:''}<div class="note" style="${hudBg()}"><span class="key">${esc(s.keys.pause)}</span>Pause <span class="key">${esc(s.keys.stop)}</span>Stop</div></div>`}
/* the next line of the log and what it changes */
function tell(){const o=OV,e=o.story.next().value;if(!e){o.t1=o.t1||Date.now();return}const[ph,l,t,p]=e;o.phase=ph;o.log=[...o.log,l].slice(-5);if(p!=null)o.pack=p;if(t){o.from=o.target||o.from;o.target=t;o.seen[o.n%112?'mao_faust':'mao_lasso_tile']=o.n}
 const h=$('.hud');if(h){h.innerHTML=hudIn();if(moving())steps($('.log>div',h),along('Y',[24,10,4,0]),110)}const w=$('#way');if(w)w.innerHTML=wayIn()}
/* the bee flies round the box as it always did: a step each 50 ms, a lap in 17 seconds, just off the edge, buzzing 3 px to and fro */
const FLY={};
function lap(t,w,h){let d=t*2*(w+h);if(d<w)return[d,0,1,0];d-=w;if(d<h)return[w,d,0,1];d-=h;if(d<w)return[w-d,h,-1,0];return[0,h-d+w,0,-1]}
function flyOn(){const o=OV,box=$('.hud'),c=$('.fb');if(!box||!c)return;const b=o.bee,out=HUD.out,w=HUD.w+2*out,h=box.offsetHeight+2*out;b.t=(b.t+.003)%1;b.ph+=.9;
 let[x,y,dx,dy]=lap(b.t,w,h);const wob=Math.sin(b.ph*.5)*3;x+=HUD.at-out-dy*wob;y+=HUD.at-out+dx*wob;
 if(dx)b.to=dx;b.face+=(b.to-b.face)*.1;b.tilt+=(dy*.6-b.tilt)*.1;
 /* small squares of honey behind it */
 b.tr.push([x,y]);if(b.tr.length>18)b.tr.shift();$$('.tr').forEach((e,i)=>{const p=b.tr[b.tr.length-18+i*2],k=i>3?4:2;e.style.cssText=p?`left:${even(p[0])-k/2}px;top:${even(p[1])-k/2}px;width:${k}px;height:${k}px;opacity:${(i+2)/12}`:'display:none'});
 const k=jolly()?'flyx':'fly',im=FLY[k]||(FLY[k]=Object.assign(new Image(),{src:src(k)})),q=c.getContext('2d'),wide=Math.max(4,even(FB*Math.abs(b.face)));q.imageSmoothingEnabled=false;q.setTransform(1,0,0,1,0,0);q.clearRect(0,0,FB,FB);q.setTransform(b.face<0?-1:1,0,0,1,FB/2,FB/2);
 if(im.complete)q.drawImage(im,(3+clamp(Math.round(b.tilt/.2),-3,3))*FB,Math.sin(b.ph)>0?0:FB,FB,FB,-wide/2,-FB/2,wide,FB);
 c.style.left=even(x)-FB+'px';c.style.top=even(y)-FB+'px';
 /* it talks for 3.2 s, and only where the words lie beside the box, never on it */
 const e=$('.say'),left=((2*w+h)/(2*(w+h))-b.t)/.003;if(b.say&&o.n>=b.end){b.say='';b.next=o.n+100+Math.floor(Math.random()*80)}
 if(!b.say&&o.n>=b.next&&left>64){let i;do i=Math.floor(Math.random()*BUZZ.length);while(i===b.last);b.last=i;b.say=BUZZ[i];b.from=o.n;b.end=o.n+64}
 e.hidden=!b.say;if(b.say){if(e.textContent!==b.say)e.textContent=b.say;e.style.opacity=Math.ceil(Math.min(1,(o.n-b.from+1)/6,(b.end-o.n)/10)*4)/4;e.style.left=even(x)+(jolly()?50:42)+'px';e.style.top=even(y)-14+'px'}}
setInterval(()=>{const o=OV;if(!o||S.view!=='overlay'||document.hidden)return;o.n++;if(S.running)S.live={of:o.of,i:Math.min(o.run,o.of),floor:o.floor,phase:o.phase};if(o.n%56===0)tell();if(S.set.vision){if(o.n%20===1)o.seen.pause=o.n;if(o.n%4===1)$('#see').innerHTML=seeIn()}const u=$('#upf');if(u&&u.textContent!==upFor())u.textContent=upFor();flyOn()},50);
/* on a small game the whole summary gets smaller, nothing is cut */
function fitPre(){const e=$('.pre');if(!e)return;const g=game(),k=Math.min(1,(g.w-40)/e.offsetWidth,(g.h-24)/e.offsetHeight);e.style.transform=`translate(-50%,-50%)${k<1?` scale(${Math.floor(k*200)/200})`:''}`}
/* what the game shows while the start counts down. It takes no clicks, so F2 is the way out */
const giftGroup=(h,l,named)=>`<div><h4>${h}</h4><div class="gp">${l.slice(0,named?3:8).map(g=>`<span class="${named?'nm':''}">${giftImg(g)}${named?`<b>${esc(g)}</b>`:''}</span>`).join('')||'None'}${l.length>(named?3:8)?`<span class="mo">+${l.length-(named?3:8)}</span>`:''}</div></div>`;
function vBefore(){const g=game(),{k,n}=S.open.go||{k:'md',n:10},md=k==='md',r=md?mdRows():null,st=starters(),both=st.length&&S.hunt.length,sc=(h,...l)=>`<div class="sc"><h4>${h}</h4>${l.filter(Boolean).map(fact).join('')}</div>`;
 return `<div class="game" style="width:${g.w}px;height:${g.h}px;background-image:url(${src('game')})"><div class="veil"></div><div class="pre${md?'':' lx'}">${(`<div class="cdh"><div><p class="dim">Starting in</p><h2>${jo(startName(k))}</h2>${md?`<h3>${esc(S.plate==='Custom'?scripted()||'Standard run':S.plate)}</h3>`:''}<p>The run starts when the countdown ends. Press ${esc(S.set.keys.stop)} to cancel.</p></div>${cdCell(n)}</div>
 `+(md?`<div class="two">${giftGroup(st.length?'Starting gift':'Gift search',st.length?st:S.hunt,1)}${giftGroup(both?'Gift search':'Market gifts',both?S.hunt:targets(),both)}</div>
 <div class="two"><div>${sc('Run',r.runs,r.diff,r.retry,r.graceT||r.grace,r.forfeit)}${sc('Team',r.team,r.order,r.squad,r.heals,r.fights,r.s3,r.excl)}</div><div class="nar">${sc('Shop and packs',r.market,r.swaps,r.searchT,r.plan,r.floors)}${sc('Behaviour',r.on,r.mouse)}</div></div>`:sc('Run',...startFacts(k)))).replace(/data-c (?=data-key)/g,'')}</div></div>`}
