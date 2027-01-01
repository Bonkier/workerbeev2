/* ---------- motion: in steps, on whole pixels, never in the way of the next key ---------- */
/* the switch in Settings decides alone, as in the app */
const moving=()=>S.set.anim&&!document.hidden;
const even=v=>Math.round(v/2)*2;
/* a way of d pixels in n places, fast first */
const coast=(d,n)=>Array.from({length:n+1},(_,i)=>even(d*(1-i/n)**3));
const steps=(el,l,ms)=>el.animate([...l,l.at(-1)].map(f=>({...f,easing:'steps(1)'})),{duration:ms});
const along=(ax,l)=>l.map(v=>({transform:`translate${ax}(${v}px)`}));
/* a new tip slides up into its box; a number being turned up only changes */
const RISE=[40,22,10,4,0],bare=t=>t.replace(/\d+[a-z]*/gi,'#').replace(/[#\s]+/g,' ').replace(/s\b/g,'');
let SAID={k:'',t:''};
function say(m,t,k){const o=SAID;SAID={k,t};m.textContent=T(t);fit(m);if(t&&t!==o.t&&!(o.k===k&&bare(o.t)===bare(t))&&moving())steps(m,along('Y',RISE),130)}
/* the page left goes out on one side, the page opened comes in on the other */
const SUBS=['md-basic','md-general','md-build','md-floors','md-hunt','stats-runs','stats-overall'],PAN=220,LIFT=130;
const shown=()=>({v:S.view,tab:TABS.findIndex(t=>t[0]===tabOf()),sub:SUBS.indexOf(S.view),fl:S.floor,sec:SECS.findIndex(s=>s[0]===S.sec),pane:S.view==='settings'?S.set.sec:S.view==='help'?S.help:0,kw:D.keywords.indexOf(S.view==='md-hunt'?S.huntKw:S.tagKw)});
let SHOWN=null,MOVE=null;
function endMove(quiet){if(!MOVE)return;const m=MOVE;MOVE=null;m.a.forEach(a=>a.cancel());m.g.forEach(g=>g.remove());document.body.classList.remove('mv');if(!quiet){trim();setCur($('.cur'))}}
const boxOf=e=>{if(!e)return null;const r=e.getBoundingClientRect(),z=zoom();return{x:r.left/z,y:r.top/z,w:r.width/z,h:r.height/z}};
function leave(){endMove(true);const a=SHOWN,b=shown(),main=$('#app main'),bar=$('.rail,.dock'),room=$('.room');if(!a||!main||a.tab<0||b.tab<0||!moving())return null;
 const how=a.tab!==b.tab?'page':a.sub!==b.sub?'head':S.view==='md-floors'&&(a.fl!==b.fl||a.sec!==b.sec)?'path':a.pane!==b.pane?'pane':a.kw!==b.kw?'shelf':'';
 if(!how)return null;const dir=Math.sign(how==='page'?b.tab-a.tab:how==='head'?b.sub-a.sub:how==='path'?(b.fl-a.fl||b.sec-a.sec):b.kw-a.kw);
 return{how,dir,main,bar,ba:bar&&boxOf(bar),room:boxOf(room||document.body),top:$('.top'),th:even(boxOf($('.top')).h),at:boxOf(main),sc:$$('.scroll',main).map(e=>[e,e.scrollTop])}}
/* what leaves goes on being drawn: n at its place b, inside the edges f, and in the room r it was laid out for,
   because the size rules of a page ask for that */
function ghost(n,b,f={},r=boxOf(document.body)){const g=document.createElement('div'),p=document.createElement('div'),at=(e,b,x,y)=>Object.assign(e.style,{position:'absolute',left:b.x-x+'px',top:b.y-y+'px',width:b.w+'px',height:b.h+'px'});
 g.className='ghost';p.className='was';Object.keys(f).forEach(k=>g.style[k]=f[k]+'px');at(p,r,f.left||0,0);at(n,b,r.x,r.y);p.append(n);g.append(p);document.body.append(g);
 [n,...$$('[data-c],[data-scroll],[data-drag]',n)].forEach(e=>{if(e.dataset.c!=null)e.classList.add('gc');e.classList.remove('cur');['c','key','act','scroll','drag','mv','in'].forEach(k=>delete e.dataset[k])});return g}
function arrive(m){if(!m||layer())return;const n=$('#app main'),bar=$('.rail,.dock'),t=S.set.tabs,cut=m.bar&&bar&&beside(t)?boxOf(bar).w:0,W=even(innerWidth/zoom()-cut),mv={a:[],g:[]},add=(e,l,ms)=>{if(e)mv.a.push(steps(e,l,ms))};if(!n)return;
 if(m.how==='pane'||m.how==='shelf'){const s=$(m.how==='pane'?'.body':'.cat .scroll');if(!s)return;const fits=s.scrollHeight<=s.clientHeight;if(fits)s.style.overflow='hidden';
  [...s.children].forEach(e=>add(e,m.how==='pane'?along('Y',[24,14,6,2,0]):along('X',[48,28,12,4,0].map(v=>v*m.dir)),LIFT));if(!mv.a.length)return;MOVE=mv;mv.a[0].onfinish=()=>{s.style.overflow='';if(MOVE===mv)endMove()};return}
 const way=coast(W,12),parts=m.how==='page'?[n]:m.how==='head'?[...n.children].slice(1):[...$('.stage').children].slice(1);
 mv.g.push(ghost(m.main,m.at,cut?{[t.toLowerCase()]:cut}:{},m.room));m.sc.forEach(([e,t])=>e.scrollTop=t);
 if(m.how!=='page')m.main.firstElementChild.style.visibility='hidden';if(m.how==='path')$('.path',m.main).style.visibility='hidden';
 parts.forEach(e=>add(e,along('X',way.map(v=>v*m.dir)),PAN));add(m.main,along('X',way.map(v=>(v-W)*m.dir)),PAN);
 /* the tabs come in over their edge of the window when the title screen is left, and go out there when it comes back.
    At the bottom they push up what is above them */
 if(m.how==='page'&&!m.bar!==!bar){const out=!bar,b=m.ba||boxOf(bar),low=t==='Bottom',d=even(low?b.h:b.w),s=t==='Left'?-1:1;if(out){const g=ghost(m.bar,m.ba);g.style.zIndex=6;mv.g.push(g)}
  add(out?m.bar:bar,along(low?'Y':'X',coast(d,12).map(v=>(out?d-v:v)*s)),PAN);if(low)['.msg','.keys'].forEach(e=>add($(e),along('Y',coast(out?-d:d,12)),PAN))}
 else if(m.how==='page'&&S.view==='dashboard'){mv.g.push(ghost(m.top,{x:0,y:0,w:W,h:m.th}));$('.win',m.top).style.visibility='hidden';add(m.top,along('Y',coast(m.th,12).map(v=>v-m.th)),PAN)}
 else if(m.how==='page'&&SHOWN.v==='dashboard'){const h=even(boxOf($('.top')).h);[...$('.top').children].forEach(e=>{if(!e.matches('.win'))add(e,along('Y',coast(-h,12)),PAN)})}
 document.body.classList.add('mv');MOVE=mv;mv.a[0].onfinish=()=>{if(MOVE===mv)endMove()}}
