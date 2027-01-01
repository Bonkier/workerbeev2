/* the parts every page is made of */
const TABS=[['dashboard','Dashboard'],['md-basic','Mirror Dungeon'],['lux','Luxcavation'],['schema','Schemacraft (Beta)'],['scheduler','Scheduler'],['stats-runs','Stats'],['logs','Logs'],['settings','Settings'],['help','Help']];
let CUR='start';
const C=(key,msg,a,x='')=>`data-c data-key="${esc(key)}" data-msg="${esc((msg||'').replace(/(?<!\.)\.\.(?=\s|$)/g,'.'))}"${a?act(a):''} ${x}`;
const I=(n,c='')=>`<i class="ic${c?' '+c:''}">${D.ic[n]}</i>`;
const pic=(m,k)=>`<img src="${src(m,k)}">`;
const kwi=(k,s=24)=>ART.kw[k.toLowerCase()]?`<img class="k" src="${src('kw',k.toLowerCase())}" style="width:${s}px;height:${s}px">`:'';
const emb=(n,s=24)=>`<img class="k" src="${src('sin',EMB[n])}" style="width:${s}px;height:${s}px">`;
const isMd=()=>S.view.startsWith('md-'),jolly=()=>S.set.jolly;
const tabOf=()=>isMd()?'md-basic':S.view.startsWith('stats')?'stats-runs':S.view;
const beeArt=()=>jolly()?'hat':'bee',bee24=()=>src(jolly()?'hat24':'bee24');
/* the bee that gives the tips dresses for it */
const gent=f=>src((jolly()?'xgent':'gent')+(f?'flap':''));
const noRuns=()=>S.bare||!D.runs.length;
const runsTxt=()=>S.loop?`Keeps going until ${S.set.keys.stop} is pressed.`:noRuns()?`${plural(S.runs,'run')}, coming right up.`:`${plural(S.runs,'run')} should take about ${dur(S.runs*D.record.avgs)}.`;
const dur=s=>{const m=Math.round(s/60);return m<60?m+'m':Math.floor(m/60)+'h '+m%60+'m'};
/* one line of a menu: a name, a value, arrows when left and right change it */
const row=(k,l,v,o={})=>`<div class="row${o.cls?' '+o.cls:''}" ${C(k,o.msg,o.a,(o.l!=null?`data-l="${esc(o.l)}" data-r="${esc(o.r)}" `:'')+(o.num?`data-num="${o.num}" `:'')+(o.x||''))}><span class="n">${o.pre||''}${l==null?'':`<span class="t"${o.raw?' data-raw':''}>${o.lh?l:esc(l)}</span>`}</span>${v==null?'':`<span class="v${o.plain?' plain':''}${v==='Off'||o.off?' off':''}"${o.typed?' data-raw':''}>${o.l!=null?`<i class="ar"${act(o.l)}>\u25c4</i><i class="ar"${act(o.r)}>\u25ba</i>`:''}${o.html?v:esc(v)}</span>`}${o.post||''}</div>`;
const sw=(p,l,m,o={})=>row(o.k||p,l,getPath(p)?'On':'Off',{a:'tog '+p,l:'tog '+p,r:'tog '+p,msg:m,...o});
const TYPED='Click to add one, or type the number.';
const num=(p,l,m,a=0,b=99,o={})=>row(o.k||p,l,(o.f||String)(getPath(p)),{cls:'amt',l:`step ${p}:${-(o.d||1)}:${a}:${b}`,r:`step ${p}:${o.d||1}:${a}:${b}`,a:`step ${p}:${o.d||1}:${a}:${b}`,num:o.d?'':`${p}:${a}:${b}`,msg:o.d?m:m+'\n'+TYPED,...o});
const pickr=(p,l,opts,m,o={})=>{const j=opts.join('|');return row(o.k||p,l,(o.f||String)(getPath(p)),{l:`turn ${p}:-1:${j}`,r:`turn ${p}:1:${j}`,a:`turn ${p}:1:${j}`,msg:m,...o})};
const sec=(n,h,r='',c='')=>`<section class="sec${c?' '+c:''}">${n?`<h3>${n}${r?`<span class="r">${r}</span>`:''}</h3>`:''}${h}</section>`;
const link=(k,l,m,a,i='')=>`<span class="link${a?'':' lock'}" ${C(k,m,a)}>${i}${l}</span>`;
const btn=(k,l,m,a,c='')=>`<span class="btn${c?' '+c:''}" ${C(k,m,a)}>${l}</span>`;
const picks=(l,on,k,a,m)=>`<div class="picks">${l.map(n=>`<span class="pick${n===on?' on':''}" ${C(k+n,typeof m==='function'?m(n):m,a+n)}>${n}</span>`).join('')}</div>`;
const field=(k,hint,m,w)=>`<input class="fld" data-in="${k}" placeholder="${esc(hint)}" value="${esc(S.in[k]||'')}" spellcheck="false" ${C('in-'+k,m||'')}${w?` style="width:${w}px"`:''}>`;
const hardMsg=f=>isHard(f)?`It's Hard from ${f===S.hf?'here':'floor '+S.hf} on. Click to ${f<5?`start Hard on floor ${f+1} instead`:'play every floor on Normal'}.`:`Click to play on Hard from floor ${f} on.`;
const swapMsg=f=>S.swapF[f]?`Skills get swapped on floor ${f}. Click to turn that off.`:`Click to swap skills on floor ${f} too.`;
const strip=(k,on,a,m)=>`<div class="fl">${F5.map(f=>`<span class="${on(f)?'on':''}" ${C(k+f,typeof m==='function'?m(f):m,a+' '+f)}>F${f}</span>`).join('')}</div>`;
const moves=ref=>`draggable="true" data-drag="${ref}" data-mv="${ref}"`;
const WAYS='Drag it to move it.';
/* the window: tabs on top, the bee's box and the keys below */
let FULL=false,CAME=[];
/* where the tabs are: in a row at the top or at the bottom, or in a column on the left or on the right. The column can be
   closed to its icons, and does so by itself where a page would be left with less than its 960 */
const SIDE=236,SLIM=56,DOCK=44,ICON={dashboard:'home','md-basic':'md',lux:'exp',schema:'schema',scheduler:'wait','stats-runs':'trophy',logs:'copy',settings:'wrench',help:'event'};
const tabsAt=()=>S.view==='dashboard'?'':S.set.tabs,beside=t=>t==='Left'||t==='Right',cramped=()=>innerWidth/zoom()<960+SIDE;
const sideW=()=>beside(tabsAt())?S.set.slim||cramped()?SLIM:SIDE:0,pageW=()=>innerWidth/zoom()-sideW();
const tabName=n=>jo(n).replace(' (Beta)',`<i class="be"> (Beta)</i>${I('beta','bm')}`);
const tabRow=(f,m=()=>'')=>TABS.map(([v,n])=>`<span class="tab${v===tabOf()?' on':''}" ${C('tab-'+v,m(n),'go '+openAt(v))}>${f(v,n)}</span>`).join('');
const tabLine=()=>`<span class="key">Q</span>${tabRow((v,n)=>tabName(n))}<span class="key">E</span>`;
const mark=()=>`<img class="mark" src="${src(beeArt())}">`;
function side(){const w=sideW();if(!w)return '';const slim=w===SLIM,stuck=slim&&!S.set.slim,r=S.set.tabs==='Right';return `<nav class="rail${r?' right':''}${slim?' slim':''}"><div class="rt">${r?'':mark()}<span class="link${stuck?' lock':''}" ${C('slim',stuck?'The names need a wider window.':slim?'Shows the names of the pages again.':'Shows only the icons, so the page gets more room.',stuck?'':'tog set.slim')}>${I('skip')}</span></div><span class="key">Q</span>${slim?tabRow(v=>I(ICON[v]),n=>jolly()&&JO[n]||n):tabRow((v,n)=>`${I(ICON[v])}<b>${tabName(n)}</b>`)}<span class="key">E</span></nav>`}
const dock=()=>tabsAt()==='Bottom'?`<nav class="dock">${tabLine()}</nav>`:'';
/* the window's own buttons stay in its corner, also above a column on the right */
function top(){const t=tabsAt();return `<div class="top">${t&&t!=='Left'?mark():''}${t==='Top'?tabLine():''}${t==='Right'?'':winKeys()}</div>`}
const winKeys=()=>`<div class="win"><span ${C('w1','Minimise','wmin')}><i class="mi"></i></span><span ${C('w2',FULL?'Restore':'Maximise','wmax')}><i class="${FULL?'re':'ma'}"></i></span><span ${C('w3','Close','wclose')}><i class="cl"></i></span></div>`;
/* while a run is on: what it is called, how far it is, and the key that stops it on every page */
const liveOf=()=>S.live||(S.running==='schema'&&XC.live?{i:XC.live.run,of:XC.live.of,floor:XC.live.s}:{});
const liveTxt=()=>{const l=liveOf(),a=[];if(l.i)a.push(`Run ${l.i}${l.of&&l.of<1e6?' of '+l.of:''}`);if(l.floor)a.push((S.running==='schema'?'Schema ':a.length?'floor ':'Floor ')+l.floor);return a.join(', ')||l.phase||'On'};
const onTxt=()=>{const l=liveTxt();return `Busy with ${startName(S.running).replace(' (Beta)','')}${l==='On'?'':': '+(LANG?l:l[0].toLowerCase()+l.slice(1))}. Press ${S.set.keys.pause} to pause.\nClick here to stop, or press ${S.set.keys.stop} anywhere.`};
const stopName=()=>'Stop '+startName(S.running).replace(' (Beta)','');
function mainKey(){const x=S.lux[S.lux.mode];if(S.running)return `<span class="go halt" ${C('start',onTxt(),'stop')}>${jolly()&&JO[stopName()]||stopName()}</span>`;if(S.view==='lux')return `<span class="go" ${C('start',luxTxt(),'start')}>Start ${S.lux.mode}</span>`;
 if(S.view==='scheduler')return S.queue.length?`<span class="go" ${C('start',`Works through the list from top to bottom. Press ${S.set.keys.stop} to stop.`,'start')}>Run scheduler</span>`:`<span class="go lock" ${C('start',"There's nothing in the queue yet. Add a task first.")}>Run scheduler</span>`;
 if(S.view==='schema')return `<span class="go" ${C('start',scTxt(),'start')}>Start ${jolly()?'Jolly ':''}Schemacraft</span>`;
 if(isMd())return `<span class="go" ${C('start',`Plays ${S.plate==='Custom'?'the current custom setup':S.plate}. ${runsTxt()}`,'start')}>Start ${jolly()?'Jolly':'Mirror'} Dungeon</span>`;return `<span>${D.version}</span>`}
function keys(){const t=S.view==='dashboard';return `<div class="keys">${['\u2191\u2193 Move','\u2190\u2192 Change','Enter Select'].map(x=>{const[a,b]=x.split(' ');return `<span class="${t&&!S.running?'':'opt'}"><span class="key${/\w/.test(a)?'':' px'}">${a}</span>${b}</span>`}).join('')}${t?'':'<span><span class="key">Esc</span>Back</span>'}<span ${C('find',"Looking for something? Type it here to jump right to it.",'find')}><span class="key">Ctrl K</span>Search</span><span class="sp" ${C('pause','Pauses the run, or lets it go on. Works everywhere, even in the game.','pause')}><span class="key">${esc(S.set.keys.pause)}</span>Pause</span><span ${C('stop','Stops everything. Works everywhere, even in the game.','stop')}><span class="key">${esc(S.set.keys.stop)}</span>Stop</span>${mainKey()}</div>`}
/* both rows are measured: they draw closer together step by step until they fit, whatever the font and the season */
const step=(e,n,ok)=>{for(let i=0;i<=n;i++){e.dataset.fit=i;if(i===n||ok())return}};
const fits=(e,last)=>last.getBoundingClientRect().right<=innerWidth+1&&e.scrollWidth<=e.clientWidth+1;
function fitBars(){const t=$('.dock')||$('.top'),k=$('.keys'),w=$('.win',t),on=$('.tab.on',t),long=$('[data-key="tab-schema"]',t);if(on){on.classList.remove('on');long.classList.add('on')}
 const end=()=>{const r=[...t.children].filter(c=>c!==w&&c.offsetWidth).at(-1).getBoundingClientRect();return r.bottom>t.getBoundingClientRect().bottom?1e9:r.right};
 if(long)step(t,7,()=>w?fits(t,w)&&end()<=w.getBoundingClientRect().left:end()<=innerWidth-12*zoom()+1);if(on){long.classList.remove('on');on.classList.add('on')}
 if(k)step(k,3,()=>fits(k,k.lastElementChild));
 $$('.page>.head').forEach(e=>{const h=$$('h1,.plate',e);step(e,4,()=>e.scrollWidth<=e.clientWidth+1&&h.every(x=>x.scrollWidth<=x.clientWidth||x!==h[0]&&e.dataset.fit>1))});
 $$('.schema table').forEach(e=>step(e,2,()=>e.offsetWidth<=e.parentElement.clientWidth+1));
 $$('.path').forEach(e=>step(e,3,()=>e.scrollWidth<=e.clientWidth+1&&$$('.nd',e).every(n=>!e.matches('.five')||n.firstElementChild.offsetWidth<=n.clientWidth)))}
/* a list that misses its room by a hair needs no scroll bar */
const noBars=()=>$$('.scroll').forEach(e=>{if(e.offsetWidth>e.clientWidth&&e.scrollHeight-e.clientHeight<3)e.classList.add('even')});
/* a name too long for its place draws its letters together before it loses any */
const NAMES='.side .figs,.rail b,.menu li,.pk>span,.tb,.grace b,.sg>span,.row .t,.best .t,.sin2 b,.sing span,.face span,.ltypes b,.card span,.cell span,.node,.fld';
function tighten(){if(WORN.f==='Pix')return;$$(NAMES).forEach(e=>{const lines=e.matches('.best .t');for(const [n,w] of[[1,2],[2,4],[2,0]]){if(lines?e.scrollHeight<=e.clientHeight+4:e.scrollWidth<=e.clientWidth)break;e.style.letterSpacing=-n+'px';e.style.wordSpacing=w+'px'}})}
const msg=()=>`<div class="msg"><div class="bx"><img src="${gent(fl)}" style="animation-delay:-${Date.now()%1920}ms"><div class="mw"><div id="msg"></div></div></div></div>`;
const head=(t,r='',sub='')=>`<div class="head"><h1>${t}</h1><div class="r">${sub}${sub&&r?'<i class="gap"></i>':''}${r}</div></div>`;
const tb=(v,n,m,a)=>`<span class="tb${S.view===v?' on':''}" ${C('s-'+v,m,'go '+(a||v))}>${n}</span>`;
/* a name somebody typed is no text to translate */
const asTyped=n=>S.configs.some(c=>c.n===n)?' data-raw':'';
const mdHead=()=>{const adv=S.view!=='md-basic';return `<div class="head"><h1>${jo('Mirror Dungeon')}</h1><span class="plate" ${C('plate',S.plate==='Custom'?'This is a custom mix. Save it as a config to give it a name.':`${S.plate} is in use right now.`)}${asTyped(S.plate)}>${esc(S.plate)}</span><div class="r">${adv?[['md-general','General','Runs, teams, difficulty, skill swaps and behaviour.'],['md-build','Build','What a run starts with: graces, a gift, and which reward cards to take.'],['md-floors','<i class="hw">Floor </i>Packs/Market','Packs, shop and gifts, for all floors or just for one.',floorView()],['md-hunt','<i class="hw">EGO </i>Gift Search','Gifts chosen before run starts.']].map(x=>tb(...x)).join('')+'<i class="gap"></i>':''}<span class="pick${adv?'':' on'}" ${C('basic','Pick a preset and go.','go md-basic')}>Basic</span><span class="pick${adv?' on':''}" ${C('adv','Every setting, one by one.','go '+(WENT.adv||'md-general'))}>Advanced</span></div></div>`};
/* gifts */
const place=()=>{const p=$('.pop');if(!p)return;const z=zoom(),a=$(`[data-key="${CSS.escape(AT)}"]`),r=a?a.getBoundingClientRect():{left:innerWidth/2,right:innerWidth/2,top:200},w=p.offsetWidth,h=p.offsetHeight,W=innerWidth/z,room=$('.msg').getBoundingClientRect().top/z-8;let x=r.right/z+10;if(x+w>W-16)x=r.left/z-w-10;if(x<16)x=clamp(r.left/z,16,W-w-16);p.style.left=Math.round(x/2)*2+'px';p.style.top=Math.round(clamp(r.top/z-40,12,Math.max(12,room-h))/2)*2+'px'};
let AT='';
const zoom=()=>+getComputedStyle(document.documentElement).zoom||1;
/* how big everything is drawn, in per cent. By itself the window decides; a scale that was picked gives way
   where there is no room for it, because a page needs 960 x 600, and the tabs when they are not on top */
const roomy=()=>clamp(Math.floor(Math.min(innerWidth/(960+(beside(S.set.tabs)?SLIM:0)),innerHeight/(600+(S.set.tabs==='Bottom'?DOCK:0)))*20)*5,50,200);
const scale=()=>over()?1:Math.min(S.set.scale||(innerWidth>=1800&&innerHeight>=1000?150:100),roomy())/100;
const scaleTxt=n=>!n?'Normal size, and 150% once the window is big enough.':n>roomy()?`Needs a bigger window. This one has room for ${roomy()}%.`:n===100?'Normal size, however big the window is.':`Everything in the window at ${n}% of its normal size.`;
const scaleRow=()=>`<div class="line">${[0,50,75,100,125,150,175,200].map(n=>`<span class="pick${S.set.scale===n?' on':''}${n>roomy()?' lock':''}" ${C('sc'+n,scaleTxt(n),n>roomy()?'':'setn set.scale='+n)}>${n?n+'%':'Auto'}</span>`).join('')}</div>`+barRow('set.scale','Exact size',Math.round(scale()*100),50,roomy(),5,`Drag it to any size from 50% to ${roomy()}%. The change shows once it's let go.${roomy()<200?'\nA bigger window has room for more.':''}`,{n:(roomy()-50)/5,l:'rescale -5',r:'rescale 5'});
const tongueRow=()=>`<div class="line">${['Auto',...Object.keys(TONGUES)].map(n=>`<span class="pick${S.set.lang===n?' on':''}" ${C('ln'+n,n==='Auto'?'Follows the language of Windows.':'Limbus Company itself has to stay in English.','set set.lang='+n)}>${n==='Auto'?n:`<span data-raw style="${LETTERS[n]?`font-family:${LETTERS[n]}`:''}">${TONGUES[n]}</span>`}</span>`).join('')}</div>`;
const placeRow=()=>`<div class="line">${[['Top','Puts the tabs in a row at the top.'],['Bottom','Puts the tabs in a row at the bottom.'],...['Left','Right'].map(n=>[n,`Puts the tabs in a column on the ${n.toLowerCase()}. The arrows above them close it to its icons.`])].map(([n,m])=>`<span class="pick${S.set.tabs===n?' on':''}" ${C('tl'+n,m,'set set.tabs='+n)}>${n}</span>`).join('')}</div>`;
const kind=g=>{const i=INFO[g];return i?`${i.k}, tier ${ROM[i.t]}`:''};
const recipe=g=>(D.tip[g]||[]).join('. ')+(D.tip[g]?'.':'');
const saidTags=(l,sep=', ')=>l.map(([k,n])=>LABEL[k].replace(', ',' with ').replace('Keep with no','Keep, no')+(ORDERED.includes(k)?' '+n:'')).join(sep);
const markRow=(l,c='')=>l.length?`<div class="mk${c}">${l.map(([k,n])=>k==='buy'?`<b>${n}</b>`:I(k)).join('')}</div>`:'';
const giftImg=g=>ART.gift[g]?pic('gift',g):`<div class="tx">${esc(g.split(' ').map(w=>w[0]).join(''))}</div>`;
const tile=(g,k,m,a,o={})=>`<div class="g${o.cls?' '+o.cls:''}" ${C(k,m,a,o.x||'')}>${giftImg(g)}${o.in||''}</div>`;
/* keywords as tabs, a field that looks through all of them, then the shelf by tier */
const kwTabs=(p)=>`<div class="kws">${D.keywords.map(k=>{const on=getPath(p)===k&&!(S.in.gift||'').trim();return `<span class="pick${on?' on':''}" ${C('kw'+k,k+' gifts.',`set ${p}=${k}`)}>${kwi(k)||'<i class="ic">\u25cb</i>'}${on?`<b>${k}</b>`:''}</span>`}).join('')}</div>`;
function shelfOf(all,p){const q=(S.in.gift||'').trim().toLowerCase(),l={};if(q){for(const k in all)for(const t in all[k])all[k][t].forEach(g=>{if(plainTxt(g).includes(plainTxt(q)))(l[t]=l[t]||[]).push(g)})}else Object.assign(l,all[getPath(p)]);return Object.entries(l).sort((a,b)=>b[0]-a[0])}
const plainTxt=s=>s.toLowerCase().replace(/[\u2018\u2019]/g,"'");
const catalogue=(all,p,draw1,hint)=>{const l=shelfOf(all,p);return `<div class="cat"><div class="h">${kwTabs(p)}${field('gift',hint,"Type a name to look through all the keywords.")}</div><div class="scroll" data-scroll="cat">${l.map(([t,gs])=>`<div class="tier"><span>Tier ${ROM[t]}</span><div class="gs">${gs.map(draw1).join('')}</div></div>`).join('')||`<p class="none">There's no gift by that name.</p>`}</div></div>`};
/* the sinners as the cards of the game's team screen: two rows with numbers where the order counts, one row with a sign where it doesn't */
const faces=(list,l,sign,m,skip=[])=>`<div class="faces${sign?' slim':''}">${SIN.map(n=>{const i=list.indexOf(n),off=skip.includes(n);return `<div class="face${i>=0?' on':''}${off?' lock':''}" ${C(l+n,off?"Faust is the run. She can't be her own backup.":m(n,i),off?'':`pick ${l}:${n}`)}>${pic('face',EMB[n])}${i<0?'':sign?I(sign):`<b>${i+1}</b>`}${sign?'':`<span>${n}</span>`}</div>`}).join('')}</div>`;
/* as big as both lists fit on the page; a run without a row of its own leaves the room of one, so its faces are
   no bigger than those of the other runs */
function fitFaces(){const l=$$('.faces');if(!l.length)return;const p=l[0].closest('.scroll'),lone=$('.lone~.row',p),z=zoom(),h=e=>e.getBoundingClientRect().height/z,k=[...p.children],q=k[0].getBoundingClientRect().top,rest=(k.at(-1).getBoundingClientRect().bottom-q)/z-l.reduce((a,e)=>a+h(e),0)+(lone?h(lone):0);const w=Math.floor(clamp(Math.min((p.clientWidth-20)/6,(p.clientHeight-rest-16)/2.757),88,144));p.style.setProperty('--fw',w+'px');l.forEach(e=>e.classList.toggle('low',w<125))}
/* the open tab has bold letters, unless its name would not fit the column then */
function fitRail(){const e=$('.rail .on b');if(e&&e.scrollWidth>e.clientWidth)e.style.fontWeight=400}
/* a long record: the numbers move closer, then get smaller, before they reach past their place */
function fitFigs(){$$('.side .figs,.rec>.figs').forEach(f=>['near','low','slim'].forEach(c=>{if(f.scrollWidth>f.clientWidth)f.classList.add(c)}))}
/* a bar is clicked or dragged, and what it shows is set once it is let go */
let SLIDE=null;
function barRow(p,l,v,a,b,step,m,o={}){const n=o.n||20;if(SLIDE&&SLIDE.p===p)v=SLIDE.v;return row(p,l,`<span class="bar" data-slide="${p}:${a}:${b}:${step}">${Array.from({length:n},(_,i)=>`<i class="${v>a+(b-a)*i/n?'on':''}"></i>`).join('')}<b style="left:calc(${(v-a)/(b-a)}*(100% + 2px) - 5px)"></b></span><span class="pc">${v}%</span>`,{html:1,l:`step ${p}:${-step}:${a}:${b}`,r:`step ${p}:${step}:${a}:${b}`,msg:m,...o})}
