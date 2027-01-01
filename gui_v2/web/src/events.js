/* ---------- putting it on the screen ---------- */
const V={dashboard:vTitle,'md-basic':vBasic,'md-general':vGeneral,'md-build':vBuild,'md-floors':vFloors,'md-hunt':vHunt,lux:vLux,schema:vSchema,scheduler:vSched,'stats-runs':vRuns,'stats-overall':vOverall,logs:vLogs,settings:vSettings,help:vHelp};
const DEF={dashboard:'start','md-general':'runs','md-build':'grStar of the Beginning','md-hunt':'kwBurn',lux:'start',schema:'start',scheduler:'tyMirror Dungeon','stats-runs':'r0','stats-overall':'ov10',logs:'lvDEBUG',settings:'st0',help:'hp0'};
const defKey=()=>S.view.startsWith('stats-')&&noRuns()?'s-'+S.view:S.view==='schema'&&S.running==='schema'&&XC.live?'sn'+XC.live.s:S.view==='md-floors'?{packs:S.floor?'ps':'node0',shop:S.floor?'fs'+D.steps[0][0]:'order:0',gifts:'modebuy'}[S.sec]:S.view==='md-basic'?'lk-'+looked().key:S.view==='settings'?'st'+S.set.sec:S.view==='help'?'hp'+S.help:DEF[S.view];
const TALL={'md-build':1,logs:1};
let LAST='',HOME='';
function render(){const a=$('#app'),ov=over(),root=document.documentElement;a.className='';root.style.zoom=scale();root.style.setProperty('--z',scale());document.body.classList.toggle('jolly',jolly());document.body.classList.toggle('still',!S.set.anim);document.body.classList.toggle('wide',WORN.f!=='Pix');
 if(ov){a.innerHTML=S.view==='overlay'?vOverlay():vBefore();tongue(a);const b=$('.bee');if(b)b.remove();$('#over').innerHTML='';LAST=S.view;return}
 if(S.view==='loading'||S.view==='update'){a.innerHTML=vLoad();tongue(a);$('#over').innerHTML='';if(LAST!==S.view)CUR='upnow';LAST=S.view;snow();return}
 const id=S.view+S.floor+S.sec+(S.view==='schema'&&S.running==='schema');if(LAST&&LAST!==id&&!S.open.ask)S.open={};if(LAST!==id)CUR=NEXT||defKey()||'start';else if(NEXT)CUR=NEXT;LAST=id;
 const bar=side()||dock(),page=top()+(V[S.view]||vTitle)()+msg()+keys();a.className=bar&&S.set.tabs.toLowerCase();a.innerHTML=bar?`${bar}<div class="room">${page}</div>${tabsAt()==='Right'?winKeys():''}`:page;tongue(a);$('.msg').classList.toggle('tall',!!TALL[S.view]||S.open.log!=null);fitRail();fitBars();fitFaces();fitFigs();noBars();tighten();{const t=$('.msg').getBoundingClientRect().top;root.style.setProperty('--foot',Math.ceil((innerHeight-t)/zoom())+'px');root.style.setProperty('--room',Math.floor(t/zoom())+'px')}$('#over').innerHTML=sheet()+pop();tongue($('#over'));noBars();
 const o=$('.pop')||$('.sheet');if(o&&!$(`[data-key="${CSS.escape(CUR)}"]`,o)){const e=$('.on[data-c],.main[data-c]',o)||$('[data-c]',o);if(e){HOME=HOME||CUR;CUR=e.dataset.key}}
 /* a box that closes gives the cursor back to where it was opened */
 if(!o&&HOME){if(!$(`[data-key="${CSS.escape(CUR)}"]`))CUR=HOME;HOME=''}
 if(NEXT){const e=$(`[data-key="${CSS.escape(NEXT)}"]`);if(e)e.scrollIntoView({block:'center'});NEXT=''}snow()}
const BEE='.row,.menu li';
/* a text too long for the box loses its last line or sentence */
const fit=m=>{const max=$('.msg').classList.contains('tall')?102:50;while(m.offsetHeight>max){const t=m.textContent,i=Math.max(t.lastIndexOf('\n'),t.slice(0,-1).lastIndexOf('. ')+1,t.slice(0,-1).lastIndexOf('\u3002')+1);if(i<=0)break;m.textContent=t.slice(0,i).trim()}};
function setCur(el){if(S.view==='loading'||over()){const b=$('.bee');if(b)b.remove();return}if(!el)el=$('main [data-c]')||$('[data-c]');if(!el)return;$$('.cur').forEach(e=>e.classList.remove('cur'));el.classList.add('cur');CUR=el.dataset.key;
 const m=$('#msg');if(m)say(m,el.dataset.msg||(layer()?'':S.view==='dashboard'?summary():D.phrases[S.view]||runsTxt()),CUR);
 let b=$('.bee');if(!b){b=document.createElement('div');b.className='bee';document.body.append(b)}b.style.backgroundImage=`url(${src(beeArt())})`;const r=el.getBoundingClientRect(),z=zoom(),p=el.closest('.scroll'),q=p&&p.getBoundingClientRect();b.style.left=Math.round(r.left/z-36)+'px';b.style.top=Math.round((r.top+r.height/2)/z-18)+'px';b.hidden=!el.matches(BEE)||!!el.closest('.pop')||r.left/z<34||(!!q&&(r.bottom>q.bottom+4||r.top<q.top-4))||($('.pop')&&!el.closest('.pop'))||($('.sheet')&&!el.closest('.sheet'))}
/* lists begin and end on a whole row: what an edge would cut waits until it fits */
const WHOLE='.st,.sg>span,.sg>img,.row,.fl,.line,.say,.sheet li,.ckr,tr,.g,.grace,.lg,.sing span,.face,.sin2 span,.best:not(.one),.best .t,.best b,.unit img,.unit b,.unit span,.sheet p,.fact>.dim,.kwl,.gname,.fp,.em>span,.week,.state,.sec>h3,.figs,.adds,.read p,.read li';
const bring=el=>{for(let e=el;e&&!e.matches('.scroll');e=e.parentElement)if(e===el||e.matches(WHOLE)&&e.offsetHeight<200)e.scrollIntoView({block:'nearest'})};
function trim(){$$('#app .scroll,#over .scroll').forEach(s=>{const q=s.getBoundingClientRect(),up=s.scrollTop>1,dn=s.scrollTop+s.clientHeight<s.scrollHeight-2,th=$('th',s),lid=th&&getComputedStyle(th).position==='sticky'?th.parentElement:null,qt=q.top+(lid?lid.getBoundingClientRect().height:0);$$(WHOLE,s).forEach(e=>{if(e===lid)return;const r=e.getBoundingClientRect(),cut=r.height<200&&(dn&&r.top<q.bottom-.01&&r.bottom>q.bottom+2||up&&r.bottom>q.top+1&&r.top<qt-2);if(cut!==(e.style.visibility==='hidden'))e.style.visibility=cut?'hidden':''});
 /* a text of several lines ends on a whole line */
 $$('.fact>span:not(.dim),.pk>span',s).forEach(e=>{const r=e.getBoundingClientRect(),z=r.height/e.offsetHeight||1,c=getComputedStyle(e),l=parseFloat(c.lineHeight)*z,p=parseFloat(c.paddingTop)*z,over=dn&&r.top<q.bottom&&r.bottom>q.bottom+2,under=up&&r.top<q.top-2&&r.bottom>q.top,b=over?r.height-p-Math.max(0,Math.floor((q.bottom-r.top-p+1)/l))*l:0,t=under?p+Math.ceil((q.top-r.top-p-1)/l)*l:0;e.style.clipPath=over||under?`inset(${t/z}px 0 ${b/z}px 0)`:''});
 /* no heading without the start of its list */
 $$('.tier>span,.sec>h3',s).forEach(h=>{const n=h.nextElementSibling,e=n&&(n.matches(WHOLE)?n:n.querySelector(WHOLE)||n);if(!e)return;const r=e.getBoundingClientRect(),off=dn&&(e.style.visibility==='hidden'&&r.bottom>q.bottom||r.top>=q.bottom-1);if(off)h.style.visibility='hidden';else if(!h.matches(WHOLE))h.style.visibility=''})})}
document.addEventListener('scroll',()=>{trim();setCur($('.cur'))},true);addEventListener('resize',()=>draw());
const layer=()=>$('.pop')||$('.sheet');
let LX=-1,LY=-1;
document.addEventListener('pointermove',e=>{if(MOVE||over()||e.clientX===LX&&e.clientY===LY)return;LX=e.clientX;LY=e.clientY;const c=e.target.closest('[data-c]'),l=layer();if(c&&c.dataset.key!==CUR&&(!l||l.contains(c)))setCur(c)});
document.addEventListener('input',e=>{const k=e.target.dataset&&e.target.dataset.col;if(k){ACT.swatch(k+':'+e.target.value.toUpperCase());const s=e.target.parentElement;$('.swt',s).style.background=S.set[k];s.querySelector('.v').lastChild.textContent=S.set[k]}});
document.addEventListener('change',e=>{if(e.target.dataset&&e.target.dataset.col)draw()});
let DIG='',DT=0;
const run=(s,el)=>{const[a,...r]=s.split(' ');ACT[a](r.join(' '),el);draw()};
document.addEventListener('keydown',e=>{endMove();const k=e.key,f=document.activeElement,inp=f&&f.dataset&&f.dataset.in?f:null,el=$('.cur'),o=S.open;
 if(o.key){e.preventDefault();if(k==='Escape'){S.open={};draw();return}if(['Control','Shift','Alt','Meta'].includes(k))return;S.set.keys[o.key]=[e.ctrlKey&&'Ctrl',e.altKey&&'Alt',e.shiftKey&&'Shift',k===' '?'Space':k.length===1?k.toUpperCase():k].filter(x=>x).join('+');S.open={};draw();return}
 if(e.ctrlKey&&k.toLowerCase()==='k'){e.preventDefault();ACT.find();draw();return}
 if(S.view==='loading'){if(LOAD.run)loaded();return}
 if(k==='F2'&&S.running){e.preventDefault();ACT.stop();if(!over()){draw();return}}
 if(over()){if(k==='Escape'||k==='F2'){e.preventDefault();history.length>1?history.back():go('dashboard')}return}
 if(k==='Escape'){e.preventDefault();if(layer()){ACT.close();draw()}else if(inp){inp.blur();setCur(inp)}else if(S.view!=='dashboard')go('dashboard');return}
 /* Tab, or the right arrow at the end, takes the name that stands behind the letters; elsewhere Tab does nothing */
 if(k==='Tab'||k==='ArrowRight'&&inp&&inp.dataset.in==='ownfont'&&inp.selectionStart===inp.value.length&&guess()){e.preventDefault();if(inp&&inp.dataset.in==='ownfont'&&guess()){ACT.fillfont();draw();const i=$('[data-in="ownfont"]');i.setSelectionRange(i.value.length,i.value.length)}return}
 if(inp&&!['Enter','ArrowDown','ArrowUp'].includes(k))return;
 if(k==='Enter'){e.preventDefault();if(inp){const l=layer(),first=l&&$('.pl [data-act],.res [data-act],.main[data-act]',l);if(first)first.click();else if(inp.dataset.in==='save'||inp.dataset.in==='cfg')run('save');else{inp.blur();setCur(inp)}return}if(!el)return;if(el.matches('input')){el.focus();return}if(el.matches('label')){$('input',el).click();return}el.click();return}
 if(!layer()&&!e.ctrlKey&&(k==='q'||k==='e')){const l=TABS.map(t=>t[0]),i=l.indexOf(tabOf());go(openAt(l[(i+(k==='q'?-1:1)+l.length)%l.length]));return}
 if(!el)return;
 if(/^\d$/.test(k)&&el.dataset.num){const p=el.dataset.num.split(':'),b=+p.pop(),a=+p.pop(),t=Date.now();DIG=t-DT<900?DIG+k:k;DT=t;setPath(p.join(':'),clamp(+DIG,a,b));touched(p.join(':'));draw();return}
 if((k==='ContextMenu'||k==='F10'&&e.shiftKey)&&el.dataset.ctx){e.preventDefault();run(el.dataset.ctx,el);return}
 if(k==='Delete'&&el.dataset.del){run(el.dataset.del,el);return}
 const back=k==='ArrowLeft'||k==='ArrowUp';
 if(e.shiftKey&&k.startsWith('Arrow')&&el.dataset.mv){e.preventDefault();const m=el.dataset.mv.split(':');move(el.dataset.mv,+m.at(-1)+(back?-1:1));draw();return}
 if((k==='ArrowLeft'||k==='ArrowRight')&&el.dataset.l&&!inp){e.preventDefault();run(k==='ArrowLeft'?el.dataset.l:el.dataset.r,el);return}
 /* the nearest one that way. A list is walked to its end before it is left, and what has scrolled out of another list does not count */
 if(k.startsWith('Arrow')){e.preventDefault();if(inp)inp.blur();const root=layer()||document,a=el.getBoundingClientRect(),cx=a.left+a.width/2,cy=a.top+a.height/2,part=q=>q.closest('main,.keys,.top,.rail,.dock'),home=part(el),rail=q=>!!q.closest('.rail'),box=q=>q.closest('.scroll'),mine=box(el);let best,bd=1e9;
  $$('[data-c]',root).forEach(q=>{if(q===el||!q.offsetParent&&!q.closest('.sheet,.pop'))return;let r=q.getBoundingClientRect();const b=box(q);if(!r.width)return;if(b&&b!==mine){const w=b.getBoundingClientRect();if(r.bottom<=w.top+2||r.top>=w.bottom-2)return;r={left:r.left,right:r.right,width:r.width,top:Math.max(r.top,w.top),bottom:Math.min(r.bottom,w.bottom)};r.height=r.bottom-r.top}const x=r.left+r.width/2-cx,y=r.top+r.height/2-cy,ov=(a0,a1,b0,b1)=>Math.max(0,b0-a1,a0-b1);let m,s;const cross=rail(q)!==rail(el);if(k==='ArrowDown'||k==='ArrowUp'){if(cross)return;m=(k==='ArrowDown'?1:-1)*y;s=ov(a.left,a.right,r.left,r.right)*2+Math.abs(x)*.05+(mine&&b!==mine?1e4:0);if((k==='ArrowDown'?ov(a.top,a.bottom-2,r.top+2,r.bottom):ov(a.top+2,a.bottom,r.top,r.bottom-2))===0)return}else{m=(k==='ArrowRight'?1:-1)*x;const o=ov(a.top,a.bottom,r.top,r.bottom);if(!cross&&part(q)!==home||o&&!ov(a.left,a.right,r.left+4,r.right-4))return;s=o*3+Math.abs(y)*.3+(o?400:0)+(cross?1e4:0)}if(m>3){const d=m+s*2;if(d<bd){bd=d;best=q}}});
  /* into the column of tabs: to the page that is open; and out of it: to where it was left */
  if(best&&rail(best)!==rail(el)){if(rail(best)){CAME=[S.view,el.dataset.key];best=$('.rail .on')}else if(CAME[0]===S.view)best=$(`.room [data-key="${CSS.escape(CAME[1])}"]`)||best}
  if(best){bring(best);setCur(best)}}});
/* the bee beats its wings; in December it snows, all flakes stepping together, 16 times a second */
setInterval(()=>{const g=S.open.go;if(!g||g.still||document.hidden)return;if(--g.n<1)ACT.now();else{const e=$('.cd');if(e)e.outerHTML=cdCell(g.n)}},1000);
setInterval(()=>{if(!LOAD.run||S.view!=='loading')return;LOAD.p=Math.min(100,LOAD.p+(LOAD.dl?1:2.5));draw();if(LOAD.p>=100)loaded()},50);
document.addEventListener('pointerdown',()=>{if(S.view==='loading'&&LOAD.run)loaded()});
let fl=0;setInterval(()=>{if(document.hidden||!S.set.anim)return;fl^=1;const j=jolly(),s=src(fl?(j?'hatflap':'flap'):(j?'hat':'bee')),b=$('.bee');if(b)b.style.backgroundImage=`url(${s})`;$$('.fly,.msg img').forEach(f=>f.src=f.closest('.fill,.msg')?gent(fl):s)},260);
function snow(){let s=$('#snow');if(!jolly()){if(s)s.remove();return}if(s)return;s=document.createElement('div');s.id='snow';let h='';for(let i=0;i<44;i++){const z=[2,2,4][i%3],t=9+(i*7)%11;h+=`<i style="left:${(i*137)%1000/10}%;width:${z}px;height:${z}px;animation-duration:${t}s;animation-timing-function:steps(${t*16});animation-delay:${-Math.round((i*53)%100/100*t*16)/16}s"></i>`}s.innerHTML=h;document.body.prepend(s)}
addEventListener('hashchange',route);paint();route();
if(document.fonts&&document.fonts.ready)document.fonts.ready.then(()=>draw());
