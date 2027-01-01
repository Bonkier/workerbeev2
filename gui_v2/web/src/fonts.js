const ASKED={};
/* ---------- the letters: a choice of fonts, each as wide as WorkerBee Pixel, so every page keeps its measures ---------- */
const PROBE='Skill swaps Retries on defeat Pack Search hunts the pack on this floor Start Mirror Dungeon Settings Convert enkephalin to modules';
const WEB={Roman:["'Jacquard 12'","'Jacquard 24'"],Street:["'Jersey 15'","'Jersey 25'"]};
const FONTS=[['WorkerBee Pixel','The pixel letters drawn for WorkerBee.',{f:'Pix'}],
 ['WorkerBee Roman','Fancy letters, like in an old book.',{f:'Roman',web:'Roman',f40:"Figures,'Jacquard 12'",s40:42.55,s50:42.55,s60:85.1,f60:'Figures',fl:"'Jacquard 24'",s70:86.96,s80:86.96,s100:130.44}],
 ['WorkerBee Street','Narrow and tall, like a street sign.',{f:'Street',z:1.4,web:'Street',f40:"'Jersey 15'",s40:55.56,s50:55.56,s60:83.33,f60:"'Jersey 25'",fl:"'Jersey 25'",s70:83.33,s80:111.1,s100:138.9}],
 ['Segoe UI','The plain letters Windows uses.',{f:"'Segoe UI'",fit:1}],
 ['Your own','Any font on this PC. Just type its name.',null]];
const pen=document.createElement('canvas').getContext('2d'),runs=(f,b='',t=PROBE)=>{pen.font=`${b}20px ${f}`;return pen.measureText(t).width};
/* a name nobody knows falls back, and runs exactly as wide as what it falls back to */
const known=n=>!!n&&['monospace','serif'].some(g=>runs(`"${n.replace(/["\\]/g,'')}",${g}`)!==runs(g));
const own=()=>{const n=(S.set.ownfont||'').trim();return known(n)?{f:`"${n.replace(/["\\]/g,'')}"`,fit:1}:null};
let WORN=FONTS[0][2];
const zOf=x=>x.fit?clamp(runs('Pix')/runs(x.f+',Pix'),.7,1.3):x.z||1;
const PLAIN={f:"'Segoe UI'",fit:1};
function letters(){const x=(FONTS.find(f=>f[0]===S.set.font)||FONTS[0])[2]||own();if(x)WORN=x;/* Vietnamese stacks its marks too high for the pixel letters */const w=LANG&&LANG.code==='vi'&&!WORN.fit?PLAIN:WORN,far=LANG&&LETTERS[LANG.code]?','+LETTERS[LANG.code]:'',z=zOf(w),zb=w.fit?clamp(runs('Pix','700 ')/runs(w.f+',Pix','700 '),.7,1.4):z,web=!w.web||WEB[w.web].every(n=>known(n.slice(1,-1))),r=document.documentElement.style;
 if(!web&&!ASKED[w.web]){ASKED[w.web]=1;Promise.all(WEB[w.web].map(n=>document.fonts.load('40px '+n))).then(()=>{letters();draw()}).catch(()=>{})}
 const set=(k,v)=>r.setProperty('--'+k,v),fam=f=>f+','+w.f+',Pix'+far+',monospace',h=(k,z)=>w[k]&&web?w[k]:+k.slice(1)*z;
 set('f',w.f+',Pix'+far+',monospace');set('s20',20*z+'px');set('s30',30*zb+'px');['s40','s50','s60','s70','s80','s100'].forEach(k=>set(k,h(k,zb)+'px'));
 /* the name on the Dashboard is as wide as the menu below it */
 if(w===PLAIN){const k=zOf(WORN);['s70','s80','s100'].forEach(s=>set(s,(WORN[s]||+s.slice(1)*k)+'px'))}
 else if(w.fit){const t='WorkerBee',n=clamp(runs('Pix','700 ',t)/runs(w.f+',Pix','700 ',t),.6,1.4);['s70','s80','s100'].forEach(k=>set(k,+k.slice(1)*n+'px'))}
 set('f40',fam(web&&w.f40||w.f));set('f60',fam(web&&w.f60||w.f));set('fl',w===PLAIN&&!WORN.fit?`${WORN.fl||WORN.f},Pix`:fam(web&&w.fl||w.f));set('w40',web&&w.f40?400:700)}
const fontRow=()=>`<div class="line fonts">${FONTS.map(([n,m,x])=>{const f=x||own(),on=S.set.font===n;return `<span class="pick${on?' on':''}" ${C('fo'+n,n==='Your own'?ownTxt():m,'set set.font='+n)}><span style="${f?`font-family:${esc(f.f)},Pix;font-size:${20*zOf(f)}px`:''}">${n}</span></span>`}).join('')}</div>${S.set.font==='Your own'?`<div class="line"><span class="auto"><input class="fld" data-in="ownfont" placeholder="Name of a font on this PC..." value="${esc(S.set.ownfont)}" spellcheck="false" autocomplete="off" ${C('in-ownfont',ownTxt())}>${guess()?`<i class="rest"><u>${esc(S.set.ownfont)}</u>${esc(guess().slice(S.set.ownfont.length))}</i><span class="key"${act('fillfont')}>Tab</span>`:''}</span></div>`:''}`;
/* the first name on this PC that goes on from what is typed */
let HAVE=null,GUESS=false;
const guess=()=>{const t=S.set.ownfont;if(!GUESS||!t.trim())return'';HAVE=HAVE||D.fonts.filter(known);const n=HAVE.find(n=>n.toLowerCase().startsWith(t.toLowerCase()));return n&&n.length>t.length?n:''};
const ownTxt=()=>{const n=(S.set.ownfont||'').trim(),x=own(),g=guess();return !n?'Type the name of a font on this PC, like Georgia. Pressing Tab completes the name.':g?`Press Tab to fill in ${g}.`:x?`${n} it is! It's shown at ${Math.round(20*zOf(x))} px, so everything still fits.`:`There's no font called "${n}" on this PC, so the old one stays.`};
['400 20px Roman','700 20px Roman','400 28px Street','700 28px Street','20px Figures'].forEach(f=>document.fonts.load(f,'Aa1'));
