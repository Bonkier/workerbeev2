/* ---------- the language ----------
   The page is written in English, and its logic goes by the English words. What it shows is looked up right before it is
   measured: a whole text, else its lines, else its sentences. The app brings the table (gui_v2/lang.py reads the same one).
   In a table {0} is a name or a number that stays, {0:t} one that is looked up too, {0:n} a number, {0:x} a name somebody typed, {0:e} what an error says, {0:k} one the page knows, {0:l} a row with "; " in it,
   "run(s)" run or runs. Rows of known words and "Name: known text" need no key of their own.
   A translation picks a word by a number with {0|one|other} and keeps in [brackets] what goes where room is short. */
let LANG=null,NAMED=null;
/* the languages there are, and the letters Windows has for those the page's own fonts can't write */
const TONGUES={en:'English',de:'Deutsch',es:'Espa\u00f1ol',fr:'Fran\u00e7ais',pl:'Polski',pt:'Portugu\u00eas (Brasil)',ru:'\u0420\u0443\u0441\u0441\u043a\u0438\u0439',tr:'T\u00fcrk\u00e7e',vi:'Ti\u1ebfng Vi\u1ec7t',ja:'\u65e5\u672c\u8a9e',ko:'\ud55c\uad6d\uc5b4','zh-Hans':'\u7b80\u4f53\u4e2d\u6587','zh-Hant':'\u7e41\u9ad4\u4e2d\u6587'};
const LETTERS={vi:"'Segoe UI'",ja:"'Yu Gothic UI'",ko:"'Malgun Gothic'",'zh-Hans':"'Microsoft YaHei UI'",'zh-Hant':"'Microsoft JhengHei UI'"};
const FORM={ru:n=>n%10===1&&n%100!==11?0:n%10>1&&n%10<5&&(n%100<12||n%100>14)?1:2,pl:n=>n===1?0:n%10>1&&n%10<5&&(n%100<12||n%100>14)?1:2,fr:n=>n<2?0:1,pt:n=>n<2?0:1};
const ORD=/^(\d+)(st|nd|rd|th)$/,CLOCK=/^\d+:\d\d(:\d\d)?$/,ROW=/^F?\d+(, F?\d+)* and F?\d+$/,SPAN=/^<?\d+[dhms]( \d+[hms])*$/,PCT=/^\d+%$/,BIG=/^[+\-]?\d[\d,]*( \/ \d[\d,]*)?$/;
const quoted=s=>s.replace(/[.*+?^${}()|[\]\\]/g,'\\$&');
function speak(l){NAMED=NAMED||new Set([...Object.values(D.packs),...D.nart,...D.keywords,...D.aff,...D.sinners.map(s=>s[0]),...D.graces.map(g=>g.n),...D.presets.map(p=>p.name),...Object.values(D.psearch).flat().map(p=>p[0]),...D.names.flatMap(g=>g[1])]);NAMED.delete('Gift');
 if(!l||!l.text){LANG=null;return}
 const whole=new Map(),forms=[];
 for(const k in l.text){if(!/\{\d|\(e?s\)/.test(k)){whole.set(k,l.text[k]);continue}
  const slots=[],bits=k.split(/(\{\d+(?::\w)?\}|\(e?s\))/),dry=bits.filter(b=>!/^(\{\d.*\}|\(e?s\))$/.test(b));
  const re=bits.map(b=>{if(/^\(e?s\)$/.test(b))return `(?:${b.slice(1,-1)}|\\(s\\))?`;const m=b.match(/^\{(\d+)(?::(\w))?\}$/);if(!m)return quoted(b);slots.push([m[1],m[2]]);return m[2]==='n'?'([+\\-]?[\\d.,?]+)':m[2]==='e'?'([^]+)':'((?:(?![.!?] [A-Z0-9]).)+?)'}).join('');
  forms.push({re:RegExp('^'+re+'$'),slots,to:l.text[k],by:dry.reduce((a,b)=>b.length>a.length?b:a,''),n:dry.join('').length,ends:/\{\d+(:n)?\}$/.test(k),list:/:l\}/.test(k)})}
 forms.sort((a,b)=>b.n-a.n);LANG={...l,whole,forms,known:new Map()}}
/* got: what a slot holds, as it came and as it is shown */
const fill=(to,got)=>to.replace(/\{(\d+)((?:\|[^|{}]*)+)?\}/g,(_,i,c)=>{if(!c)return got[i][1];const l=c.slice(1).split('|'),n=+got[i][0].replace(/[^\d]/g,'');return l[Math.min(l.length-1,(FORM[LANG.code]||(n=>n===1?0:1))(n))]});
const asUnit=t=>ORD.test(t)?fill(LANG.ord,[Array(2).fill(t.match(ORD)[1])]):SPAN.test(t)?t.replace(/ /g,LANG.join).replace(/(\d+)([dhms])/g,(_,n,u)=>n+LANG.units[u]):ROW.test(t)?t.replaceAll(', ',LANG.comma).replace(' and ',LANG.and):PCT.test(t)?LANG.percent.replace('{0}',t.slice(0,-1)):BIG.test(t)&&t.includes(',')?t.replace(/,(?=\d{3}(?!\d))/g,LANG.group):CLOCK.test(t)?t:null;
function lookUp(t){const w=LANG.whole.get(t);if(w!=null)return w;const u=asUnit(t);if(u)return u;if(NAMED.has(t))return null;
 const l=LANG.forms.some(f=>f.list&&f.re.test(t))?null:byRow(t,'; ',LANG.semi);if(l!=null)return l;const stop=/[^.]\.$/.test(t);
 for(const f of LANG.forms){if(!t.includes(f.by))continue;let m=t.match(f.re),end='';if(!m)continue;
  /* the full stop behind a number or a name is not a part of it */
  if(stop&&f.ends&&!NAMED.has(m.at(-1))){m=t.slice(0,-1).match(f.re);end=LANG.stop}
  if(f.slots.some(([,k],j)=>k==='k'&&!NAMED.has(m[j+1])))continue;const got={};f.slots.forEach(([i,k],j)=>{const v=m[j+1];got[i]=[v,k==='t'||k==='l'?T(v):asUnit(v)||v]});return fill(f.to,got)+end}
 if(stop){const n=t.slice(0,-1),r=NAMED.has(n)?n:lookUp(n);if(r!=null)return r+LANG.stop}
 return byName(t)??byRow(t,/, (?!no (?:fuse|sell))/,LANG.comma)}
function byName(t){const i=t.indexOf(': ');if(i<0||!NAMED.has(t.slice(0,i)))return null;const r=lookUp(t.slice(i+2));return r==null?null:t.slice(0,i)+LANG.colon+r}
function byRow(t,by,glue){const dot=t.at(-1)==='.',s=(dot?t.slice(0,-1):t).split(by);if(s.length<2)return null;const r=s.map(x=>NAMED.has(x)?x:lookUp(x));return !r.includes(null)&&r.some((x,i)=>x!==s[i])?r.join(glue)+(dot?LANG.stop:''):null}
/* as many sentences at once as there is a translation for */
function bySentence(t){const s=t.split(/(?<=[.!?]) (?=[A-Z0-9"'(])/),out=[];if(s.length<2)return null;let hit=false;
 for(let i=0;i<s.length;){let j=s.length,r=null;for(;j>i;j--){if(i===0&&j===s.length)continue;r=lookUp(s.slice(i,j).join(' '));if(r!=null)break}if(r==null)out.push(s[i++]);else{hit=true;out.push(r);i=j}}
 return hit?out.join(LANG.join):null}
function T(t){if(!LANG||!t)return t;let r=LANG.known.get(t);if(r!=null)return r;if(LANG.known.size>8000)LANG.known.clear();const[,a,b,c]=t.match(/^(\s*(?::\s+)?)([^]*?)(\s*)$/);
 r=b?lookUp(b)??(b.includes('\n')?b.split('\n').map(T).join('\n'):bySentence(b)??(b.startsWith('- ')?'- '+T(b.slice(2)):null)):null;r=r==null?t:a.replace(': ',LANG.colon)+r+c;r=r.replaceAll(AND,LANG.and);LANG.known.set(t,r);return r}
/* the texts of what was just drawn. A label that loses a part where room is short is one text, and so is one with coloured letters */
const GOES='i.w,i.hw,i.hn,i.cw',DYED='i.jr,i.jw',AS_IS='.logo,.lg,.cd,.key,pre,[data-raw]';
const dye=h=>h.replace(/Joll(y|)/,w=>[...w].map((c,i)=>`<i class="${i%2?'jw':'jr'}">${c}</i>`).join(''));
function tongue(root){if(!LANG||!root)return;const done=new Set(),turn=n=>{if(done.has(n)||!n.data.trim()||n.parentElement.closest(AS_IS))return;const r=T(n.data);if(r!==n.data)n.data=r};
 $$('[placeholder]',root).forEach(e=>{e.placeholder=T(e.placeholder)});
 $$(GOES+','+DYED,root).forEach(e=>{if(done.has(e)||e.closest(AS_IS))return;const dyed=e.matches(DYED),kin=n=>n&&(n.nodeType===3||n.nodeType===1&&n.matches(dyed?DYED:GOES));
  let a=e;while(kin(a.previousSibling))a=a.previousSibling;const l=[a];while(kin(l.at(-1).nextSibling))l.push(l.at(-1).nextSibling);l.forEach(n=>done.add(n));
  const alone=l.filter(n=>n.textContent.trim()).length<2,t=l.map(n=>n.nodeType===1&&!dyed&&!alone?`[${n.textContent}]`:n.textContent).join(''),r=T(t);
  if(alone){l.forEach(n=>{n=n.nodeType===3?n:n.firstChild;if(n&&n.data.trim())n.data=T(n.data)});return}
  if(r===t){if(!dyed)l.forEach(n=>{if(n.nodeType===3){done.delete(n);turn(n)}else if(n.firstChild)n.firstChild.data=T(n.firstChild.data)});return}
  const box=document.createElement('template');box.innerHTML=dyed?dye(esc(r)):esc(r).replace(/\[(.*?)\]/g,`<i class="${e.className}">$1</i>`);l[0].before(box.content);l.forEach(n=>n.parentNode.removeChild(n))});
 const w=document.createTreeWalker(root,NodeFilter.SHOW_TEXT),l=[];while(w.nextNode())l.push(w.currentNode);l.forEach(n=>{if(!done.has(n.parentElement))turn(n)})}
