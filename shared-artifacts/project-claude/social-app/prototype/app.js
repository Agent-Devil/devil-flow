'use strict';
const $=id=>document.getElementById(id);
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const ic=(n,c='')=>`<svg class="i ${c}" viewBox="0 0 24 24" aria-hidden="true">${ICONS[n]||''}</svg>`;
const rs=n=>'₹'+Number(n).toLocaleString('en-IN');
const KEY='devil-circle-1';
let S=null,tab='today',held=0,cat='all',q='',mine=false,shown={},story=null,storyT=0,quote=null,photo='',typing='',speech=null,undoTo=null,sheetFor=null;

// ---------- saving ----------
function load(d){
  try{S=d?.v?d:JSON.parse(localStorage.getItem(KEY))}catch{S=null}
  if(S?.v===1)S=upgrade(S);if(S?.v!==2)S=seed();S.away??={};S.carry??={};S.qs??=[];if(!S.prs){const n=seed();S.prs=n.prs;S.learn={};S.prac={};for(const p of STAFF)if(!S.read[p]){S.read[p]=n.read[p];S.seen[p]=[];const h=by(S.servers,'hq');if(h)h.who[p]=[]}Object.assign(S.apps.github,{on:n.apps.github.on,who:'all'})}if(!S.per){const n=seed();for(const k of['per','boards','topics','kept','nohide'])S[k]=n[k];S.side='work';for(const p of STAFF)Object.assign(S.read[p],n.read[p],S.read[p])}sync();
}
// The first version had group chats and no servers. Keep what the person already wrote.
function upgrade(o){const n=seed();for(const k of['me','look','seen','read','drafts','asks','tasks','posts','stories'])if(o[k])n[k]=o[k];
  n.n=Math.max(n.n,o.n||0);n.log=o.log||n.log;for(const c of o.chats||[]){const x=by(n.chats,c.id);if(x)x.msgs=c.msgs;else n.chats.push(c)}return n}
function save(){try{localStorage.setItem(KEY,JSON.stringify(S))}catch{}}

// ---------- small helpers ----------
const P=id=>PEOPLE[id]||FRIENDS[id]||PEOPLE.devil, first=id=>P(id).name.split(' ')[0];
const face=(id,c='')=>`<span class="face ${c}">${faceSvg(id)}</span>`;
const by=(arr,id)=>arr.find(x=>x.id===id);
const nid=p=>p+(++S.n);
const app=id=>by(APPS,id);
const ago=t=>{const m=Math.max(0,Math.round((Date.now()-t)/6e4));return m<1?'now':m<60?m+' min':m<1440?Math.floor(m/60)+' h':Math.floor(m/1440)+' d'};
const clock=t=>new Date(t).toLocaleTimeString('en-IN',{hour:'numeric',minute:'2-digit'});
const day=t=>{const d=new Date(t),n=new Date(),y=new Date(n-864e5);return d.toDateString()===n.toDateString()?'Today':d.toDateString()===y.toDateString()?'Yesterday':d.toLocaleDateString('en-IN',{day:'numeric',month:'long'})};
const pic=(p,alt='')=>p?`<div class="pic">${SCENES[p]||`<img src="${esc(p)}" alt="${esc(alt)}">`}</div>`:'';
// `x` ties an entry to a server, request or task, so only people who may see that also see the entry.
const log=(text,x={})=>S.log.unshift({by:S.me,t:Date.now(),text,...x});

// ---------- servers, roles and who may see what ----------
const srv=id=>by(S.servers,id), inSrv=(s,p=S.me)=>!!s?.who[p], mySrvs=()=>S.servers.filter(s=>inSrv(s));
const isLead=(s,p=S.me)=>!!s?.who[p]?.includes('lead');
const rolesOf=(s,p)=>s.roles.filter(r=>r.id!=='all'&&s.who[p]?.includes(r.id));
const rank=(s,p=S.me)=>{const i=s.roles.findIndex(r=>s.who[p]?.includes(r.id));return i<0?s.roles.length-1:i};
function can(s,k,p=S.me){
  if(!inSrv(s,p))return false;if(P(p).outside&&k!=='post')return false;
  return isLead(s,p)||s.roles.some(r=>(r.id==='all'?!P(p).outside:s.who[p].includes(r.id))&&r.can[k]);
}
function seesRoom(s,c,p){const w=s.who[p];return !!w&&(w.includes('lead')||(P(p).outside?!!c.part:!c.see||c.see.some(r=>w.includes(r))))}
function canSay(c,p=S.me){if(c.per&&!c.icon)return c.who.includes(p)&&isPal(c.who[0],c.who[1]);if(!c.srv)return c.who.includes(p);const s=srv(c.srv);
  return c.who.includes(p)&&can(s,'post',p)&&(isLead(s,p)||!c.say||c.say.some(r=>s.who[p].includes(r)))}
// Rooms hold no member list of their own: it always follows from the roles.
function sync(){for(const c of S.chats)if(c.srv){const s=srv(c.srv);c.who=s?Object.keys(s.who).filter(p=>seesRoom(s,c,p)):[];c.outside=c.who.some(p=>P(p).outside)}}
const roomsOf=s=>S.chats.filter(c=>c.srv===s.id&&c.who.includes(S.me));
const level=(p=S.me)=>P(p).access, isOwner=()=>level()==='owner';
const canMake=()=>S.make==='all'||isOwner()||(S.make==='leads'&&level()==='manager');
// Changing a role or a person: only below your own place in the list, never yourself.
const canRole=(s,r)=>can(s,'roles')&&r.id!=='lead'&&(isLead(s)||s.roles.indexOf(r)>rank(s));
const canHand=(s,p,r)=>can(s,'roles')&&p!==S.me&&r.id!=='all'&&!!r.out===!!P(p).outside&&(isLead(s)||(s.roles.indexOf(r)>rank(s)&&rank(s,p)>rank(s)&&Object.keys(r.can).every(k=>!r.can[k]||can(s,k))));
const canDrop=(s,p)=>p!==S.me&&(isLead(s)||(can(s,'people')&&rank(s,p)>rank(s)));

// Who may say yes comes only from the company's rules, never from a server role.
function deciders(kind,n,maker){
  const r=RULES[kind==='other'&&n?'money':kind]||RULES.other,l=r.bands.find(b=>(n||0)<=b[0])[1].filter(p=>p!==maker);
  return l.length?l:[BACKUP].filter(p=>p!==maker);
}
const mayDecide=x=>x.status==='wait'&&x.who===S.me&&x.from!==S.me&&['owner','manager'].includes(level());
const seesAsk=x=>!!x&&(x.from===S.me||x.who===S.me||isOwner()||S.chats.some(c=>c.srv&&c.who.includes(S.me)&&c.msgs.some(m=>m.ask===x.id)));
const seesTask=t=>!t.chat||t.who===S.me||t.by===S.me||!!by(S.chats,t.chat)?.who.includes(S.me);
const seesPost=p=>(!p.srv||inSrv(srv(p.srv)))&&(!p.ask||seesAsk(by(S.asks,p.ask)));
const posts=()=>S.posts.filter(seesPost);
const audience=p=>STAFF.filter(x=>x!==p.by&&(!p.srv||inSrv(srv(p.srv),x)));
const seesLog=l=>(!l.srv||inSrv(srv(l.srv))||isOwner())&&(!l.ask||seesAsk(by(S.asks,l.ask)))&&(!l.task||!by(S.tasks,l.task)||seesTask(by(S.tasks,l.task)));
const appFor=id=>S.apps[id].on&&(S.apps[id].who==='all'||isOwner()||(S.apps[id].who==='leads'&&level()==='manager'));
const waits=()=>S.asks.filter(a=>a.who===S.me&&a.status==='wait').sort((a,b)=>a.t-b.t);
const stuck=()=>S.tasks.filter(t=>seesTask(t)&&(t.stuck||t.wait)&&t.st!=='done');
const myChats=()=>S.chats.filter(c=>c.who.includes(S.me)).sort((a,b)=>lastT(b)-lastT(a));
const lastT=c=>c.msgs.length?c.msgs[c.msgs.length-1].t:c.t||0;
const unread=c=>c.msgs.filter(m=>m.by!==S.me&&m.t>(S.read[S.me][c.id]||0)).length;
const other=c=>c.who.find(p=>p!==S.me)||S.me;
const cname=c=>c.name||P(other(c)).name;
const cface=(c,k='')=>c.icon?`<span class="face g ${k}">${ic(c.icon)}</span>`:face(other(c),k);
function dm(a,b){
  const id=[a,b].sort().join('-');let c=by(S.chats,id);
  if(!c){c={id,who:[a,b],msgs:[],t:Date.now()};
    if(b==='devil')c.msgs.push({id:nid('m'),by:'devil',t:Date.now(),text:'Hi '+first(a)+'. Ask me what is waiting, what is stuck, or who is doing what. I can also hand out a task: try "Ask Suresh to count the jars".'});
    S.chats.push(c)}
  return c;
}
function put(c,m){const x={id:nid('m'),t:Date.now(),by:S.me,...m};c.msgs.push(x);return x}
let toastT;
function toast(text,undo){
  clearTimeout(toastT);$('toast').innerHTML=`<div><span>${esc(text)}</span>${undo?'<button data-do="undo">Undo</button>':''}</div>`;
  toastT=setTimeout(()=>{$('toast').innerHTML='';undoTo=null},undo?6500:2800);
}
const keep=()=>undoTo=JSON.stringify(S);

// ---------- moving around ----------
const route=()=>{const h=location.hash.slice(1)||'chats',i=h.indexOf('-');return i<0?[h,'']:[h.slice(0,i),h.slice(i+1)]};
function go(h){closeOver();if(route().filter(Boolean).join('-')!==h)location.hash=h;else draw()}
function back(){if(trail.length>1)history.back();else{location.hash={chat:chatBy(route()[1])?.per?'pchats':'chats',apps:'org',app:'apps',stats:'chats',ask:'work',task:'work',srv:'chats-'+route()[1],role:'srv-'+route()[1].split('.')[0],room:'srv-'+(by(S.chats,route()[1])?.srv||''),newsrv:'chats',rules:'org',bell:S.side==='me'?'mine':'work',me:S.side==='me'?'mine':'work'}[route()[0]]||'home'}}
// The pages opened so far, so the phone's own Back button and ours agree.
const trail=[location.hash];
addEventListener('hashchange',()=>{if(trail.length>1&&trail[trail.length-2]===location.hash)trail.pop();else trail.push(location.hash)});
// Two sides, five buttons each. The middle one is the side's own main page.
const SIDES={work:[['chats','message-circle','Chats'],['stats','chart-column','Analytics'],['work','briefcase','Work'],['home','newspaper','News'],['org','building-2','Organisation']],
  me:[['pchats','message-circle','Chats'],['status','circle-dashed','Status'],['mine','user','Personal'],['share','share-2','Share'],['pals','users','People']]};
const ROOTS=[...SIDES.work,...SIDES.me].map(x=>x[0]);
const sideOf=(r,id)=>r==='chat'?(chatBy(id)?.per?'me':'work'):SIDES.me.some(x=>x[0]===r)?'me':['bell','me'].includes(r)?S.side:'work';
function flip(){const to=S.side==='work'?'me':'work',r=route()[0];S.flipped=1;S.side=to;go(['chats','pchats'].includes(r)?SIDES[to][0][0]:SIDES[to][2][0]);toast(to==='me'?'Personal. Your company cannot see this side.':'Back at work')}
const flipBar=()=>`<div class="flip"><button class="${S.side==='work'?'on':''}" data-do="side" data-id="work">${ic('briefcase','s')}Work</button><button class="${S.side==='me'?'on':''}" data-do="side" data-id="me">${ic('user','s')}Personal</button></div>`;
let lastRoute='';

// ---------- pieces ----------
const appTag=id=>app(id)?`<span class="badge">${ic('plug')}${esc(app(id).name)}</span>`:'';
function askCard(a,full){
  if(!a)return'';
  const state={wait:'',yes:`Approved by ${first(a.done||a.who)}`,no:`Turned down by ${first(a.done||a.who)}`}[a.status];
  return `<div class="card"><button data-do="go" data-id="ask-${a.id}" style="display:block;width:100%">
   <span class="row small soft">${face(a.from,'m')}<span class="grow">${esc(P(a.from).name)} asks ${a.who===S.me?'you':first(a.who)}</span>${ago(a.t)}</span>
   <h3 style="margin-top:9px">${esc(a.title)}</h3>${a.amount?`<div class="money">${rs(a.amount)}</div>`:''}
   ${full&&a.warn?`<div class="warn row" style="align-items:flex-start">${ic('triangle-alert','s')}<span class="small">${esc(a.warn)}</span></div>`:''}</button>
   ${state?`<div class="chk b">${ic(a.status==='yes'?'check-check':'x','s')}<span>${state}${a.why?': '+esc(a.why):''}</span></div>`:
     a.who===S.me?`<div class="btns"><button class="btn go" data-do="yes" data-id="${a.id}">Approve</button><button class="btn" data-do="no" data-id="${a.id}">Turn down</button></div>`:
     `<div class="chk soft">${ic('clock','s')}Waiting for ${first(a.who)}</div>`}</div>`;
}
const ST={todo:'To do',doing:'Doing',done:'Done'};
function taskCard(t){
  return `<div class="card"><button data-do="go" data-id="task-${t.id}" style="display:block;width:100%"><h3>${esc(t.title)}</h3>
  ${t.stuck&&t.st!=='done'?`<div class="chk">${ic('triangle-alert','s')}<span>${esc(t.stuck)}</span></div>`:''}
  <div class="row small soft" style="margin-top:10px">${face(t.who,'m')}<span class="grow cut">${t.who===S.me?'You':esc(P(t.who).name)}</span>${ago(t.t)}</div></button></div>`;
}
const says=(m)=>`${shown[m.id]&&m.en?esc(m.en):esc(m.text)}${m.en?`<br><button class="link" data-do="lang" data-id="${m.id}">${shown[m.id]?'Show '+m.lang:'See in English'}</button>`:''}`;

function postHtml(p,open){
  const liked=p.likes.includes(S.me);let body='';
  if(p.pic&&p.kind!=='x')body+=`<button class="pic" data-pic="${p.id}" aria-label="Open post">${SCENES[p.pic]||`<img src="${esc(p.pic)}" alt="">`}</button>`;
  if(p.ask)body+=`<div class="pad">${askCard(by(S.asks,p.ask),true)}</div>`;
  if(p.kind==='poll'){const all=p.opts.reduce((n,o)=>n+o[1].length,0);
    body+=`<div class="pad" style="padding-top:12px">${p.opts.map((o,i)=>`<button class="opt ${o[1].includes(S.me)?'on':''}" data-do="vote" data-id="${p.id}" data-i="${i}"><b style="width:${all?o[1].length/all*100:0}%"></b><span>${o[1].includes(S.me)?ic('check','s'):''}<span class="grow">${esc(o[0])}</span>${o[1].length}</span></button>`).join('')}</div>`}
  if(p.kind==='notice'){const ok=p.ack.includes(S.me)||p.by===S.me,all=audience(p),left=all.filter(x=>!p.ack.includes(x));
    body+=`<div class="pad"><div class="card row wrap"><span class="grow small">${all.length-left.length} of ${all.length} have read this${p.by===S.me&&left.length?`<br><span class="soft">Not yet: ${left.map(first).join(', ')}</span>`:''}</span>${ok?(p.by===S.me&&left.length?`<button class="btn q" data-do="remind" data-id="${p.id}">Remind them</button>`:''):`<button class="btn go" data-do="ack" data-id="${p.id}">I have read this</button>`}</div></div>`}
  const tag=p.kind==='notice'?`<span class="badge">${ic('megaphone')}Notice</span>`:p.kind==='thanks'?`<span class="badge">${ic('award')}Thanks</span>`:'';
  const talk=open?p.talk:p.talk.slice(-1);
  return `<article class="post"><div class="row"><button data-do="${P(p.by).bot?'dm':'go'}" data-id="${P(p.by).bot?'devil':'who-'+p.by}" class="row grow">${face(p.by)}<span class="grow"><span class="b">${esc(P(p.by).name)}</span>${p.kind==='thanks'?` <span class="soft">thanked</span> <span class="b">${esc(P(p.to).name)}</span>`:''}<br><span class="small soft">${esc(p.srv?'In '+srv(p.srv).name:P(p.by).role)} · ${ago(p.t)}</span></span></button>${tag}<button class="ib" aria-label="More" data-do="postmenu" data-id="${p.id}">${ic('ellipsis')}</button></div>
  <p>${says(p)}</p>${body}
  ${p.likes.length||p.talk.length?`<div class="count"><span class="grow">${p.likes.length?likeText(p):''}</span>${p.talk.length?`<button data-do="go" data-id="post-${p.id}">${p.talk.length} ${p.talk.length>1?'replies':'reply'}</button>`:''}</div>`:''}
  <div class="acts"><button data-do="like" data-id="${p.id}" class="${liked?'on':''}" aria-pressed="${liked}">${ic('heart')}Like</button><button data-do="go" data-id="post-${p.id}">${ic('message-square')}Reply</button><button data-do="topost" data-id="${p.id}">${ic('list-checks')}Make task</button></div>
  ${talk.length?`<div class="talk">${talk.map(c=>`<div class="say">${face(c.by,'m')}<div><span class="b small">${esc(P(c.by).name)}</span><br>${esc(c.text)}</div></div>`).join('')}</div>`:''}</article>`;
}
const likeText=p=>{const n=p.likes.length,you=p.likes.includes(S.me),o=p.likes.filter(x=>x!==S.me);
  return you?(n===1?'You like this':`You and ${n===2?first(o[0]):n-1+' others'} like this`):n===1?`${first(o[0])} likes this`:`${first(o[0])} and ${n===2?first(o[1]):n-1+' others'} like this`};
const empty=(i,t,s)=>`<div class="empty">${ic(i)}<b>${t}</b>${s}</div>`;
const chatLine=c=>{const m=c.msgs[c.msgs.length-1],n=unread(c);
  return `<button class="line" data-do="go" data-id="chat-${c.id}">${cface(c,'l')}<span class="grow"><span class="row"><span class="b cut grow">${esc(cname(c))}</span><span class="t">${m?ago(m.t):''}</span></span><span class="row"><span class="soft cut grow">${m?(m.by===S.me?'You: ':c.icon?first(m.by)+': ':'')+esc(m.text||'Photo'):'Say hello'}</span>${n?`<span class="n">${n}</span>`:c.outside?`<span class="badge">Partner</span>`:''}</span>${c.srv?`<span class="small soft cut" style="display:block">${esc(srv(c.srv).name)}</span>`:''}</span></button>`};
const logo=a=>`<span class="logo">${esc(a.name.replace(/[^A-Za-z0-9 ]/g,'').split(' ').map(w=>w[0]).join('').slice(0,2).toUpperCase())}</span>`;
const tile=a=>`<button class="tile" data-do="go" data-id="app-${a.id}"><span class="row">${logo(a)}<span class="end">${S.apps[a.id].on?`<span class="badge">${ic('check')}On</span>`:''}</span></span><span class="b">${esc(a.name)}</span><span class="soft">${esc(a.reads)}</span></button>`;

// ---------- screens ----------
const V={
 home(){
  const todays=S.stories.filter(s=>Date.now()-s.t<864e5),seen=S.seen[S.me];
  return {title:'News',html:newsPage(`  <div class="stories"><button class="add" data-do="new" data-id="story"><span class="ring">${`<span class="face g">${ic('camera')}</span>`}</span>Add update</button>${todays.map(s=>`<button class="${seen.includes(s.id)?'old':''}" data-do="story" data-id="${s.id}"><span class="ring">${face(s.by)}</span>${first(s.by)}</button>`).join('')}</div>
  ${waits().length?`<div class="pad" style="padding:0 16px 12px"><button class="card row" data-do="work" data-id="yes">${ic('circle-check-big')}<span class="grow"><b>${waits().length} waiting for your answer</b><br><span class="small soft">Oldest: ${esc(waits()[0].title)}</span></span>${ic('chevron-right')}</button></div>`:''}
  `,posts())}},
 chats(id){
  if(id&&inSrv(srv(id)))return serverHome(srv(id));
  const l=myChats().filter(c=>(cname(c)+c.msgs.map(m=>m.text+(m.en||'')).join(' ')).toLowerCase().includes(q.toLowerCase()));
  return {title:'Chats',html:withRail('',`<label class="find">${ic('search')}<input id="q" placeholder="Search chats" value="${esc(q)}" autocomplete="off"></label>${l.map(chatLine).join('')||empty('search','Nothing found','Try another word.')}
  ${q?'':`<div class="list"><h2>Start a chat</h2></div>${STAFF.filter(p=>p!==S.me&&!S.chats.some(c=>!c.icon&&c.who.includes(p)&&c.who.includes(S.me))).map(p=>`<button class="line" data-do="dm" data-id="${p}">${face(p,'l')}<span class="grow"><b>${esc(P(p).name)}</b><br><span class="soft">${esc(P(p).role)}</span></span></button>`).join('')}`}`)}},
 work(){
  const w=waits(),st=stuck(),segs=[['today','Today'],['you','Progress'],['yes',`Approvals ${w.length||''}`],['stuck',`Stuck ${st.length||''}`],['tasks','Tasks'],['log','Record']].filter(s=>leads()||['today','you','tasks'].includes(s[0]));let h='';
  if(wt==='learn')return{title:'Work',html:workTabs()+learnTab()};
  if(tab==='today')h=todayTab();
  if(tab==='you')h=mineTab();
  if(tab==='yes')h=`<div class="list">${w.map(a=>askCard(a,true)).join('')||empty('circle-check-big','You are all caught up','New requests will show here.')}</div>`;
  if(tab==='stuck')h=`<div class="list">${st.map(t=>`<div class="card"><h3>${esc(t.title)}</h3><div class="chk">${ic('triangle-alert','s')}<span>${esc(promiseLine(t))}</span></div><div class="row small soft" style="margin-top:10px">${face(t.who,'m')}<span>${t.who===S.me?'You have this':esc(P(t.who).name)+' has this'}</span></div>
    <div class="btns">${t.who===S.me?`<button class="btn go" data-do="move" data-id="${t.id}" data-to="done">Mark done</button><button class="btn" data-do="pass" data-id="${t.id}">Pass it on</button>`:`<button class="btn go" data-do="nudge" data-id="${t.id}">Nudge ${first(t.who)}</button><button class="btn" data-do="take" data-id="${t.id}">I will do it</button>`}</div></div>`).join('')||empty('circle-check-big','Nothing is stuck','Work that stops moving shows up here by itself.')}</div>`;
  if(tab==='tasks'){const T=S.tasks.filter(t=>seesTask(t)&&(!mine||t.who===S.me));
    h=`<div class="seg"><button class="${mine?'':'on'}" data-do="mine" data-id="">Everyone</button><button class="${mine?'on':''}" data-do="mine" data-id="1">Only mine</button></div><div class="board">${Object.keys(ST).map(k=>{const l=T.filter(t=>t.st===k);return `<section><h2>${ST[k]} <span class="soft">${l.length}</span></h2>${l.map(taskCard).join('')||'<span class="soft small">Nothing here</span>'}</section>`}).join('')}</div>`}
  if(tab==='log')h=`<div class="note" style="margin-top:12px;border-top:1px solid var(--line)">Everything people decide is written here. No one can edit it.</div>${S.log.filter(seesLog).map(l=>`<div class="log">${face(l.by,'m')}<div><b>${esc(P(l.by).name)}</b><br>${esc(l.text)}<br><span class="small soft">${day(l.t)}, ${clock(l.t)}</span></div></div>`).join('')}`;
  return {title:'Work',html:`${workTabs()}<div class="seg">${segs.map(([k,n])=>`<button class="${tab===k?'on':''}" data-do="tab" data-id="${k}">${n}</button>`).join('')}</div>${h}`}},
 apps(){
  const f=APPS.filter(a=>(cat==='all'||(cat==='on'?S.apps[a.id].on:a.cat===cat))&&(a.name+a.reads+CATS[a.cat][0]).toLowerCase().includes(q.toLowerCase()));
  const on=APPS.filter(a=>S.apps[a.id].on).length;
  const body=cat==='all'&&!q?Object.entries(CATS).map(([k,[n]])=>`<h2>${n}</h2><div class="grid">${f.filter(a=>a.cat===k).map(tile).join('')}</div>`).join(''):`<div class="grid">${f.map(tile).join('')}</div>`;
  return {sub:1,head:'<h1>Apps</h1>',html:`<div class="note">${APPS.length} apps planned, ${on} switched on in this sample. No real account is linked.</div><label class="find">${ic('search')}<input id="q" placeholder="Search apps" value="${esc(q)}" autocomplete="off"></label>
  <div class="seg" style="padding-top:8px">${[['all','All'],['on','Switched on'],...Object.entries(CATS).map(([k,v])=>[k,v[0]])].map(([k,n])=>`<button class="${cat===k?'on':''}" data-do="cat" data-id="${k}">${n}</button>`).join('')}</div>
  <div class="list">${f.length?body:empty('search','No app by that name','A hub can reach thousands more. Search for Zapier.')}</div>`}},
 chat(id){
  const c=chatBy(id);if(!c||!c.who.includes(S.me))return gone();
  let d='';const bot=c.who.includes('devil');
  const html=c.msgs.map((m,i)=>{const me=m.by===S.me,nd=day(m.t),h=nd!==d?`<div class="day">${nd}</div>`:'';d=nd;const r=m.re?by(c.msgs,m.re):null,k=Object.entries(m.like||{});
   return `${h}<div class="msg ${me?'me':''} ${k.length?'has':''}" data-msg="${m.id}">${!me&&c.icon?face(m.by,'m')+'&nbsp;':''}<div class="bub">${!me&&c.icon?`<span class="nm">${esc(P(m.by).name)}${c.srv&&inSrv(srv(c.srv),m.by)&&rolesOf(srv(c.srv),m.by)[0]?` <span class="rt ${rolesOf(srv(c.srv),m.by)[0].tint}">${esc(rolesOf(srv(c.srv),m.by)[0].name)}</span>`:''}</span>`:''}${r?`<span class="quo"><b>${esc(P(r.by).name)}</b><br>${esc(r.text.slice(0,90))}</span>`:''}${m.pic?pic(m.pic):''}${says(m)}${m.ask?askCard(by(S.asks,m.ask)):''}${m.task?taskCard(by(S.tasks,m.task)||{id:'',title:'Removed',who:'devil',st:'done',t:m.t}):''}${m.offer?`<div class="btns"><button class="btn go" data-do="offer" data-id="${m.id}">Yes, do it</button><button class="btn" data-do="nooffer" data-id="${m.id}">No</button></div>`:''}${m.src?`<br><span class="small soft">${esc(m.src)}</span>`:''}<span class="at">${clock(m.t)}${me?ic('check-check'):''}</span>${k.length?`<span class="re">${ic(k[0][1])}${k.length>1?k.length:''}</span>`:''}</div><button class="more" data-do="msgmenu" data-id="${m.id}" aria-label="Message options">${ic('ellipsis','s')}</button></div>`}).join('');
  return {sub:1,head:`<button class="row grow" data-do="${c.icon?'members':c.per?'pal':'go'}" data-id="${c.icon?c.id:c.per?other(c):bot?'chat-'+c.id:'who-'+other(c)}">${cface(c)}<span class="grow"><b class="cut" style="display:block">${esc(cname(c))}</b><span class="small soft cut" style="display:block">${c.outside?'Includes people outside your company':c.srv?esc(srv(c.srv).name)+', '+c.who.length+(c.who.length>1?' people':' person'):c.icon?c.who.map(first).join(', '):c.per?relOf(other(c)):esc(P(other(c)).role)}</span></span></button>`,end:1,
   html:`<div class="wall">${c.per?`<div class="day">${ic('lock','s')} Personal. Your company cannot see this.</div>`:''}${c.outside?`<div class="day">${esc(c.who.filter(p=>P(p).outside).map(first).join(', '))} is from outside your company and sees only the rooms opened to partners.</div>`:''}${html||`<div class="day">${c.srv?'Nothing here yet. Write the first message.':'Say hello to '+esc(first(other(c)))}</div>`}${typing===c.id?`<div class="msg"><div class="bub"><span class="dots"><i></i><i></i><i></i></span></div></div>`:''}</div>`,
   foot:!canSay(c)?`<div class="bar soft" style="text-align:center;padding:16px">${c.per?'You are not connected any more.':'You can read here. Only some roles can write.'}</div>`:`<div class="bar">${bot?`<div class="chips">${['What is waiting for me?','What is stuck?','Who is busy?','How much turmeric is left?','Catch me up'].map(x=>`<button data-do="quick" data-id="${x}">${x}</button>`).join('')}</div>`:''}<div id="quo"></div><div class="type"><button class="ib" data-do="photo" aria-label="Add a photo">${ic('image')}</button><textarea id="say" rows="1" placeholder="${bot?'Ask Devil':c.per?'Message':'Message, or type @Devil to ask'}" aria-label="Message"></textarea>${mic('say')}<button class="ib snd" data-do="send" aria-label="Send">${ic('send')}</button></div></div>`}},
 ask(id){
  const a=by(S.asks,id);if(!a||!seesAsk(a))return gone();const c=a.chat&&by(S.chats,a.chat);
  return {sub:1,head:'<h1>Request</h1>',html:`<div class="list"><div class="row">${face(a.from,'l')}<div class="grow"><b>${esc(P(a.from).name)}</b><br><span class="small soft">asked ${a.who===S.me?'you':esc(P(a.who).name)} ${ago(a.t)==='now'?'just now':ago(a.t)+' ago'}</span></div>${appTag(a.app)}</div>
  <div><h1>${esc(a.title)}</h1>${a.amount?`<div class="money" style="font-size:36px">${rs(a.amount)}</div>`:''}</div>${a.pic?`<div style="border-radius:16px;overflow:hidden">${pic(a.pic)}</div>`:''}
  ${a.facts?.length?`<div class="card"><dl style="margin:0">${a.facts.map(f=>`<dt>${esc(f[0])}</dt><dd>${esc(f[1])}</dd>`).join('')}</dl></div>`:''}
  ${a.checks?.length||a.warn||a.bad?`<div class="card"><h2>What Devil checked</h2>${(a.bad?[a.bad]:[]).map(x=>`<div class="chk warn">${ic('triangle-alert','s')}<span>${esc(x)}</span></div>`).join('')}${(a.checks||[]).map(x=>`<div class="chk">${ic('check','s')}<span>${esc(x)}</span></div>`).join('')}${a.warn?`<div class="chk">${ic('triangle-alert','s')}<span>${esc(a.warn)}</span></div>`:''}</div>`:''}
  <div class="card"><h2>What happens after a yes</h2><p style="margin-top:6px">${esc(a.next||'The person who asked is told right away.')}</p></div>
  ${a.status!=='wait'?`<div class="card b">${a.status==='yes'?'Approved':'Turned down'} by ${esc(P(a.done).name)}, ${clock(a.doneT)}${a.why?`<br><span class="soft">${esc(a.why)}</span>`:''}</div>`:''}
  <button class="btn q" data-do="${c&&c.who.includes(S.me)?'go':'dm'}" data-id="${c&&c.who.includes(S.me)?'chat-'+c.id:a.from===S.me?a.who:a.from}">${ic('message-circle','s')}Ask a question first</button></div>`,
  foot:a.status!=='wait'?'':a.who===S.me?`<div class="bar"><div class="btns" style="margin:0 8px"><button class="btn go" data-do="yes" data-id="${a.id}">Approve</button><button class="btn" data-do="no" data-id="${a.id}">Turn down</button></div></div>`:`<div class="bar"><div class="btns" style="margin:0 8px"><button class="btn go" data-do="nudgeask" data-id="${a.id}">Nudge ${first(a.who)}</button></div></div>`}},
 task(id){
  const t=by(S.tasks,id);if(!t||!seesTask(t))return gone();
  return {sub:1,head:'<h1>Task</h1>',html:`<div class="list"><h1>${esc(t.title)}</h1><button class="card row" data-do="pass" data-id="${t.id}">${face(t.who)}<span class="grow"><b>${esc(P(t.who).name)}</b><br><span class="small soft">Tap to give it to someone else</span></span>${ic('chevron-right')}</button>
  <div class="${t.stuck||t.wait?'warn':'card'} row">${ic(t.stuck||t.wait?'hourglass':'clock','s')}<span class="grow">${esc(promiseLine(t))}</span></div>${t.who===S.me&&t.st!=='done'?`<div class="pair"><button class="btn go" data-do="promday" data-id="${t.id}">${t.due?'Change the time':'Say when'}</button><button class="btn" data-do="cant" data-id="${t.id}">I'm stuck</button></div>`:''}${t.from?`<div class="card"><span class="small soft">Made from</span><br>${esc(t.from)}</div>`:''}
  <div><h2>Where it stands</h2><div class="on3">${Object.entries(ST).map(([k,n])=>`<button class="${t.st===k?'on':''}" data-do="move" data-id="${t.id}" data-to="${k}">${n}</button>`).join('')}</div></div>
  ${t.app?`<button class="card row" data-do="go" data-id="app-${t.app}">${logo(app(t.app))}<span class="grow">Lives in <b>${esc(app(t.app).name)}</b></span>${ic('chevron-right')}</button>`:''}
  ${t.who!==S.me&&t.st!=='done'?`<button class="btn go" data-do="nudge" data-id="${t.id}">Nudge ${first(t.who)}</button>`:''}</div>`}},
 post(id){const p=by(S.posts,id);if(!p||!seesPost(p))return gone();
  return {sub:1,head:'<h1>Post</h1>',html:postHtml(p,true),foot:`<div class="bar"><div class="type"><textarea id="say" rows="1" placeholder="Write a reply" aria-label="Reply"></textarea>${mic('say')}<button class="ib snd" data-do="reply" data-id="${p.id}" aria-label="Send">${ic('send')}</button></div></div>`}},
 who(id){if(!PEOPLE[id])return gone();const T=S.tasks.filter(t=>t.who===id&&t.st!=='done'&&seesTask(t)),W=S.asks.filter(a=>a.who===id&&a.status==='wait').length,th=posts().filter(p=>p.kind==='thanks'&&p.to===id);
  return {sub:1,head:'<h1>Profile</h1>',html:`<div class="hero">${face(id,'xl')}<h1>${esc(P(id).name)}</h1><span class="soft">${esc(P(id).role)}</span></div><div class="list">${id!==S.me?`<div class="btns" style="margin:0"><button class="btn go" data-do="dm" data-id="${id}">${ic('message-circle','s')}Message</button>${P(id).outside?'':`<button class="btn" data-do="new" data-id="thanks" data-p="${id}">${ic('award','s')}Thank</button>`}</div>`:''}
  ${P(id).outside?'<div class="card">Works outside your company. Sees only the rooms opened to partners.</div>':`<div class="card row"><span class="grow"><b>${T.length}</b> open tasks</span><span class="grow"><b>${W}</b> answers due</span><span><b>${th.length}</b> thanks</span></div><div class="card"><h2>Servers and roles</h2>${mySrvs().filter(s=>inSrv(s,id)).map(s=>`<button class="pickrow" data-do="go" data-id="chats-${s.id}"><span class="sq">${ic(s.icon,'s')}</span><span class="grow"><b>${esc(s.name)}</b><br><span class="tags">${tags(s,id)}</span></span></button>`).join('')||'<p class="soft">You share no server.</p>'}</div>${T.length?'<h2>Working on</h2>'+T.map(taskCard).join(''):''}`}</div>${posts().filter(p=>p.by===id).map(p=>postHtml(p)).join('')}`}},
 app(id){const a=app(id);if(!a)return gone();const s=S.apps[id],own=isOwner();
  const how={mcp:'A ready-made MCP connector exists. You sign in once with your own login, and Devil asks for the data it needs when it needs it.',hub:'No connector of our own. It goes through a connector hub, which may charge for each action.',own:'Devil.ai has to write this one. It reads and writes through the app\'s own system, with your login.'}[a.route];
  return {sub:1,head:'<h1>App</h1>',html:`<div class="hero">${logo(a)}<h1>${esc(a.name)}</h1><span class="badge">${ROUTE[a.route]}</span></div><div class="list">
  <div class="card"><h2>What it can see</h2><p style="margin-top:5px">${esc(a.reads)}</p></div>
  ${s.on?`<div class="card"><h2>What it may do</h2>${a.does.map((d,i)=>{const lock=d.endsWith('*');return `<div style="margin-top:12px">${esc(d.replace('*',''))}<div class="on3">${[['off','Never'],['ask','Ask first'],['yes','Go ahead']].map(([k,n])=>`<button class="${s.does[i]===k?'on':''}" ${!own||lock&&k==='yes'?'disabled':''} data-do="may" data-id="${id}" data-i="${i}" data-to="${k}">${n}</button>`).join('')}</div>${lock?`<div class="chk small soft">${ic('lock','s')}Always needs a person. This one cannot be undone.</div>`:''}</div>`}).join('')}</div>
  <div class="card"><h2>Who can use it</h2><div class="on3">${[['owner','Owner'],['leads','Managers'],['all','Everyone']].map(([k,n])=>`<button class="${s.who===k?'on':''}" ${own?'':'disabled'} data-do="whouse" data-id="${id}" data-to="${k}">${n}</button>`).join('')}</div>${mySrvs().some(x=>x.apps.includes(id))?`<p class="small soft" style="margin-top:9px">Shared with ${mySrvs().filter(x=>x.apps.includes(id)).map(x=>esc(x.name)).join(', ')}</p>`:''}</div>`:''}
  ${s.on?'':`<div class="card"><h2>What it could do</h2>${a.does.map(d=>`<div class="chk">${ic(d.endsWith('*')?'lock':'check','s')}<span>${esc(d.replace('*',''))}${d.endsWith('*')?', always with a person\'s yes':''}</span></div>`).join('')}</div>`}
  <div class="card"><h2>How it connects</h2><p style="margin-top:5px">${how}</p></div>
  ${own?`<button class="btn ${s.on?'':'go'}" data-do="connect" data-id="${id}">${s.on?'Switch off':'Switch on (sample)'}</button>`:'<div class="soft row">'+ic('lock','s')+'Only the owner can change apps.</div>'}</div>`}},
 search(){const w=q.trim().toLowerCase(),has=s=>String(s).toLowerCase().includes(w);let h='';
  if(w){const sec=(n,l)=>l.length?`<div class="list"><h2>${n}</h2></div>${l.join('')}`:'',ln=(id,f,a,b)=>`<button class="line" data-do="go" data-id="${id}">${f}<span class="grow"><b class="cut" style="display:block">${esc(a)}</b><span class="soft cut" style="display:block">${esc(b)}</span></span></button>`;
   h=sec('People',Object.keys(PEOPLE).filter(p=>!P(p).bot&&has(P(p).name+P(p).role)).map(p=>ln('who-'+p,face(p),P(p).name,P(p).role)))
    +sec('Servers',mySrvs().filter(s=>has(s.name+s.about)).map(s=>ln('chats-'+s.id,`<span class="sq">${ic(s.icon)}</span>`,s.name,s.about)))
    +sec('Requests',S.asks.filter(a=>seesAsk(a)&&has(a.title+JSON.stringify(a.facts||''))).map(a=>ln('ask-'+a.id,face(a.from),a.title,{wait:'Waiting for '+first(a.who),yes:'Approved',no:'Turned down'}[a.status])))
    +sec('Tasks',S.tasks.filter(t=>seesTask(t)&&has(t.title)).map(t=>ln('task-'+t.id,face(t.who),t.title,ST[t.st]+', '+first(t.who))))
    +sec('Messages',myChats().flatMap(c=>c.msgs.filter(m=>has(m.text+(m.en||''))).slice(-4).map(m=>ln('chat-'+c.id,cface(c),cname(c),first(m.by)+': '+m.text))))
    +sec('Posts',posts().filter(p=>has(p.text+(p.en||''))).map(p=>ln('post-'+p.id,face(p.by),P(p.by).name,p.text)))
    +sec('Apps',APPS.filter(a=>has(a.name+a.reads)).slice(0,6).map(a=>ln('app-'+a.id,logo(a),a.name,a.reads)))||empty('search','Nothing found','Try a name, a bill or an app.')}
  return {sub:1,head:'<h1>Search</h1>',html:`<label class="find">${ic('search')}<input id="q" placeholder="People, chats, bills, tasks, apps" value="${esc(q)}" autocomplete="off"></label>${h||`<div class="list"><h2>Try</h2><div class="row wrap">${['Guntur','turmeric','Suresh','lids'].map(x=>`<button class="btn q" data-do="try" data-id="${x}">${x}</button>`).join('')}</div></div>`}`}},
 bell(){const l=S.side==='me'?palAlerts():alerts();return {sub:1,head:'<h1>Alerts</h1>',html:l.map(n=>`<button class="line" data-do="go" data-id="${n.to}">${face(n.by)}<span class="grow">${n.text}<br><span class="small soft">${ago(n.t)==='now'?'Just now':ago(n.t)+' ago'}</span></span></button>`).join('')||empty('bell','No alerts',S.side==='me'?'Friend requests and replies show here.':'You will see requests, replies and thanks here.')}},
 me(){return {sub:1,head:'<h1>You</h1>',html:`<div class="hero">${face(S.me,'xl')}<h1>${esc(P(S.me).name)}</h1><span class="soft">${esc(P(S.me).role)}, Kaveri Spice Works</span></div><div class="list">
  <div class="card"><h2>See the app as someone else</h2><p class="soft small" style="margin:4px 0 8px">Each person sees their own chats and requests. Ask for something as one person, then approve it as another.</p><div class="grid" style="grid-template-columns:repeat(3,1fr)">${STAFF.map(p=>`<button data-do="be" data-id="${p}" style="text-align:center;padding:8px 2px;border-radius:12px;${p===S.me?'background:var(--tint)':''}"><span style="display:grid;place-items:center">${face(p,'l')}</span><b class="small">${first(p)}</b><br><span class="small soft">${esc(P(p).role)}</span></button>`).join('')}</div></div>
  <div class="card"><h2>Which side are you on?</h2><p class="soft small" style="margin:4px 0 0">You can also press and hold the middle button at the bottom.</p>${flipBar()}</div>
  <div class="card"><h2>Look</h2><div class="on3">${[['auto','Like phone'],['light','Light'],['dark','Dark']].map(([k,n])=>`<button class="${S.look===k?'on':''}" data-do="look" data-id="${k}">${n}</button>`).join('')}</div></div>
  <div class="card"><h2>What is real here</h2><div class="chk">${ic('check','s')}<span>Both sides work: chatting, posting, approving, tasks, servers, roles, friends, status and shares, and stay saved on this phone.</span></div><div class="chk">${ic('x','s')}<span>The company, people and records are made up. Replies are written in advance.</span></div><div class="chk">${ic('x','s')}<span>In this sample both sides are saved in one place on this phone. The real app must store them apart. No app, bank or account is linked. Devil answers from fixed rules, not from AI yet.</span></div></div>
  <claude-share hidden><button class="btn q" style="width:100%">Share this prototype</button></claude-share>
  <button class="btn q" data-do="reset">${ic('rotate-ccw','s')}Start the sample again</button></div>`}},
 newsrv(){
  if(!canMake())return{sub:1,head:'<h1>New server</h1>',html:empty('lock','You cannot make a server','Ask the owner, or change who can on the Company page.')};
  const [,,,roles,rooms]=PLANS[plan];
  return {sub:1,head:'<h1>New server</h1>',html:`<div class="list"><label class="f" style="margin:0">Name<input id="ns" placeholder="For example, Hyderabad branch" autocomplete="off"></label>
  <h2>What is it for?</h2>${Object.entries(PLANS).map(([k,[n,x,i]])=>`<button class="card row ${plan===k?'sel':''}" aria-pressed="${plan===k}" data-do="plan" data-id="${k}">${ic(i)}<span class="grow"><b>${n}</b><br><span class="small soft">${x}</span></span>${plan===k?ic('check'):''}</button>`).join('')}
  <div class="card"><h2>You will get</h2><p style="margin:6px 0 8px"><span class="soft">Rooms:</span> ${rooms.map(r=>r[1]).join(', ')}</p><div class="tags">${roles().filter(r=>r.id!=='all').map(tag).join(' ')}</div><p class="small soft" style="margin-top:8px">You start as Lead. You can change all of this later.</p></div>
  <h2>Who is in it?</h2><div class="card">${STAFF.filter(p=>p!==S.me).map(p=>sw(draft.who.includes(p),'inv',`data-id="${p}"`,`<span class="row">${face(p,'m')}<span><b>${esc(P(p).name)}</b><br><span class="small soft">${esc(P(p).role)}</span></span></span>`)).join('')}</div></div>`,
  foot:`<div class="bar"><button class="btn go" style="width:100%" data-do="mksrv">Create server</button></div>`}},
 srv(id){
  const s=srv(id);if(!inSrv(s))return gone();const ps=Object.keys(s.who);
  if(stab==='people')return srvBit(s,`${ps.sort((a,b)=>rank(s,a)-rank(s,b)).map(p=>`<button class="pickrow" data-do="person" data-id="${s.id}" data-p="${p}">${face(p)}<span class="grow"><b>${esc(P(p).name)}</b>${p===S.me?' <span class="soft">(you)</span>':''}<br><span class="tags">${tags(s,p)}</span></span>${ic('chevron-right')}</button>`).join('')}${can(s,'people')?`<button class="btn go" data-do="addppl" data-id="${s.id}">${ic('user-plus','s')}Add people</button>`:''}`);
  if(stab==='roles')return srvBit(s,`<p class="soft">A person can hold more than one role. Someone higher in this list can manage those below.</p>${s.roles.map(r=>`<button class="card row" data-do="go" data-id="role-${s.id}.${r.id}"><span class="grow">${tag(r)}<br><span class="small soft">${r.id==='all'?'Every person from your company in this server':`${ps.filter(p=>s.who[p].includes(r.id)).map(first).join(', ')||'Nobody yet'}`}</span></span>${ic('chevron-right')}</button>`).join('')}${can(s,'roles')?`<button class="btn go" data-do="newrole" data-id="${s.id}">${ic('plus','s')}Make a role</button>`:''}${boundary}`);
  if(stab==='rooms')return srvBit(s,`${roomsOf(s).map(c=>`<button class="card row" data-do="go" data-id="${can(s,'rooms')?'room-':'chat-'}${c.id}">${ic(c.see?'lock':c.icon)}<span class="grow"><b>${esc(c.name)}</b><br><span class="small soft">${c.see?'Seen by '+['Lead',...c.see.map(x=>by(s.roles,x)?.name).filter(Boolean)].map(esc).join(', '):'Seen by everyone here'}${c.part?', and partners':''}</span></span>${ic('chevron-right')}</button>`).join('')}${can(s,'rooms')?`<button class="btn go" data-do="newroom" data-id="${s.id}">${ic('plus','s')}Add a room</button>`:''}`);
  if(stab==='apps')return srvBit(s,`<p class="soft">In this server, Devil uses only the apps shared here. Each person still needs their own access to the app.</p><div class="card">${APPS.filter(a=>S.apps[a.id].on).map(a=>sw(s.apps.includes(a.id),'sapp',`data-id="${s.id}" data-to="${a.id}"`,`<span class="row">${logo(a)}<b>${esc(a.name)}</b></span>`,isLead(s)&&appFor(a.id)?'':'x')).join('')}</div>${isLead(s)?'':'<p class="soft small">Only a Lead can change this.</p>'}`);
  const lead=isLead(s);
  return srvBit(s,`${lead?`<label class="f">Name<input id="rn" value="${esc(s.name)}" autocomplete="off"></label><div class="icons">${SERVER_ICONS.map(i=>`<button class="sq ${s.icon===i?'on':''}" aria-label="${i}" data-do="sicon" data-id="${s.id}" data-to="${i}">${ic(i)}</button>`).join('')}</div>`:`<p>${esc(s.about||'')}</p>`}
   <h2>What happened here</h2>${S.log.filter(l=>l.srv===s.id).slice(0,20).map(l=>`<div class="row" style="align-items:flex-start">${face(l.by,'m')}<span class="grow">${esc(l.text)}<br><span class="small soft">${esc(first(l.by))}, ${day(l.t)} ${clock(l.t)}</span></span></div>`).join('')||'<p class="soft">Changes to people, roles and rooms are written here.</p>'}
   ${s.id==='hq'?'':`<button class="btn q" data-do="leave" data-id="${s.id}">${ic('log-out','s')}Leave this server</button>${lead?`<button class="btn q" data-do="closesrv" data-id="${s.id}">${ic('trash-2','s')}Delete this server</button>`:''}`}`)},
 role(x){
  const [sid,rid]=x.split('.'),s=srv(sid),r=inSrv(s)&&by(s.roles,rid);if(!r)return gone();
  const ok=canRole(s,r),why=r.id==='lead'?'Lead always has everything, so a server can never be locked.':!can(s,'roles')?'Your roles do not let you change roles.':ok?'':'This role is level with yours or above it.';
  const rooms=S.chats.filter(c=>c.srv===s.id&&c.who.includes(S.me)&&(r.id==='lead'||(r.out?c.part:!c.see||c.see.includes(r.id))));
  return {sub:1,head:'<h1>Role</h1>',html:`<div class="list">${ok&&r.id!=='all'?`<label class="f" style="margin:0">Name<input id="rn" value="${esc(r.name)}" autocomplete="off"></label><div class="icons">${TINTS.map(t=>`<button class="sq ${r.tint===t?'on':''}" aria-label="${t}" data-do="tint" data-id="${x}" data-to="${t}"><span class="rt ${t}">Aa</span></button>`).join('')}</div>`:`<div>${tag(r)}</div>`}
  ${why?`<div class="warn row">${ic('lock','s')}<span>${why}</span></div>`:''}
  <h2>What this role may do</h2><div class="card">${Object.entries(PERMS).map(([k,[n]])=>{const no=r.out&&k!=='post'?'Never for people outside your company':ok&&!can(s,k)?'You do not have this yourself':ok?'':'x';return sw(r.can[k],'perm',`data-id="${x}" data-to="${k}"`,n,no)}).join('')}</div>${boundary}
  ${r.id==='all'?'':`<h2>Who has it</h2><div class="card">${Object.keys(s.who).filter(p=>!!r.out===!!P(p).outside).map(p=>sw(s.who[p].includes(r.id),'hand',`data-id="${x}" data-p="${p}"`,`<span class="row">${face(p,'m')}<b>${esc(P(p).name)}</b></span>`,canHand(s,p,r)?'':p===S.me&&can(s,'roles')?'You cannot change your own roles':'x')).join('')||'<span class="soft">Nobody outside your company is here.</span>'}</div>`}
  <h2>Rooms it can see</h2><div class="card">${rooms.map(c=>`<div class="chk">${ic(c.see?'lock':'eye','s')}<span>${esc(c.name)}</span></div>`).join('')||'<span class="soft">None yet</span>'}</div>
  ${ok&&r.id!=='all'?`<button class="btn q" data-do="delrole" data-id="${x}">${ic('trash-2','s')}Delete role</button>`:''}</div>`}},
 room(id){
  const c=by(S.chats,id),s=c&&srv(c.srv);if(!c||!c.who.includes(S.me)||!can(s,'rooms'))return gone();
  const R=s.roles.filter(r=>r.id!=='all'&&r.id!=='lead'&&!r.out),d=k=>`data-id="${id}" data-to="${k}"`;
  return {sub:1,head:'<h1>Room settings</h1>',html:`<div class="list"><label class="f" style="margin:0">Name<input id="rn" value="${esc(c.name)}" autocomplete="off"></label>
  <h2>Who can see it</h2><div class="card">${sw(!c.see,'see',d('*'),'<b>Everyone here from your company</b>')}${sw(true,'see',d('lead'),tag(s.roles[0]),'x')}${c.see?R.map(r=>sw(c.see.includes(r.id),'see',d(r.id),tag(r))).join(''):''}${s.roles.some(r=>r.out)?sw(c.part,'part',d(''),'<b>Partners</b><br><span class="small soft">People outside your company</span>',isLead(s)?'':'Only a Lead can open a room to partners'):''}</div>
  <h2>Who can write</h2><div class="card">${sw(!c.say,'sayw',d('*'),'<b>Everyone who can see it</b>')}${c.say?sw(true,'sayw',d('lead'),tag(s.roles[0]),'x')+R.map(r=>sw(c.say.includes(r.id),'sayw',d(r.id),tag(r))).join(''):''}</div>
  <div class="card"><h2>So right now</h2><p style="margin-top:5px">${c.who.map(first).join(', ')} can see this room.</p></div>
  <button class="btn q" data-do="delroom" data-id="${id}">${ic('trash-2','s')}Delete room</button></div>`}},
 org(){
  return {title:'Organisation',html:`<div class="hero"><span class="logo">KS</span><h1>Kaveri Spice Works</h1><span class="soft">${STAFF.length} people, ${S.servers.length} servers</span><span class="badge">Sample company</span></div><div class="list">
  <button class="card row" data-do="root" data-id="apps">${ic('layout-grid')}<span class="grow"><b>Apps</b><br><span class="small soft">${APPS.filter(a=>S.apps[a.id].on).length} switched on, ${APPS.length} in the store</span></span>${ic('chevron-right')}</button>
  <button class="card row" data-do="go" data-id="rules">${ic('circle-check-big')}<span class="grow"><b>Who may say yes</b><br><span class="small soft">Your approval rules</span></span>${ic('chevron-right')}</button>
  <h2>Servers</h2>${S.servers.filter(s=>inSrv(s)||isOwner()).map(s=>`<div class="card row"><span class="sq">${ic(s.icon)}</span><span class="grow"><b>${esc(s.name)}</b><br><span class="small soft">${Object.keys(s.who).length} people. Led by ${Object.keys(s.who).filter(p=>isLead(s,p)).map(first).join(', ')||'nobody'}</span></span>${inSrv(s)?`<button class="btn q" data-do="go" data-id="chats-${s.id}">Open</button>`:`<button class="btn q" data-do="join" data-id="${s.id}">Join</button>`}</div>`).join('')}
  ${isOwner()&&S.servers.some(s=>!inSrv(s))?'<p class="small soft">You can see that a server exists without being in it. Its rooms stay closed until you join, and its people are told when you do.</p>':''}
  <div class="card"><h2>Who can make a server</h2><div class="on3">${[['owner','Owner'],['leads','Managers'],['all','Everyone']].map(([k,n])=>`<button class="${S.make===k?'on':''}" ${isOwner()?'':'disabled'} data-do="setmake" data-id="${k}">${n}</button>`).join('')}</div></div>
  ${canMake()?`<button class="btn go" data-do="go" data-id="newsrv">${ic('plus','s')}New server</button>`:''}
  <h2>People and access</h2><p class="soft">This is separate from server roles. It is the same list Devil Flow uses.</p><div class="card">${STAFF.map(p=>`<button class="pickrow" data-do="go" data-id="who-${p}">${face(p)}<span class="grow"><b>${esc(P(p).name)}</b><br><span class="small soft">${ACCESS[level(p)][1]}</span></span><span class="badge">${ACCESS[level(p)][0]}</span></button>`).join('')}</div>
  <button class="card row" data-do="go" data-id="sees">${ic('eye')}<span class="grow"><b>What the owner can see</b><br><span class="small soft">The same page for everyone</span></span>${ic('chevron-right')}</button>
  <div class="card"><h2>What the company cannot see</h2>${['Personal chats, status and shares','Who your friends are, even when they work here','Your own list, and when you use the Personal side'].map(x=>`<div class="chk">${ic('lock','s')}<span>${x}</span></div>`).join('')}<p class="small soft" style="margin-top:8px">This is the same for everyone, the owner included.</p></div></div>`}},
 rules(){
  const nm=l=>l.map(first).join(' or ');
  return {sub:1,head:'<h1>Who may say yes</h1>',html:`<div class="list"><p>These rules decide who can approve. Servers and roles cannot change them, so nobody gets to approve a payment by being given a role.</p>
  ${Object.values(RULES).map(r=>`<div class="card"><h3>${r.name}</h3><dl style="margin:8px 0 0">${r.bands.map(([to,l],i)=>`<dt>${to===Infinity?(i?'Above '+rs(r.bands[i-1][0]):'Any amount'):'Up to '+rs(to)}</dt><dd>${nm(l)}</dd>`).join('')}</dl></div>`).join('')}
  <div class="card">${['Nobody can approve their own request.','If Ravi asks and only Ravi could decide, it goes to '+first(BACKUP)+'.','Being able to see a request in a room does not let you answer it.','Every answer is kept in the record.'].map(x=>`<div class="chk">${ic('shield-check','s')}<span>${x}</span></div>`).join('')}</div>
  <p class="soft small">In the real product these rules are set in Devil Flow. You cannot edit them in this sample.</p></div>`}}
,
 stats(id){
  const l=['all',...Object.keys(BOARDS).filter(k=>seesBoard(k))],k=l.includes(id)?id:'all',top=`<div class="seg">${l.map(x=>`<button class="${x===k?'on':''}" data-do="go" data-id="stats${x==='all'?'':'-'+x}">${x==='all'?'Overview':BOARDS[x].name}</button>`).join('')}</div>`;
  if(id&&k==='all')return{title:'Analytics',html:top+empty('lock','You cannot see this board','The owner decides who sees each one.')};
  return {title:'Analytics',html:top+(k==='all'?overview():board(k))}},
 pchats(){
  const l=palChats().filter(c=>(cname(c)+c.msgs.map(m=>m.text).join(' ')).toLowerCase().includes(q.toLowerCase()));
  return {title:'Chats',html:`<label class="find">${ic('search')}<input id="q" placeholder="Search personal chats" value="${esc(q)}" autocomplete="off"></label>${l.map(chatLine).join('')||empty('message-circle',q?'Nothing found':'No personal chats yet',q?'Try another word.':'Add a friend, then say hello.')}`}},
 status(){
  const l=storyList(),mine=l.filter(s=>s.by===S.me),seen=S.seen[S.me],o=l.filter(s=>s.by!==S.me);
  const ln=s=>`<button class="line" data-do="story" data-id="${s.id}"><span class="ring2 ${seen.includes(s.id)?'old':''}">${face(s.by,'l')}</span><span class="grow"><b>${s.by===S.me?'You':esc(P(s.by).name)}</b>${s.to==='close'?` <span class="badge">${ic('star')}Close</span>`:''}<br><span class="soft cut" style="display:block">${esc(s.text)}</span></span><span class="t">${ago(s.t)}</span></button>`;
  const sec=(n,x)=>x.length?`<div class="sec">${n}</div>${x.map(ln).join('')}`:'';
  return {title:'Status',html:`<button class="line" data-do="pform" data-id="status"><span class="ring2 add">${face(S.me,'l')}</span><span class="grow"><b>Add to your status</b><br><span class="soft">Gone after 24 hours. Friends only.</span></span>${ic('camera')}</button>${sec('Yours',mine)}${sec('New',o.filter(s=>!seen.includes(s.id)))}${sec('Seen',o.filter(s=>seen.includes(s.id)))}${l.length?'':empty('circle-dashed','Nothing today','When a friend adds a status it shows here.')}`}},
 mine(){
  const td=S.per.todo[S.me]||[],n=palChats().filter(unread).length,days=palsOf().filter(p=>S.per.days[p]);
  return {title:'Personal',html:`<div class="hero" style="padding-top:18px">${face(S.me,'xl')}<h1>${esc(P(S.me).name)}</h1><span class="soft">${palsOf().length} ${palsOf().length===1?'friend':'friends'}</span></div><div class="list">
  <button class="card row" data-do="root" data-id="pchats">${ic('message-circle')}<span class="grow"><b>${n?n+' new '+(n>1?'chats':'chat'):'No new messages'}</b><br><span class="small soft">From friends and family</span></span>${ic('chevron-right')}</button>
  <div class="card"><h2>My list</h2>${td.map(t=>`<button class="pickrow" role="checkbox" aria-checked="${!!t.done}" data-do="ptick" data-id="${t.id}">${ic(t.done?'square-check':'square')}<span class="grow" ${t.done?'style="text-decoration:line-through;color:var(--soft)"':''}>${esc(t.text)}</span></button>`).join('')||'<p class="soft">Nothing on it. Tap + to add something.</p>'}${td.some(t=>t.done)?'<button class="link" data-do="pclear">Clear finished</button>':''}</div>
  ${days.length?`<div class="card"><h2>Coming up</h2>${days.map(p=>`<div class="pickrow">${face(p,'m')}<span class="grow"><b>${esc(first(p))}</b><br><span class="small soft">${S.per.days[p]}</span></span>${ic('gift')}</div>`).join('')}</div>`:''}
  <div class="card"><h2>This side is yours</h2>${['Your company cannot open it, and neither can its owner.','Work and personal chats never mix, even with the same person.','If you leave the company, this side stays with you.'].map(x=>`<div class="chk">${ic('lock','s')}<span>${x}</span></div>`).join('')}</div></div>`}},
 share(){
  const top=`<div class="seg">${[['mine','My feed'],['friends','Friends'],['all','Everyone'],['loc','Location']].map(([k,n])=>`<button class="${shelf===k?'on':''}" data-do="shelf" data-id="${k}">${n}${k==='loc'&&myLoc()?', on':''}</button>`).join('')}</div>`;
  if(shelf==='loc')return{title:'Share',html:top+locPage()};
  const l=shares(shelf),say={mine:'Everything you shared, and who can see it.',friends:'From you and your friends.',all:'Open to anyone who uses the app, people from work too.'}[shelf];
  return {title:'Share',html:`${top}<div class="list" style="padding-bottom:14px"><p class="soft small">${say}</p><button class="card row" data-do="pform" data-id="share">${face(S.me)}<span class="grow soft">${shelf==='all'?'Share with everyone':'Share a photo, a thought or a link'}</span>${ic('image')}</button></div>${l.map(shareCard).join('')||empty('share-2','Nothing here yet',shelf==='mine'?'What you share is kept here.':'Photos and news show here.')}`}},
 pals(){
  const as=S.per.asks[S.me]||[],ps=palsOf(),cl=S.per.close[S.me]||[];
  const ln=p=>`<button class="line" data-do="pal" data-id="${p}">${face(p,'l')}<span class="grow"><b>${esc(P(p).name)}</b><br><span class="soft">${relOf(p)}</span></span>${cl.includes(p)?`<span class="gold">${ic('star','s')}</span>`:''}</button>`;
  return {title:'People',html:`${as.length?`<div class="sec">Wants to be friends</div>${as.map(p=>`<div class="line">${face(p,'l')}<span class="grow"><b>${esc(P(p).name)}</b><br><span class="soft">${relOf(p)}</span></span><button class="btn go" data-do="pyes" data-id="${p}">Accept</button><button class="ib" data-do="pno" data-id="${p}" aria-label="Ignore">${ic('x')}</button></div>`).join('')}`:''}
  ${ps.some(p=>cl.includes(p))?`<div class="sec">Close friends</div>${ps.filter(p=>cl.includes(p)).map(ln).join('')}`:''}<div class="sec">Friends</div>${ps.filter(p=>!cl.includes(p)).map(ln).join('')||'<p class="soft" style="padding:8px 16px">Nobody here yet.</p>'}
  <button class="line room gold" data-do="padd">${ic('user-plus')}<b>Add a friend</b></button>`}}
,
 pr(id){
  const p=by(S.prs,id);if(!seesPr(p))return gone();const [n,i]=PR_ST[p.st],me=p.by===S.me,rev=p.rev===S.me;
  return {sub:1,head:'<h1>Pull request</h1>',html:`<div class="list"><div class="row">${face(p.by,'l')}<div class="grow"><b>${esc(P(p.by).name)}</b><br><span class="small soft">#${p.no}, ${ago(p.t)} ago</span></div>${appTag('github')}</div>
  <h2 style="font-size:22px;line-height:1.25">${esc(p.title)}</h2><p>${esc(p.about)}</p><div class="row"><span class="badge">${ic(i)}${n}</span></div>
  <div class="card"><div class="chk">${ic('check','s')}<span>${p.tests} tests passed</span></div><div class="chk">${ic('file-text','s')}<span>${p.files} ${p.files>1?'files':'file'} changed</span></div><div class="chk">${ic('user','s')}<span>${rev?'You review this':first(p.rev)+' reviews this'}</span></div></div>
  ${p.talk.length?`<h2>Comments</h2>${p.talk.map(t=>`<div class="card row" style="align-items:flex-start">${face(t.by,'m')}<span class="grow"><b>${esc(first(t.by))}</b> <span class="small soft">${ago(t.t)}</span><br>${esc(t.text)}</span></div>`).join('')}`:''}
  ${rev&&p.st==='review'?`<div class="btns"><button class="btn go" data-do="prst" data-id="${p.id}" data-to="ready">Looks good</button><button class="btn" data-do="prask" data-id="${p.id}">Ask for changes</button></div>`:''}
  ${me&&p.st==='changes'?`<button class="btn go" style="width:100%" data-do="prst" data-id="${p.id}" data-to="review">I fixed it, review again</button>`:''}
  ${me&&p.st==='review'?`<button class="btn go" style="width:100%" data-do="prnudge" data-id="${p.id}">Nudge ${first(p.rev)}</button>`:''}
  ${p.st==='ready'?`<div class="warn row" style="align-items:flex-start">${ic('shield-check','s')}<span class="small">Merging changes the live website, so it is done in GitHub by someone allowed to. This app does not merge.</span></div>`:''}
  <p class="small soft">Sample pull request. GitHub is not really connected.</p></div>`}},
 sees(){
  const o=first(STAFF.find(p=>level(p)==='owner')),yes=[`Work you were given, and the time you agreed`,`What you asked for, and what was decided`,`Messages in work rooms ${o} is in`],no=['Your private chats, even the ones with people at work','When you were last online, or how fast you answer','Any score or ranking. There is none','Anything on your Personal side'];
  return {sub:1,head:'<h1>What the owner can see</h1>',html:`<div class="list"><p>The same page is shown to everyone at Kaveri Spice Works.</p><div class="card"><h2>${o} can see</h2>${yes.map(x=>`<div class="chk">${ic('eye','s')}<span>${x}</span></div>`).join('')}</div><div class="card"><h2>${o} cannot see</h2>${no.map(x=>`<div class="chk">${ic('lock','s')}<span>${x}</span></div>`).join('')}</div><div class="card"><h2>Private requests</h2><p>Leave and salary advances are seen by you, the person who decides, and ${o}. Before you send one, the app shows you who will read it.</p></div><div class="card"><h2>If something is unsafe or wrong</h2><p>A report about safety or cheating never goes through the person it is about.</p></div></div>`}},
 wa(){
  const w=S.wa,t=w&&by(S.tasks,w.task),a=w&&by(S.asks,w.ask),ready=t&&a&&(t.due||t.st==='done')&&a.status!=='wait';
  const msg=`<div class="wamsg"><span class="small soft">Nizam Caterers, on WhatsApp</span><p>bhai 40 box kar do, 15% less?</p></div>`;
  if(!w)return{sub:1,head:'<h1>From WhatsApp</h1>',html:`<div class="list"><p>The customer stays on WhatsApp. Hold the message, tap Share, and pick this app.</p>${msg}<div class="card"><h2>Devil understood</h2><dl><dt>Customer</dt><dd>Nizam Caterers</dd><dt>Order</dt><dd>40 boxes, not 30</dd><dt>Asks for</dt><dd>15% less</dd></dl><p class="small soft">Check it. Nothing is sent until you tap.</p></div>
   <div class="card"><h2>Two people need to answer</h2><div class="chk">${ic('package','s')}<span>Lakshmi: can we pack 40 boxes?</span></div><div class="chk">${ic('circle-check-big','s')}<span>Ravi: 15% is above the 10% you can give</span></div></div>
   <button class="btn go" data-do="wago">Right, ask them both</button><p class="small soft">Only this message comes in, not the chat around it. It can be deleted when the work is done.</p></div>`};
  const row=(p,h,s,done,to)=>`<button class="card row" data-do="go" data-id="${to}">${face(p)}<span class="grow"><b>${h}</b><br><span class="small soft">${s}</span></span>${ic(done?'check-check':'clock')}</button>`;
  const no=a?.status==='no';
  return {sub:1,head:'<h1>From WhatsApp</h1>',html:`<div class="list">${msg}${row(t.who,'Pack 40 boxes?',esc(promiseLine(t)),t.due||t.st==='done','task-'+t.id)}${row(a.who,'15% less?',a.status==='wait'?`With ${first(a.who)} for ${ago(a.t)}`:a.status==='yes'?`${first(a.done)} said yes`:`${first(a.done)} said no${a.why?': '+esc(a.why):''}`,a.status!=='wait','ask-'+a.id)}
   ${ready?`<div class="card"><h2>Your reply is ready</h2><p id="warep">${no?'40 boxes is fine. We cannot do 15% on this order, sorry. Shall we go ahead at the usual price?':'Yes, 40 boxes at 15% less.'}${t.due?` They will be packed by ${whenBy(t.due)}.`:''}</p><button class="btn go" style="width:100%;margin-top:12px" data-do="wacopy">${ic('copy','s')}Copy the reply</button><p class="small soft" style="margin-top:8px">You send it yourself, from your own WhatsApp.</p></div>`:`<p class="soft">Your reply is written when both have answered, so you never promise what nobody checked.</p>`}
   <button class="link" data-do="waover">Start this example again</button></div>`}},
 lesson(id){
  const l=by(LESSONS,id);if(!l)return gone();const x=learnt(id);
  return {sub:1,head:`<h1 class="cut">${l.title}</h1>`,html:`<div class="study ${l.prac?'two':''}"><section><div class="row" style="margin-bottom:12px"><span class="badge">${ic(l.kind==='video'?'play':'file-text')}${l.kind==='video'?'Video':'PDF'}</span>${x.done?`<span class="badge">${ic('check-check')}Finished</span>`:''}</div>${l.kind==='video'?player(l):pages(l)}${quiz(l)}</section>${l.prac?practice(l.prac):''}</div>`}},
};
const gone=()=>({sub:1,head:'<h1>Not here</h1>',html:empty('lock','You cannot see this','It was removed, or it belongs to someone else.')});
const mic=t=>speech?`<button class="ib" data-do="mic" data-id="${t}" aria-label="Speak">${ic('mic')}</button>`:'';
function alerts(){
  const l=[];
  waits().forEach(a=>l.push({t:a.t,by:a.from,to:'ask-'+a.id,text:`<b>${esc(P(a.from).name)}</b> needs your answer: ${esc(a.title)}`}));
  S.asks.filter(a=>a.from===S.me&&a.status!=='wait').forEach(a=>l.push({t:a.doneT,by:a.done,to:'ask-'+a.id,text:`<b>${esc(P(a.done).name)}</b> ${a.status==='yes'?'approved':'turned down'} ${esc(a.title)}`}));
  stuck().filter(t=>t.who===S.me).forEach(t=>l.push({t:t.t,by:'devil',to:'task-'+t.id,text:`<b>Stuck:</b> ${esc(t.title)}`}));
  posts().forEach(p=>{if(p.kind==='thanks'&&p.to===S.me)l.push({t:p.t,by:p.by,to:'post-'+p.id,text:`<b>${esc(P(p.by).name)}</b> thanked you`});
    if(p.kind==='notice'&&p.by!==S.me&&!p.ack.includes(S.me))l.push({t:p.t,by:p.by,to:'post-'+p.id,text:`Please read the notice from <b>${esc(P(p.by).name)}</b>`});
    if(p.by===S.me)p.talk.filter(c=>c.by!==S.me).forEach(c=>l.push({t:c.t,by:c.by,to:'post-'+p.id,text:`<b>${esc(P(c.by).name)}</b> replied: ${esc(c.text)}`}))});
  return l.sort((a,b)=>b.t-a.t);
}

// ---------- server pieces ----------
const tag=r=>`<span class="rt ${r.tint}">${r.id==='lead'?ic('crown'):''}${esc(r.name)}</span>`;
const tags=(s,p)=>rolesOf(s,p).map(tag).join(' ')||'<span class="small soft">No extra role</span>';
const sw=(on,act,data,label,off='')=>`<button class="pickrow" role="switch" aria-checked="${!!on}" ${off?'disabled':''} data-do="${act}" ${data}><span class="grow">${label}${off&&off!=='x'?`<br><span class="small soft">${off}</span>`:''}</span><span class="sw ${on?'on':''}"></span></button>`;
const srvUnread=s=>roomsOf(s).reduce((n,c)=>n+unread(c),0);
function withRail(at,html){
  const b=(id,i,n,c,x='')=>`<button class="${x} ${id===at?'on':''}" data-do="go" data-id="${id==='+'?'newsrv':id?'chats-'+id:'chats'}"><span class="sq">${ic(i)}${c?`<span class="dot">${c}</span>`:''}</span><span class="cut">${esc(n)}</span></button>`;
  return `<div class="rail" role="navigation" aria-label="Servers">${b('','message-circle','All chats')}${mySrvs().map(s=>b(s.id,s.icon,s.name,srvUnread(s))).join('')}${canMake()?b('+','plus','New server',0,'add'):''}</div>${html}`;
}
function roomList(s){
  const l=roomsOf(s),secs=[...new Set(l.map(c=>c.sec))];
  return secs.map(x=>`<div class="sec">${esc(x)}</div>${l.filter(c=>c.sec===x).map(c=>{const n=unread(c),m=c.msgs[c.msgs.length-1];
    return `<button class="line room" data-do="go" data-id="chat-${c.id}">${ic(c.see?'lock':c.icon)}<span class="grow"><b class="cut" style="display:block">${esc(c.name)}</b><span class="small soft cut" style="display:block">${m?esc(first(m.by)+': '+(m.text||'Photo')):'Nothing yet'}</span></span>${n?`<span class="n">${n}</span>`:c.outside?'<span class="badge">Partner</span>':c.say?`<span class="soft">${ic('megaphone','s')}</span>`:''}</button>`}).join('')}`).join('')||empty('lock','No rooms for you yet','A lead can open a room to your role.');
}
function serverHome(s){
  const n=Object.keys(s.who).length;
  return {title:'Chats',html:withRail(s.id,`<div class="list"><div class="row"><span class="grow"><h1>${esc(s.name)}</h1><span class="soft small">${esc(s.about||'')}</span></span><button class="ib" data-do="srvtab" data-id="${s.id}" data-to="people" aria-label="Server settings">${ic('settings')}</button></div>
  <button class="card row" data-do="srvtab" data-id="${s.id}" data-to="people"><span class="stack">${Object.keys(s.who).slice(0,4).map(p=>face(p,'m')).join('')}</span><span class="grow"><b>${n} ${n>1?'people':'person'}</b><br><span class="tags">${tags(s,S.me)}</span></span>${ic('chevron-right')}</button></div>
  ${roomList(s)}${can(s,'rooms')?`<button class="line room gold" data-do="newroom" data-id="${s.id}">${ic('plus')}<b>Add a room</b></button>`:''}`)};
}
const srvBit=(s,html,end='')=>({sub:1,head:`<h1 class="cut">${esc(s.name)}</h1>`,html:`<div class="seg">${[['people','People'],['roles','Roles'],['rooms','Rooms'],['apps','Apps'],['about','About']].map(([k,n])=>`<button class="${stab===k?'on':''}" data-do="stab" data-id="${k}">${n}</button>`).join('')}</div><div class="list">${html}</div>${end}`});
let stab='people',plan='team',draft={name:'',who:[]};
const canWipe=id=>{const[c,m]=findMsg(id);return !!m&&!m.ask&&!m.task&&(m.by===S.me||(c.srv&&can(srv(c.srv),'tidy')))};
function pickDeciders(){if(sheetFor!=='ask'||!$('fk'))return;const n=parseInt($('fm').value.replace(/[^\d]/g,''),10)||0,now=$('fw').value,l=deciders($('fk').value,n,S.me);
  $('fw').innerHTML=l.map(p=>`<option value="${p}" ${p===now?'selected':''}>${esc(P(p).name)}, ${esc(P(p).role)}</option>`).join('')}
function rename(t){
  const v=t.value.trim();if(!v)return;const [r,id]=route();
  if(r==='role'){const s=srv(id.split('.')[0]),x=by(s.roles,id.split('.')[1]);if(canRole(s,x))x.name=v}
  if(r==='room'){const c=by(S.chats,id);if(can(srv(c.srv),'rooms'))c.name=v}
  if(r==='srv'){const s=srv(id);if(isLead(s))s.name=v}
  save();
}
const boundary=`<button class="card row" data-do="go" data-id="rules">${ic('lock')}<span class="grow"><b>Saying yes to requests</b><br><span class="small soft">No server role can give this. It follows your company's approval rules.</span></span>${ic('chevron-right')}</button>`;
function roomSet(d,k){
  const c=by(S.chats,d.id),s=srv(c.srv);if(!can(s,'rooms')||!c.who.includes(S.me)||d.to==='lead')return;const old=c[k];
  if(d.to==='*')c[k]=c[k]?null:s.roles.filter(r=>r.id!=='lead'&&r.id!=='all'&&s.who[S.me].includes(r.id)).map(r=>r.id);
  else c[k]=c[k].includes(d.to)?c[k].filter(x=>x!==d.to):[...c[k],d.to];
  if(!seesRoom(s,c,S.me)){c[k]=old;toast('That would lock you out');return}
  log(`Changed who can ${k==='see'?'see':'write in'} "${c.name}"`,{srv:s.id});draw();
}

// ---------- personal side ----------
// Work code uses S.chats; personal chats live only in S.per. This is the one place that looks in both, by exact id.
const chatBy=id=>by(S.chats,id)||by(S.per.chats,id);
const palsOf=(p=S.me)=>(S.per.pals[p]||[]), isPal=(a,b)=>palsOf(a).includes(b)||palsOf(b).includes(a);
const isClose=(a,b)=>!STAFF.includes(a)||(S.per.close[a]||[]).includes(b);
const relOf=p=>FRIENDS[p]?FRIENDS[p].role:'Friend';
const palChats=()=>S.per.chats.filter(c=>c.who.includes(S.me)).sort((a,b)=>lastT(b)-lastT(a));
// Who sees a share: '' all friends, 'close' close friends, 'all' everyone on the app, or a list of names.
const palSees=x=>x.by===S.me||(!(S.per.blocked[S.me]||[]).includes(x.by)&&!(S.per.blocked[x.by]||[]).includes(S.me)&&!(S.per.hide[S.me]||[]).includes(x.id)&&
  (x.to==='all'||(isPal(S.me,x.by)&&(Array.isArray(x.to)?x.to.includes(S.me):x.to!=='close'||isClose(x.by,S.me)))));
const AUD={'':['Friends','users'],close:['Close friends','star'],all:['Everyone','eye']};
const audOf=x=>Array.isArray(x.to)?[x.by===S.me?x.to.map(first).join(', ')||'Only you':'Chosen people','lock']:AUD[x.to||''];
let shelf='friends',chosen=[],locFor=60;
const shares=k=>S.per.shares.filter(x=>palSees(x)&&(k==='mine'?x.by===S.me:k==='all'?x.to==='all':x.by===S.me||isPal(S.me,x.by)));
// Location: off unless the person picks names and a time. The spot is invented; the phone's own position is never read.
const SPOTS=[['Near the old bus stand',118,96],['Lake Road, by the park',250,64],['School ground, gate 2',206,150]];
const myLoc=()=>{const l=S.per.loc[S.me];if(!l)return null;l.to=l.to.filter(p=>isPal(S.me,p));if(l.until<=Date.now()||!l.to.length){delete S.per.loc[S.me];return null}return l};
const locsForMe=()=>Object.keys(S.per.loc).filter(p=>p!==S.me&&isPal(S.me,p)&&S.per.loc[p].to.includes(S.me)&&S.per.loc[p].until>Date.now());
const left=t=>{const m=Math.max(1,Math.ceil((t-Date.now())/6e4));return m<60?m+' min':Math.floor(m/60)+' h'+(m%60?' '+m%60+' min':'')};
function mapArt(ps){return `<svg viewBox="0 0 360 210" role="img" aria-label="An invented map" style="display:block;width:100%"><rect width="360" height="210" fill="light-dark(#efe9d8,#1d1a13)"/><path d="M0 118c60-14 120 10 180-4s120-26 180-10M96 0c8 70-10 130 6 210M232 0c-14 60 14 130-4 210M0 48h360M0 178h360" stroke="light-dark(#fff,#3a3322)" stroke-width="11" fill="none"/><path d="M262 66c26-14 62-8 70 10s-14 32-40 30-50-28-30-40Z" fill="light-dark(#bcd8df,#23414a)"/><rect x="120" y="126" width="84" height="38" rx="8" fill="light-dark(#cfe0bd,#2b3a22)"/>${ps.map(p=>{const[,x,y]=SPOTS[S.per.loc[p].spot];return `<g transform="translate(${x-20} ${y-46})"><path d="M20 50 10 36h20Z" fill="light-dark(#80600a,#e0b84f)"/><circle cx="20" cy="20" r="20" fill="light-dark(#80600a,#e0b84f)"/><svg x="3" y="3" width="34" height="34" viewBox="0 0 100 100"><clipPath id="c${p}"><circle cx="50" cy="50" r="50"/></clipPath><g clip-path="url(#c${p})">${faceSvg(p)}</g></svg></g>`}).join('')}</svg>`}
function locPage(){
  const m=myLoc(),o=locsForMe(),all=[...(m?[S.me]:[]),...o];
  return `<div class="list">${all.length?`<div style="border-radius:16px;overflow:hidden;border:1px solid var(--line)">${mapArt(all)}</div>`:''}
  ${m?`<div class="card"><h2>You are sharing your location</h2><p style="margin:5px 0"><b>${m.to.map(first).join(', ')}</b> can see it for ${left(m.until)} more. Then it stops by itself.</p><button class="btn go" style="width:100%;margin-top:8px" data-do="locoff">Stop now</button></div>`
   :`<div class="card"><div class="row">${ic('lock')}<h2 class="grow">Your location is off</h2></div><p class="soft" style="margin:6px 0 12px">Nobody can see where you are. When you share it, you pick the people and when it ends.</p><button class="btn go" style="width:100%" data-do="locform">Share my location</button></div>`}
  <h2>Sharing with you</h2>${o.map(p=>`<div class="card row">${face(p)}<span class="grow"><b>${esc(P(p).name)}</b><br><span class="small soft">${SPOTS[S.per.loc[p].spot][0]}. Ends in ${left(S.per.loc[p].until)}</span></span><button class="ib" data-do="pmsg" data-id="${p}" aria-label="Message ${first(p)}">${ic('message-circle')}</button></div>`).join('')||'<p class="soft">Nobody right now.</p>'}
  <div class="row soft small" style="align-items:flex-start">${ic('shield-check','s')}<span>Your company never sees this. The map and places are invented. This sample does not read your phone's location.</span></div></div>`;
}
const pickPals=()=>`<div id="who">${palsOf().map(p=>sw(chosen.includes(p),'pchoose',`data-id="${p}"`,`<span class="row">${face(p,'m')}<b>${esc(P(p).name)}</b></span>`)).join('')||'<p class="soft">Add a friend first.</p>'}</div>`;
const storyList=()=>(S.side==='me'?S.per.status.filter(palSees):S.stories).filter(s=>Date.now()-s.t<864e5);
function pdm(a,b){const id='p:'+[a,b].sort().join('-');let c=by(S.per.chats,id);if(!c){c={id,per:true,who:[a,b],msgs:[],t:Date.now()};S.per.chats.push(c)}return c}
function palAlerts(){
  const l=(S.per.asks[S.me]||[]).map(p=>({t:Date.now()-36e5,by:p,to:'pals',text:`<b>${esc(P(p).name)}</b> wants to be friends`}));
  S.per.shares.filter(x=>x.by===S.me).forEach(x=>x.talk.filter(c=>c.by!==S.me).forEach(c=>l.push({t:c.t,by:c.by,to:'share',text:`<b>${esc(P(c.by).name)}</b> replied: ${esc(c.text)}`})));
  return l.sort((a,b)=>b.t-a.t);
}
const FABS={chats:['new','','Create','plus'],work:['new','','Create','plus'],home:['new','','Create','pen-line'],
  pchats:['pnew','','New personal chat','plus'],status:['pform','status','Add to your status','camera'],mine:['pform','todo','Add to your list','plus'],share:['pform','share','Share something','pen-line'],pals:['padd','','Add a friend','user-plus']};
const shareCard=p=>`<article class="post"><div class="row"><button class="row grow" ${p.by===S.me?'disabled':''} data-do="pal" data-id="${p.by}">${face(p.by)}<span class="grow"><b>${p.by===S.me?'You':esc(P(p.by).name)}</b><br><span class="small soft">${ago(p.t)==='now'?'Just now':ago(p.t)+' ago'}</span></span></button><span class="badge">${ic(audOf(p)[1])}<span class="cut" style="max-width:120px">${esc(audOf(p)[0])}</span></span><button class="ib" data-do="pmenu" data-id="${p.id}" aria-label="More">${ic('ellipsis')}</button></div>
  <p>${esc(p.text)}</p>${p.pic?pic(p.pic):''}
  <div class="acts"><button data-do="plike" data-id="${p.id}" class="${p.likes.includes(S.me)?'on':''}" aria-pressed="${p.likes.includes(S.me)}">${ic('heart')}${p.likes.length||'Like'}</button><button data-do="ptalk" data-id="${p.id}">${ic('message-square')}Reply</button></div>
  ${p.talk.length?`<div class="talk">${p.talk.map(c=>`<div class="say">${face(c.by,'m')}<div><span class="b small">${c.by===S.me?'You':esc(P(c.by).name)}</span><br>${esc(c.text)}</div></div>`).join('')}</div>`:''}</article>`;
// One series, one hue. Tap a bar to read it; the numbers are also written out for screen readers.
let bar=-1,span='week';
const NF=n=>Number(n).toLocaleString('en-IN');
function colChart(v,unit,label){
  const at=bar<0||bar>=v.length?v.length-1:bar,top=Math.max(...v,1);
  return `<div class="small" style="margin:4px 0 10px"><b>${label(at)}: ${NF(v[at])}</b> <span class="soft">${unit}</span></div><div class="cols" role="group" aria-label="${unit}">${v.map((n,i)=>`<button data-do="bar" data-id="${i}" class="${i===at?'on':''}" aria-label="${label(i)}: ${n}"><i><b style="height:${n?Math.max(4,n/top*100):0}%"></b></i><span>${label(i)}</span></button>`).join('')}</div>`;
}
const dayName=(i,n=7)=>i===n-1?'Today':new Date(Date.now()-(n-1-i)*864e5).toLocaleDateString('en-IN',{weekday:'short'});
const weekName=(i,n)=>i===n-1?'This week':n-1-i+' wk ago';
const seesBoard=k=>isOwner()||S.boards[k].includes(S.me);
const list=(l,max)=>l.map(([a,n,x])=>`<div class="hrow"><span class="grow"><span class="row"><b class="grow small">${esc(a)}</b><span class="small">${x}</span></span><i><b style="width:${n/max*100}%"></b></i></span></div>`).join('');
function board(k){
  const B=BOARDS[k],d=B[span],s=S.boards[k];
  return `<div class="list"><div class="row"><div class="on3 grow" style="margin:0"><button class="${span==='week'?'on':''}" data-do="span" data-id="week">This week</button><button class="${span==='month'?'on':''}" data-do="span" data-id="month">This month</button></div>${isOwner()?`<button class="ib" data-do="boardwho" data-id="${k}" aria-label="Who can see this board">${ic('eye')}</button>`:''}</div>
  <div class="grid two">${d.tiles.map(([a,b,c])=>`<div class="card stat"><span class="soft small">${a}</span><b>${b}</b><span class="small soft">${c}</span></div>`).join('')}</div>
  <div class="card"><h2>${span==='week'?'Day by day':'Week by week'}</h2>${colChart(d.series,B.unit,span==='week'?i=>dayName(i):i=>weekName(i,d.series.length))}</div>
  <div class="card"><h2>${B.list}</h2>${list(B.rows,B.rows[0][1])}</div>
  <div class="row small soft" style="align-items:flex-start">${ic('eye','s')}<span>Seen by ${STAFF.filter(p=>level(p)==='owner'||s.includes(p)).map(first).join(', ')}. Sample figures, as if from ${esc(app(B.src).name)}.</span></div></div>`;
}
function overview(){
  const A1=S.asks.filter(a=>a.status==='wait'&&seesAsk(a)),st=stuck(),T=S.tasks.filter(seesTask),open=T.filter(t=>t.st!=='done');
  const now=new Date().toDateString(),v=[...PAST_ANSWERS,S.asks.filter(a=>a.doneT&&seesAsk(a)&&new Date(a.doneT).toDateString()===now).length];
  const by1=[...new Set(A1.map(a=>a.who))].map(p=>{const l=A1.filter(a=>a.who===p);return[p,l.length,`${l.length}, oldest ${ago(Math.min(...l.map(a=>a.t)))}`]}).sort((a,b)=>b[1]-a[1]);
  const by2=STAFF.map(p=>{const n=open.filter(t=>t.who===p).length;return[p,n,n]}).filter(x=>x[1]).sort((a,b)=>b[1]-a[1]);
  const tile=(n,l,x,d)=>`<button class="card stat" data-do="work" data-id="${d}"><span class="soft small">${l}</span><b>${n}</b><span class="small soft">${x}</span></button>`;
  const old=A1.length?Math.min(...A1.map(a=>a.t)):0,mine=!isOwner();
  return `<div class="list"><p class="soft small">${mine?'Only the work you are allowed to see.':'The whole company, right now.'}</p>
  <div class="grid two">${tile(A1.length,'Waiting for a yes',A1.length?rs(A1.reduce((n,a)=>n+(a.amount||0),0)):'All answered','yes')}${tile(old?ago(old):'0','Longest wait',old?esc(first(A1.find(a=>a.t===old).who))+' has it':'Nobody is waiting','yes')}${tile(st.length,'Stuck',st.length?'Needs a push':'All moving','stuck')}${tile(T.length-open.length,'Tasks done',open.length+' still open','tasks')}</div>
  ${mine?'':`<div class="card"><h2>Answers given</h2>${colChart(v,'answers',i=>dayName(i))}<p class="small soft" style="margin-top:10px">Today is live. The six days before are made up.</p></div>`}
  <div class="card"><h2>Who people are waiting on</h2>${by1.length?rows(by1,by1[0][1]):'<p class="soft">Nobody. Every request has an answer.</p>'}</div>
  <div class="card"><h2>Open tasks</h2>${by2.length?rows(by2,by2[0][1]):'<p class="soft">No open tasks.</p>'}</div>
  <div class="row soft small" style="align-items:flex-start">${ic('shield-check','s')}<span>This counts work, never how much people chat. Nothing from anyone's Personal side is counted.</span></div></div>`;
}
// ---------- news ----------
let desk='you';
const topics=()=>S.topics[S.me]||JOB_TOPICS[S.me]||[];
const newsFor=sec=>{const t=topics();return NEWS.filter(n=>!(S.nohide[S.me]||[]).includes(n.id)&&(sec?TOPICS[n.topic][1]===sec:t.includes(n.topic))).sort((a,b)=>(t.includes(b.topic)-t.includes(a.topic))||a.h-b.h)};
const newsCard=n=>{const [name,,i]=TOPICS[n.topic],job=(JOB_TOPICS[S.me]||[]).includes(n.topic),on=topics().includes(n.topic),kept=(S.kept[S.me]||[]).includes(n.id);
  return `<article class="post"><div class="row"><span class="sq" style="width:42px;height:42px;border-radius:13px">${ic(i,'s')}</span><span class="grow"><b>${name}</b><br><span class="small soft">${n.h<24?n.h+' h':Math.floor(n.h/24)+' d'} ago. ${on?job?'Because of your job':'You follow this':'You do not follow this yet'}</span></span><span class="badge">Sample story</span></div>
  <h2 style="padding:10px 16px 0;line-height:1.3">${n.title}</h2><p>${n.text}</p>${on?`<div class="pad" style="padding-bottom:6px"><div class="warn row" style="margin:0;align-items:flex-start">${ic('briefcase','s')}<span class="small"><b>For your work:</b> ${n.so}</span></div></div>`:''}
  <div class="acts"><button data-do="nkeep" data-id="${n.id}" class="${kept?'on':''}" aria-pressed="${kept}">${ic('star')}${kept?'Saved':'Save'}</button><button data-do="nsend" data-id="${n.id}">${ic('send')}Send</button><button data-do="nless" data-id="${n.id}">${ic('x')}Hide</button></div></article>`};
function newsPage(stories,feed){
  const tabs=[['you','For you'],['company','Company'],['tech','Tech'],['money','Economy'],['trade','Your industry'],['kept','Saved']];
  const top=`<div class="seg">${tabs.map(([k,n])=>`<button class="${desk===k?'on':''}" data-do="desk" data-id="${k}">${n}</button>`).join('')}</div>`;
  if(desk==='company')return top+stories+feed.map(p=>postHtml(p)).join('');
  if(desk==='kept'){const l=NEWS.filter(n=>(S.kept[S.me]||[]).includes(n.id));return top+(l.map(newsCard).join('')||empty('star','Nothing saved','Tap Save on a story to keep it here.'))}
  const l=newsFor(desk==='you'?'':desk);
  if(desk!=='you')return top+`<div class="note" style="margin-top:12px;border-top:1px solid var(--line)">Invented stories, to show how this will look.</div>`+(l.map(newsCard).join('')||empty('newspaper','Nothing here','You have hidden these stories.'));
  // Company posts and outside news take turns, so neither buries the other.
  const mix=[];feed.slice(0,4).forEach((p,i)=>{mix.push(postHtml(p));if(l[i])mix.push(newsCard(l[i]))});l.slice(feed.slice(0,4).length).forEach(n=>mix.push(newsCard(n)));
  return top+`<div class="list" style="padding-bottom:14px"><button class="card row" data-do="ntopics">${ic('newspaper')}<span class="grow"><b>Your interests</b><br><span class="small soft">${topics().map(t=>TOPICS[t][0]).join(', ')||'None picked'}</span></span>${ic('chevron-right')}</button></div>`+mix.join('');
}
const rows=(l,max)=>l.map(([id,n,x])=>`<button class="hrow" data-do="go" data-id="who-${id}">${face(id,'m')}<span class="grow"><span class="row"><b class="grow small">${id===S.me?'You':esc(P(id).name)}</b><span class="small">${x}</span></span><i><b style="width:${n/max*100}%"></b></i></span></button>`).join('');
function audPick(){if(!$('aud')||!$('fs'))return;$('aud').innerHTML=$('fs').value==='pick'?pickPals():$('fs').value==='all'?'<div class="warn" style="margin:0 0 12px">Anyone using the app can see this, including people from work.</div>':''}

// ---------- my work and learning ----------
let wt='mine',shelfL='job',vid={id:'',on:false},vidT=0;
const workTabs=()=>`<div class="flip" role="tablist">${[['mine','briefcase','My work'],['learn','graduation-cap','Learn']].map(([k,i,n])=>`<button role="tab" aria-selected="${wt===k}" class="${wt===k?'on':''}" data-do="wt" data-id="${k}">${ic(i,'s')}${n}</button>`).join('')}</div>`;
const meter=(n,of)=>`<span class="meter" role="img" aria-label="${NF(n)} of ${NF(of)}"><b style="width:${Math.min(100,n/of*100)}%"></b></span>`;
const seesPr=p=>!!p&&(p.by===S.me||p.rev===S.me||isOwner());
const prCard=p=>{const [n,i]=PR_ST[p.st];return `<button class="card row" data-do="go" data-id="pr-${p.id}">${ic('git-pull-request')}<span class="grow"><b>${esc(p.title)}</b><br><span class="small soft">#${p.no}, ${p.by===S.me?first(p.rev)+' reviews it':'from '+first(p.by)}</span><br><span class="badge" style="margin-top:6px">${ic(i)}${p.st==='review'&&p.rev===S.me?'Waiting for your review':n}</span></span>${ic('chevron-right')}</button>`};
function mineTab(){
  const open=S.tasks.filter(t=>t.who===S.me&&t.st!=='done'),w=waits(),g=GOALS[S.me],mineA=S.asks.filter(a=>a.from===S.me),wait=mineA.filter(a=>a.status==='wait').length;
  const prs=S.prs.filter(p=>p.by===S.me),rev=S.prs.filter(p=>p.rev===S.me&&p.st==='review');
  const tile=(n,l,k)=>`<button class="stat" data-do="tab" data-id="${k}"><b>${n}</b><span class="small soft">${l}</span></button>`;
  const ask=a=>`<button class="card row" data-do="go" data-id="ask-${a.id}">${ic({wait:'clock',yes:'check-check',no:'x'}[a.status])}<span class="grow"><b>${esc(a.title)}</b>${a.amount?`<br>${rs(a.amount)}`:''}<br><span class="small soft">${a.status==='wait'?`Waiting for ${first(a.who)}, ${ago(a.t)}`:a.status==='yes'?'Approved by '+first(a.done||a.who):'Turned down by '+first(a.done||a.who)+(a.why?': '+esc(a.why):'')}</span></span>${ic('chevron-right')}</button>`;
  return `<div class="list"><div class="card"><div class="row"><h2 class="grow">Your progress</h2><span class="badge">Sample goal</span></div><div class="row" style="margin:10px 0 7px"><b class="grow">${g[0]}</b><span>${NF(g[1])} of ${NF(g[2])} ${g[3]}</span></div>${meter(g[1],g[2])}
   <div class="tri">${tile(open.length,open.length===1?'task open':'tasks open','tasks')}${tile(w.length,'need your yes','yes')}${tile(open.filter(t=>t.stuck).length,'stuck','stuck')}</div></div>
  ${w.length?`<button class="card row sel" data-do="tab" data-id="yes">${ic('circle-check-big')}<span class="grow"><b>${w.length} waiting for your answer</b><br><span class="small soft">Oldest: ${esc(w[0].title)}</span></span>${ic('chevron-right')}</button>`:''}
  ${rev.length?`<h2>For you to review</h2>${rev.map(prCard).join('')}`:''}
  ${prs.length?`<h2>Your pull requests</h2>${prs.map(prCard).join('')}`:''}
  ${mineA.length||!prs.length?`<h2>Your requests${wait?`, ${wait} waiting`:''}</h2>${mineA.map(ask).join('')||'<p class="soft">You have not asked for anything. Tap the plus to ask for a yes.</p>'}`:''}
  <h2>Your tasks</h2>${open.map(taskCard).join('')||'<p class="soft">No open tasks.</p>'}</div>`;
}
const learnt=id=>S.learn[S.me]?.[id]||{at:0,done:false};
const learnSet=(id,x)=>{const l=S.learn[S.me]=S.learn[S.me]||{};l[id]={...learnt(id),...x}};
const lesMins=l=>l.kind==='video'?`${l.steps.length*STEP} sec`:`${l.steps.length} pages`;
const lesCard=l=>{const x=learnt(l.id),n=l.kind==='video'?l.steps.length*STEP:l.steps.length;return `<button class="card les" data-do="go" data-id="lesson-${l.id}"><span class="thumb ${l.kind}">${ic(l.icon)}<i>${ic(l.kind==='video'?'play':'file-text')}</i></span><span class="grow"><b>${l.title}</b><br><span class="small soft">${l.kind==='video'?'Video':'PDF'}, ${lesMins(l)}</span>${l.prac?`<br><span class="badge" style="margin-top:6px">${ic('laptop')}${S.prac[S.me]?.[l.prac]?.done?'Practice done':'Practice on a laptop'}</span>`:''}${x.done?`<br><span class="small row" style="gap:5px;margin-top:5px">${ic('check-check','s')}Finished</span>`:x.at?meter(x.at,n):''}</span></button>`};
function learnTab(){
  const job=LESSONS.filter(l=>l.who.includes(S.me)),done=LESSONS.filter(l=>learnt(l.id).done);
  const L={job:[...job,...LESSONS.filter(l=>!l.who.length)],video:LESSONS.filter(l=>l.kind==='video'),pdf:LESSONS.filter(l=>l.kind==='pdf'),prac:LESSONS.filter(l=>l.prac),done}[shelfL];
  return `<div class="seg">${[['job','For your job'],['video','Videos'],['pdf','PDFs'],['prac','Practice'],['done','Finished']].map(([k,n])=>`<button class="${shelfL===k?'on':''}" data-do="shelfl" data-id="${k}">${n}</button>`).join('')}</div>
  <div class="list">${shelfL==='job'?`<p class="small soft">Picked for your job, ${esc(P(S.me).role.toLowerCase())}. ${job.filter(l=>learnt(l.id).done).length} of ${job.length} finished. Only you see this.</p>`:shelfL==='prac'?'<p class="small soft">Hands-on tasks. They open beside the lesson on a laptop.</p>':''}${L.map(lesCard).join('')||empty('graduation-cap','Nothing finished yet','Lessons you finish are kept here.')}<p class="small soft">Sample lessons, written for this prototype.</p></div>`;
}
function player(l){
  const x=learnt(l.id),n=l.steps.length,tot=n*STEP,on=vid.on&&vid.id===l.id,i=Math.min(n-1,Math.floor(x.at/STEP)),[icn,h,t]=l.steps[i];
  return `<div class="screen" id="screen">${ic(icn)}<h2>${h}</h2><p>${t}</p><span class="step">${i+1} of ${n}</span></div><div class="row ctl"><button class="ib" data-do="vplay" data-id="${l.id}" aria-label="${on?'Pause':x.at>=tot?'Play again':'Play'}">${ic(on?'pause':x.at>=tot?'rotate-ccw':'play')}</button><input type="range" id="vr" min="0" max="${tot}" step="1" value="${Math.floor(x.at)}" data-les="${l.id}" aria-label="Place in the video"><span class="small soft" id="vt">${Math.floor(x.at)} of ${tot} sec</span></div><p class="small soft">Sample video. It has words but no sound.</p>`;
}
function pages(l){
  const n=l.steps.length,i=Math.min(n-1,learnt(l.id).at),[icn,h,t]=l.steps[i];
  return `<div class="paper"><span class="small">Kaveri Spice Works<br><b>${l.title}</b></span><div>${ic(icn)}<h2>${i+1}. ${h}</h2><p>${t}</p></div><span class="small">Page ${i+1} of ${n}</span></div><div class="row ctl"><button class="btn" data-do="page" data-id="${l.id}" data-to="${i-1}" ${i?'':'disabled'}>Back</button><span class="grow small soft" style="text-align:center">Page ${i+1} of ${n}</span><button class="btn ${i<n-1?'go':''}" data-do="page" data-id="${l.id}" data-to="${i+1}" ${i<n-1?'':'disabled'}>Next page</button></div><p class="small soft">Sample PDF, shown inside the app.</p>`;
}
function quiz(l){
  const [a,opts,right,why]=l.q,x=learnt(l.id),p=x.pick;
  return `<div class="card"><h2>Quick question</h2><p style="margin:6px 0 10px">${a}</p>${opts.map((o,i)=>`<button class="opt ${p===i?(i===right?'good':'bad'):''}" data-do="quiz" data-id="${l.id}" data-to="${i}" ${x.done?'disabled':''}>${p===i?ic(i===right?'check':'x','s'):''}<span class="grow">${o}</span></button>`).join('')}${p===undefined?'':`<p class="row" role="status" style="align-items:flex-start;margin-top:10px">${ic(p===right?'check-check':'lightbulb','s')}<span>${p===right?'Right. '+why:'Not this one. Try again.'}</span></p>`}</div>`;
}
const pracOf=id=>S.prac[S.me]?.[id]||{v:{},tried:0,checked:false,done:false,shown:false};
const pracSet=(id,x)=>{const l=S.prac[S.me]=S.prac[S.me]||{};l[id]={...pracOf(id),...x}};
const pracRight=(d,x)=>i=>{const r=d.rows[i];return d.type==='find'?!!x.v[i]===!!r[1]:typeof r[1]==='number'?String(x.v[i]??'').replace(/[₹,\s]/g,'')===String(r[1]):x.v[i]===r[1]};
function practice(id){
  const d=PRACTICE[id],x=pracOf(id),ok=pracRight(d,x),good=d.rows.filter((r,i)=>ok(i)).length;
  const say=i=>{const r=d.rows[i];if(!x.checked&&!x.shown)return'';if(x.shown)return `<span class="fb">${ic(d.type==='fill'||r[1]?'lightbulb':'check','s')}<span>${r[2]}</span></span>`;
    if(d.type==='find')return x.v[i]?`<span class="fb">${ic(r[1]?'check':'x','s')}<span>${r[1]?'Found it. ':''}${r[2]}</span></span>`:'';
    return `<span class="fb">${ic(ok(i)?'check':'x','s')}<span>${ok(i)?r[2]:'Not yet. Try this one again.'}</span></span>`};
  const cols=d.head?`style="grid-template-columns:repeat(${d.head.length},1fr)"`:'';
  const body=d.type==='find'?`${d.head?`<div class="prow head" ${cols}>${d.head.map(h=>`<span>${h}</span>`).join('')}</div>`:''}${d.rows.map((r,i)=>`<button class="pline ${x.v[i]?'on':''}" aria-pressed="${!!x.v[i]}" data-do="ppick" data-id="${id}" data-to="${i}"><span class="prow ${d.mono?'mono':''}" ${cols}>${r[0].map(c=>`<span>${esc(c)}</span>`).join('')}</span>${say(i)}</button>`).join('')}`
   :d.rows.map((r,i)=>`<label class="pfill"><span class="row"><span class="grow">${r[0]}</span>${r[3]?`<select data-pf="${id}" data-i="${i}"><option value="">Choose</option>${r[3].map(o=>`<option ${x.v[i]===o?'selected':''}>${o}</option>`).join('')}</select>`:`<input data-pf="${id}" data-i="${i}" inputmode="numeric" autocomplete="off" value="${esc(x.v[i]??'')}">`}</span>${say(i)}</label>`).join('');
  const bad=d.rows.filter(r=>r[1]).length,hit=d.rows.filter((r,i)=>r[1]&&x.v[i]).length,extra=d.rows.filter((r,i)=>!r[1]&&x.v[i]).length;
  const res=x.done?'All correct. Well done.':x.shown?'Here are the answers. Read them, then start again.':!x.checked?'':d.type==='find'?`You found ${hit} of ${bad}.${extra?` ${extra} of the lines you picked ${extra>1?'are':'is'} fine.`:''} Look again.`:`${good} of ${d.rows.length} correct. Look again.`;
  return `<section class="prac"><div class="card only-lap"><div class="row"><h2 class="grow">${d.title}</h2><span class="badge">${ic('laptop')}Practice</span></div><p class="soft" style="margin:5px 0 12px">${d.say}</p>${body}
   ${res?`<div class="warn row" role="status" style="margin-top:12px">${ic(x.done?'check-check':'lightbulb','s')}<b>${res}</b></div>`:''}
   <div class="btns">${x.done||x.shown?`<button class="btn go" data-do="pagain" data-id="${id}">Start again</button>`:`<button class="btn go" data-do="pcheck" data-id="${id}">Check my answer</button>${x.tried>1?`<button class="btn" data-do="pshow" data-id="${id}">Show the answers</button>`:''}`}</div><p class="small soft" style="margin-top:10px">Made-up records. Nothing here changes real work.</p></div>
   <div class="card row only-phone">${ic('laptop')}<span class="grow"><b>Practice this on a laptop</b><br><span class="small soft">${d.title.replace('?','')}. Open the app on a laptop and this lesson shows it alongside.</span></span></div></section>`;
}
// Moves the video on without redrawing the page, except when the picture changes.
function vidTick(){
  const l=by(LESSONS,vid.id),x=l&&learnt(l.id);if(!vid.on||route().join('-')!=='lesson-'+vid.id){vid.on=false;clearInterval(vidT);save();return}
  const tot=l.steps.length*STEP,was=Math.floor(x.at/STEP),at=Math.min(tot,x.at+.25);learnSet(l.id,{at});
  if(at>=tot){vid.on=false;clearInterval(vidT)}
  if(at>=tot||Math.floor(at/STEP)!==was)draw();else if($('vr')){$('vr').value=at;$('vt').textContent=`${Math.floor(at)} of ${tot} sec`}
}

// ---------- today: the next thing, promises, the day sheet ----------
const H=36e5,leads=()=>['owner','manager'].includes(level());
const wkday=t=>{const d=new Date(t),n=new Date();n.setHours(0,0,0,0);const k=Math.round((new Date(t).setHours(0,0,0,0)-n)/864e5);return k===0?'today':k===1?'tomorrow':k===-1?'yesterday':d.toLocaleDateString('en-IN',{weekday:'long'})};
const whenBy=t=>`${wkday(t)}, ${clock(t)}`;
const at=(days,h)=>{const d=new Date();d.setDate(d.getDate()+days);d.setHours(h,0,0,0);return d.getTime()};
const iso=n=>{const x=new Date(at(n,12));return `${x.getFullYear()}-${String(x.getMonth()+1).padStart(2,'0')}-${String(x.getDate()).padStart(2,'0')}`};
const nextGap=()=>{const h=new Date().getHours();return h<15?['By 5 PM today',at(0,17)]:['By 11 AM tomorrow',at(1,11)]};
const away=p=>{const a=S.away[p];return a&&a.until>Date.now()?a:null};
const kindOf=a=>a.kind||{tally:'money',razorpay:'money',zohocrm:'discount',instagram:'public'}[a.app]||(a.amount?'money':'other');
// Reads an amount someone typed. Anything unclear is refused, never guessed.
const rupees=v=>{const x=String(v).replace(/^\s*(₹|rs\.?|inr)?\s*/i,'').replace(/[\s,]|\/-$/g,'');return /^\d{1,10}(\.\d{1,2})?$/.test(x)?Number(x):NaN};
const inWords=n=>{const o='zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen'.split(' '),t='- - twenty thirty forty fifty sixty seventy eighty ninety'.split(' ');
  const w=n=>n<20?o[n]:n<100?t[Math.floor(n/10)]+(n%10?' '+o[n%10]:''):[[1e7,'crore'],[1e5,'lakh'],[1e3,'thousand'],[100,'hundred']].reduce((r,[d,l])=>r||(n>=d?`${w(Math.floor(n/d))} ${l}${n%d?' '+w(n%d):''}`:''),'');
  const r=Math.floor(n),p=Math.round((n-r)*100);return `${w(r)} rupees${p?` and ${w(p)} paise`:''}`};
// "1.5 lakh" or "2k": offered back as a question, never taken as it is.
const guess=v=>{const m=String(v).trim().toLowerCase().match(/^(?:₹|rs\.?)?\s*(\d{1,4}(?:\.\d{1,2})?)\s*(k|thousand|hazar|hajar|lakhs?|lacs?|l|cr|crores?)$/);return m?Math.round(m[1]*({k:1e3,t:1e3,h:1e3,l:1e5,c:1e7}[m[2][0]])):0};
const backOn=t=>wkday(t+2*H)+' morning';
// Questions that stay open until they are answered. Only the two people see that an answer is missing.
const qMsg=q=>findMsg(q.m)[1],openQs=()=>S.qs.filter(q=>!q.end&&qMsg(q));
const qEnd=(q,how)=>{q.end=how;q.endT=Date.now()};
let pend=null;
const isMoney=a=>a.kind==='money'||a.app==='tally'||a.app==='razorpay';
const promiseLine=t=>t.st==='done'?'Finished':t.wait?'Waiting for '+t.wait:t.stuck?t.stuck:t.due?`${t.who===S.me?'You':first(t.who)} said by ${whenBy(t.due)}`:t.nw?`${t.who===S.me?'You have':first(t.who)+' has'} not answered yet`:t.who===S.me?'':'No time given';
// What this person should do first: a yes others wait for, then a question to answer, then their own work.
function nextUp(){
  const mine=S.tasks.filter(t=>t.who===S.me&&t.st!=='done');
  return [...waits().map(a=>({k:'ask',x:a})),...mine.filter(t=>t.nw&&!t.due&&!t.wait).map(t=>({k:'new',x:t})),...openQs().filter(q=>q.who===S.me).sort((a,b)=>a.t-b.t).filter(q=>!(q.later>Date.now())).map(q=>({k:'q',x:q})),...mine.filter(t=>!(t.nw&&!t.due)&&!t.wait).sort((a,b)=>(a.due||9e15)-(b.due||9e15)||a.t-b.t).map(t=>({k:'task',x:t}))];
}
const canRead=()=>'speechSynthesis'in window;
const readText=n=>n?.k==='q'?`${first(n.x.from)} needs an answer. ${qMsg(n.x).en||qMsg(n.x).text}`:n?n.k==='ask'?`${first(n.x.from)} asks for a yes. ${n.x.title}.${n.x.amount?' '+NF(n.x.amount)+' rupees.':''}`:n.k==='new'?`New work for you. ${n.x.title}. Can you do it?`:`Next for you. ${n.x.title}. ${promiseLine(n.x)}.`:'Nothing needs you now.';
// One line that matters most. If nobody looked, the card says so.
const keyFact=a=>{const t=a.bad||a.warn||a.checks?.[0];return `<div class="${a.bad?'warn':'soft'} row">${ic(a.bad?'triangle-alert':a.warn?'eye':t?'check':'info','s')}<span>${esc(t||'Not checked')}</span></div>`};
function nextCard(){
  const l=nextUp(),n=l[0],more=l.length>1?`<span class="badge">${l.length-1} more after this</span>`:'',read=canRead()?`<button class="ib" data-do="aloud" aria-label="Read it to me">${ic('volume-2')}</button>`:'';
  if(!n)return `<section class="next"><div class="row"><span class="grow soft">Next for you</span>${read}</div><h2>Nothing needs you now</h2><p class="soft">When something does, it shows here.</p></section>`;
  if(n.k==='q'){const q=n.x,m=qMsg(q),c=findMsg(q.m)[0];return `<section class="next"><div class="row"><span class="grow soft">${first(q.from)} needs an answer</span>${more}${read}</div><h2>${esc(m.en||m.text)}</h2><p class="soft">In ${esc(cname(c))}, ${ago(m.t)}${q.later?`. You said ${whenBy(q.later)}`:''}</p><button class="btn go" data-do="qans" data-id="${q.id}">${ic('reply')}Answer</button><div class="pair"><button class="btn" data-do="qlater" data-id="${q.id}">Tomorrow</button><button class="btn" data-do="qnot" data-id="${q.id}">Not me</button></div><button class="link" data-do="qdone" data-id="${q.id}">Already answered</button></section>`}
  const x=n.x,b={
   ask:x.bad?`<button class="btn go" data-do="go" data-id="ask-${x.id}">Look at it</button>`:`<div class="pair"><button class="btn go" data-do="yes" data-id="${x.id}">${ic('check')}Yes</button><button class="btn" data-do="no" data-id="${x.id}">${ic('x')}No</button></div><button class="link" data-do="go" data-id="ask-${x.id}">See the facts first</button>`,
   new:`<button class="btn go" data-do="prom" data-id="${x.id}" data-to="${nextGap()[1]}">${ic('check')}${nextGap()[0]}</button><div class="pair"><button class="btn" data-do="promday" data-id="${x.id}">Another time</button><button class="btn" data-do="cant" data-id="${x.id}">I can't</button></div>`,
   task:`<div class="pair"><button class="btn go" data-do="move" data-id="${x.id}" data-to="done">${ic('check')}Done</button><button class="btn" data-do="cant" data-id="${x.id}">${ic('hourglass')}I'm stuck</button></div><button class="link" data-do="go" data-id="task-${x.id}">See more</button>`}[n.k];
  return `<section class="next"><div class="row"><span class="grow soft">${n.k==='ask'?first(x.from)+' asks for your yes':n.k==='new'?`New from ${P(x.by||'asha').name}`:'Next for you'}</span>${more}${read}</div>
  <h2>${esc(x.title)}</h2><p class="soft">${n.k==='ask'?`${x.amount?`<b class="ink">${rs(x.amount)}</b>, `:''}waiting ${ago(x.t)}${x.for?', for '+first(x.for):''}`:n.k==='new'?'Can you do it? Your answer goes back to them.':esc(promiseLine(x))||`<button class="link" data-do="promday" data-id="${x.id}">Say when you'll finish</button>`}</p>${n.k==='ask'?keyFact(x):''}${b}</section>`;
}
// The Day Sheet: at most seven lines, the oldest blocker first. Nothing here ranks people.
function dayLines(){
  const now=Date.now(),carried=id=>(S.carry[id]||0)>now;
  const A1=S.asks.filter(a=>a.status==='wait'&&seesAsk(a)&&!carried(a.id)&&(!a.priv||a.who===S.me)).map(a=>({id:a.id,k:'ask',t:a.t,title:a.title,who:a.who,say:`${a.who===S.me?'With you':'With '+first(a.who)} for ${ago(a.t)}`}));
  const T=S.tasks.filter(t=>t.st!=='done'&&seesTask(t)&&!carried(t.id)&&(t.stuck||t.wait||(t.due&&t.due<now)||(t.nw&&!t.due&&now-t.t>H))).map(t=>({id:t.id,k:'task',t:t.t,title:t.title,who:t.who,say:t.due&&t.due<now&&!t.wait?`${first(t.who)} said by ${whenBy(t.due)}`:promiseLine(t)}));
  return [...A1,...T].sort((a,b)=>a.t-b.t);
}
function daySheet(){
  const all=dayLines(),l=all.slice(0,7);
  return `<div class="row"><h2 class="grow">Day Sheet</h2><span class="soft small">${wkday(Date.now())==='today'?new Date().toLocaleDateString('en-IN',{weekday:'long',day:'numeric',month:'long'}):''}</span></div>
  ${l.length?`<div class="card flush">${l.map(x=>`<button class="dline" data-do="line" data-id="${x.id}" data-to="${x.k}">${face(x.who,'m')}<span class="grow"><b>${esc(x.title)}</b><br><span class="small soft">${esc(x.say)}</span></span>${ic('chevron-right','s')}</button>`).join('')}</div>${all.length>7?`<p class="small soft">${all.length-7} more can wait. The oldest come first.</p>`:''}`:`<div class="card">${ic('sun')}<p style="margin-top:8px"><b>Nothing is stuck today.</b></p></div>`}`;
}
const keepsHappening=()=>isOwner()&&!S.three?`<section class="card three"><span class="badge">${ic('repeat')}This keeps happening</span><h3>The rate is missing on dispatch slips</h3><p class="soft">Three people said so in the interviews, about 20 times a month. Each time, someone stops and calls Imran.</p><div class="btns"><button class="btn go" data-do="three" data-id="yes">Fix this first</button><button class="btn" data-do="three" data-id="no">Not now</button></div></section>`:S.three==='yes'&&isOwner()?`<div class="card row">${ic('repeat')}<span class="grow"><b>Missing rates on dispatch slips</b><br><span class="small soft">Devil will draft a fix. You see it before anything changes.</span></span></div>`:'';
function todayTab(){
  const a=away(S.me),asked=S.asks.filter(x=>x.from===S.me).sort((x,y)=>(y.status==='wait')-(x.status==='wait')||(x.status==='wait'?x.t-y.t:y.t-x.t)),mine=asked.slice(0,5);
  const st=x=>x.status==='wait'&&away(x.who)?`${first(x.who)} is back ${backOn(away(x.who).until)}${x.now?'. Asked as urgent':''}`:x.status==='wait'?`With ${first(x.who)}${x.for?', for '+first(x.for):''}, ${ago(x.t)}`:x.status==='yes'?`${first(x.done||x.who)} said yes`:`${first(x.done||x.who)} said no${x.why?': '+esc(x.why):''}`;
  return `<div class="today">${a?`<div class="card row">${ic('calendar-off')}<span class="grow"><b>You are back ${backOn(a.until)}</b><br><span class="small soft">${first(a.to)} ${leads()?'answers':'has your tasks'} for now.</span></span><button class="btn q" data-do="back2">I'm back</button></div>`:''}
  ${nextCard()}
  <div class="pair"><button class="bigb" data-do="askfor">${ic('hand-helping')}<b>Ask for something</b></button><button class="bigb" data-do="awayf">${ic('calendar-off')}<b>I'll be away</b></button></div>
  ${leads()?daySheet()+keepsHappening():''}
  ${openQs().some(q=>q.from===S.me)?`<h2>Answers you wait for</h2><div class="card flush">${openQs().filter(q=>q.from===S.me).map(q=>`<div class="dline">${face(q.who,'m')}<span class="grow"><b>${esc((qMsg(q).en||qMsg(q).text).slice(0,90))}</b><br><span class="small soft">${q.later?`${first(q.who)} said ${whenBy(q.later)}`:`With ${first(q.who)}, ${ago(q.t)}`}</span></span><button class="btn q" data-do="qdone" data-id="${q.id}">Got it</button></div>`).join('')}</div>`:''}
  ${mine.length?`<h2>What you asked for</h2><div class="card flush">${mine.map(x=>`<button class="dline" data-do="go" data-id="ask-${x.id}">${ic({wait:'clock',yes:'check-check',no:'x'}[x.status])}<span class="grow"><b>${esc(x.title)}</b><br><span class="small soft">${st(x)}</span></span>${ic('chevron-right','s')}</button>`).join('')}</div>${asked.length>5?`<button class="link" data-do="tab" data-id="you">See all ${asked.length}</button>`:''}`:''}
  ${['divya','ravi','asha'].includes(S.me)?`<button class="card row" data-do="go" data-id="wa">${ic('share-2')}<span class="grow"><b>A customer wrote on WhatsApp</b><br><span class="small soft">${S.wa?'See where the order change stands':'See how that message becomes work'}</span></span>${ic('chevron-right')}</button>`:''}
  <button class="link" data-do="go" data-id="sees">What ${isOwner()?'you can':'the owner can'} see about ${isOwner()?'your staff':'you'}</button></div>`;
}
const NEEDS=[['leave','calendar','Leave'],['money','wallet','Money to buy'],['fix','wrench','Something is broken'],['adv','lock','Salary advance'],['discount','handshake','A discount'],['other','ellipsis','Something else']];
const WAITS=[['person','user','A person'],['stock','package','Material or stock'],['urgent','zap','Something urgent came first'],['big','expand','It is bigger than we thought']];
// Sends a request to whoever may decide. If that person is away, their stand-in gets it at once.
function askSend(kind,title,amount,facts,priv,want){
  const can=deciders(kind,amount,S.me);let who=want&&can.includes(want)?want:can[0],f='';const a=away(who);
  if(a&&!priv&&can.includes(a.to)){f=who;who=a.to}
  const x={id:nid('a'),title,amount,from:S.me,who,t:Date.now(),status:'wait',kind,facts,checks:[],...(priv?{priv:1}:{}),...(f?{for:f}:{})};
  S.asks.unshift(x);log(`Asked ${first(who)} to approve "${title}"`,{ask:x.id});put(dm(S.me,who),{text:'Can you say yes to this?',ask:x.id});return x;
}

// ---------- drawing ----------
const last={};
function set(id,html){if(last[id]===html)return false;last[id]=html;$(id).innerHTML=html;return true}
function draw(){
  sync();const [r,id]=route();if(!['bell','me'].includes(r))S.side=sideOf(r,id);const v=(V[r]||V.chats)(id),key=r+'-'+id,fresh=key!==lastRoute;
  const root=ROOTS.includes(r)||!V[r],view=$('view'),y=view.scrollTop,atEnd=view.scrollHeight-y-view.clientHeight<90;
  if(r==='chat'&&chatBy(id)?.who.includes(S.me))S.read[S.me][id]=Date.now();
  document.documentElement.dataset.look=S.look;document.body.classList.toggle('deep',!root);document.body.classList.toggle('wide',r==='lesson');
  const per=S.side==='me',nA=(per?palAlerts():alerts()).length,nC=myChats().filter(unread).length,nP=palChats().filter(unread).length+(S.per.asks[S.me]||[]).length,nW=waits().length;document.body.classList.toggle('per',per);
  $('top').className=root?'':'sub';
  set('top',root?`<h1><span class="cut">${v.title}</span>${per&&r!=='mine'?`<span class="badge">${ic('lock')}Personal</span>`:''}</h1>${['work','mine'].includes(r)?`<button class="swap" data-do="side" data-id="${per?'work':'me'}" aria-label="Switch to ${per?'Work':'Personal'}">${ic('repeat','s')}${per?'Work':'Personal'}</button>`:''}${per?'':`<button class="ib" data-do="find" aria-label="Search work">${ic('search')}</button>`}<button class="ib" data-do="go" data-id="bell" aria-label="Alerts, ${nA}">${ic('bell')}${nA?`<span class="dot">${nA}</span>`:''}</button><button class="ib" data-do="go" data-id="me" aria-label="You">${face(S.me,'m')}</button>`
    :`<button class="ib" data-do="back" aria-label="Back">${ic('arrow-left')}</button>${v.head}`);
  const other2=per?nC+nW:nP,name=per?'Work':'Personal';
  const T=([k,i,n],j)=>{const c=[per?palChats().filter(unread).length:nC,0,per?0:nW,0,per?(S.per.asks[S.me]||[]).length:0][j],on=r===k||(j===0&&!V[r]);
    return `<button data-do="root" data-id="${k}" class="${on?'on':''} ${j===2?'mid':''}" ${j===2?`data-hold aria-label="${n}${c?', '+c+' waiting':''}. Press and hold for ${name}${other2?', '+other2+' new there':''}"`:''}>${j===2?`<i>${ic(i)}<b></b></i>`:ic(i)}<span>${n}</span>${c?`<span class="dot">${c}</span>`:''}${j===2&&other2?'<u></u>':''}</button>`};
  const L=myLoc();set('loc',L?`<div class="locbar">${ic('map-pin','s')}<button class="grow" data-do="locgo">${per?'Location on for '+L.to.map(first).join(', ')+', '+left(L.until):'Your location is on'}</button><button data-do="locoff"><b>Stop</b></button></div>`:'');
  set('tabs',`<div class="brand">${face('devil','m')}Devil Circle</div>`+SIDES[per?'me':'work'].map(T).join('')+(S.flipped||!['work','mine'].includes(r)?'':`<div class="tip"><span>Press and hold for ${name}</span><button data-do="tipoff" aria-label="Got it">${ic('x','s')}</button></div>`));
  const F=root&&!(r==='work'&&tab==='today'&&wt!=='learn')?FABS[r]:null;set('fab',F?`<button data-do="${F[0]}" ${F[1]?`data-id="${F[1]}"`:''} aria-label="${F[2]}">${ic(F[3])}</button>`:'');
  const a=document.activeElement,fid=a&&a.id==='q'?a.selectionStart:null;
  const strips=[...view.querySelectorAll('.seg,.board,.stories,.rail')].map(e=>e.scrollLeft);
  if(set('view',v.html)&&!fresh)view.querySelectorAll('.seg,.board,.stories,.rail').forEach((e,i)=>e.scrollLeft=strips[i]||0);
  view.querySelectorAll('.seg .on').forEach(e=>{const s=e.parentElement;s.scrollLeft+=Math.max(0,e.getBoundingClientRect().right-s.getBoundingClientRect().right+16)-Math.max(0,s.getBoundingClientRect().left-e.getBoundingClientRect().left+16)});
  if(fid!==null&&$('q')){$('q').focus();$('q').setSelectionRange(fid,fid)}
  if(set('foot',v.foot||'')||fresh){const s=$('say');if(s){s.value=S.drafts[S.me+key]||'';size(s)}}
  if($('quo'))$('quo').innerHTML=quote?`<div class="row" style="padding:0 6px 7px"><span class="quo grow"><b>${esc(P(quote.by).name)}</b><br>${esc(quote.text.slice(0,80))}</span><button class="ib" data-do="noquote" aria-label="Cancel reply">${ic('x')}</button></div>`:'';
  set('side',per?`<h2>Personal chats</h2>${palChats().map(chatLine).join('')}`:r==='chat'&&by(S.chats,id)?.srv&&by(S.chats,id).who.includes(S.me)?`<h2>${esc(srv(by(S.chats,id).srv).name)}</h2>${roomList(srv(by(S.chats,id).srv))}`:['chat','chats','work'].includes(r)?`<h2>Chats</h2>${myChats().map(chatLine).join('')}`:`<div class="list" style="padding-top:0"><h2 style="padding:0">Waiting for you</h2>${waits().slice(0,3).map(x=>askCard(x)).join('')||'<span class="soft">Nothing right now.</span>'}<h2 style="padding:0">Stuck</h2>${stuck().map(taskCard).join('')||'<span class="soft">Nothing is stuck.</span>'}</div>`);
  if(fresh)view.scrollTop=v.end?view.scrollHeight:0;else view.scrollTop=v.end&&atEnd?view.scrollHeight:y;
  const rail=view.querySelector('.rail'),at=rail?.querySelector('.on');if(fresh&&at)rail.scrollLeft=at.offsetLeft-rail.clientWidth/2+38;
  // With very large text, only the button you are on keeps its word.
  const B=document.body;B.classList.remove('tight');if([...document.querySelectorAll('#tabs button>span:not(.dot),#top h1 .cut')].some(e=>e.scrollWidth>e.clientWidth+1||e.scrollWidth>(e.closest('button')?.clientWidth||9e9)))B.classList.add('tight');
  lastRoute=key;save();
}
const size=s=>{s.style.height='46px';s.style.height=Math.min(120,s.scrollHeight+2)+'px'};
function closeOver(){clearTimeout(storyT);story=null;$('over').innerHTML=''}
const hush=()=>{clearTimeout(toastT);$('toast').innerHTML=''};
function sheet(h){hush();$('over').innerHTML=`<div class="veil" data-do="shut"><div class="sheet" role="dialog" aria-modal="true">${h}</div></div>`}

// ---------- stories ----------
function playStory(i){
  const L=storyList();clearTimeout(storyT);
  if(i<0)i=0;if(i>=L.length){closeOver();draw();return}
  hush();const s=L[i];story=i;if(!S.seen[S.me].includes(s.id))S.seen[S.me].push(s.id);save();
  $('over').innerHTML=`<div class="story" role="dialog" aria-label="Update from ${first(s.by)}"><div class="in"><div class="bars">${L.map((_,j)=>`<i class="${j<i?'done':j===i?'now':''}"><b></b></i>`).join('')}</div>
  <div class="row" style="padding:2px 8px 10px 12px">${face(s.by)}<span class="grow"><b>${esc(P(s.by).name)}</b><br><span class="small">${ago(s.t)==='now'?'Just now':ago(s.t)+' ago'}</span></span><button class="ib" data-do="endstory" aria-label="Close">${ic('x')}</button></div>
  <div class="shot ${s.pic?'':'txt'}">${s.pic?(SCENES[s.pic]||`<img src="${esc(s.pic)}" alt="">`):''}<p>${esc(s.text)}</p><div class="nav"><button data-do="step" data-id="-1" aria-label="Previous"></button><button data-do="step" data-id="1" aria-label="Next"></button></div></div></div>
  ${s.by===S.me?'':`<div class="type"><input id="sr" placeholder="Reply to ${first(s.by)}" aria-label="Reply"><button class="ib snd" data-do="sreply" data-id="${s.id}" aria-label="Send">${ic('send')}</button></div>`}</div>`;
  storyT=setTimeout(function n(){if($('sr')&&(document.activeElement===$('sr')||$('sr').value)){storyT=setTimeout(n,3000);return}playStory(i+1)},6000);
}

// ---------- making new things ----------
const KINDS={post:['Post','message-square'],photo:['Photo','camera'],ask:['Ask for a yes','circle-check-big'],task:['Task','list-checks'],poll:['Vote','chart-column'],thanks:['Thank someone','award'],notice:['Notice','megaphone'],story:['Update for today','clock']};
function form(k,pre={}){
  sheetFor=k;photo='';if(k!=='task')S.src=S.srcChat='';
  const who=(l,ids)=>`<label class="f">${l}<select id="fw">${ids.map(p=>`<option value="${p}" ${pre.p===p?'selected':''}>${esc(P(p).name)}, ${esc(P(p).role)}</option>`).join('')}</select></label>`;
  const text=(l,ph)=>`<label class="f">${l}<textarea id="ft" placeholder="${ph}">${esc(pre.text||'')}</textarea></label>`,line=(id,l,ph,x='')=>`<label class="f">${l}<input id="${id}" placeholder="${ph}" autocomplete="off" ${x} value="${esc(id==='ft'?pre.text||'':'')}"></label>`;
  const pics=`<div id="fp"></div><button class="btn q" data-do="photo" style="margin-bottom:12px">${ic('image','s')}Add a photo</button>`;
  const others=STAFF.filter(p=>p!==S.me);
  const to=k=>{const l=mySrvs().filter(s=>can(s,k));return `<label class="f">Who sees it?<select id="fs">${l.map(s=>`<option value="${s.id}" ${s.id===(pre.srv||'hq')?'selected':''}>${esc(s.name)}</option>`).join('')}</select></label>`};
  if(k==='notice'&&!mySrvs().some(s=>can(s,'notice'))){sheet(`<h2>Notice</h2><p>None of your roles lets you send a notice. Ask a lead, or share a post instead.</p><button class="btn go" style="width:100%;margin-top:14px" data-do="new" data-id="post">Write a post</button>`);return}
  const F={post:()=>text('What is happening?','Share news from your work')+to('post')+pics,photo:()=>pics+text('Say something about it','What are we looking at?')+to('post'),story:()=>text('Your update','It disappears after 24 hours')+pics,
   notice:()=>text('Notice','Each person will be asked to confirm they have read it')+to('notice'),thanks:()=>who('Who helped?',others)+text('What did they do?','Be specific'),
   poll:()=>line('ft','Question','What should we decide?')+line('o1','First choice','')+line('o2','Second choice','')+line('o3','Third choice, if any','')+to('post'),
   task:()=>line('ft','What needs doing?','For example, count the empty jars')+who('Who will do it?',STAFF),
   ask:()=>line('ft','What do you need a yes for?','For example, buy 2 new weighing scales')+line('fm','Amount in rupees, if any','0','inputmode="decimal"')+`<label class="f">What kind?<select id="fk">${Object.entries(RULES).map(([i,r])=>`<option value="${i}" ${i==='other'?'selected':''}>${r.name}</option>`).join('')}</select></label>`+who('Who decides? Your company rules pick who can.',deciders('other',0,S.me))+`<label class="f">Why?<textarea id="fy" placeholder="One line is enough"></textarea></label>`};
  sheet(`<h2>${KINDS[k][0]}</h2>${F[k]()}<button class="btn go" style="width:100%" data-do="make" data-id="${k}">${{ask:'Send request',task:'Give task',thanks:'Say thanks',notice:'Send notice'}[k]||'Post'}</button>`);
  if(k==='photo')$('pick').click();
}
function make(k){
  const g=i=>($(i)?.value||'').trim(),t=g('ft'),w=g('fw');
  if(!t&&!photo){toast('Write something first');$('ft')?.focus();return}
  const base={id:nid('p'),by:S.me,t:Date.now(),text:t,likes:[],talk:[]};if(g('fs')&&g('fs')!=='hq')base.srv=g('fs');if(photo)base.pic=photo;
  if(k==='story')S.stories.unshift({id:base.id,by:S.me,t:base.t,text:t,pic:photo});
  else if(k==='task'){const id=addTask(t,w,S.src,S.srcChat);S.src=S.srcChat='';closeOver();toast(`Given to ${w===S.me?'you':first(w)}`);go('task-'+id);return}
  else if(k==='ask'){const n=g('fm')?rupees(g('fm')):0,kd=g('fk'),a={id:nid('a'),title:t,amount:n,from:S.me,who:w,t:Date.now(),status:'wait',facts:g('fy')?[['Why',g('fy')]]:[],checks:[]};
    if(!(n>=0)){toast('Write the amount like 1500 or 1500.50');return}
    if(!deciders(kd,n,S.me).includes(w)){toast('That person cannot decide this');return}
    S.asks.unshift(a);log(`Asked ${first(w)} to approve "${t}"`,{ask:a.id});put(dm(S.me,w),{text:'Can you say yes to this?',ask:a.id});closeOver();toast(`Sent to ${first(w)}`);go('ask-'+a.id);return}
  else if(k==='poll'){const o=[g('o1'),g('o2'),g('o3')].filter(Boolean);if(o.length<2){toast('Add at least two choices');return}S.posts.unshift({...base,kind:'poll',opts:o.map(x=>[x,[]])})}
  else S.posts.unshift({...base,...(k==='thanks'?{kind:'thanks',to:w}:k==='notice'?{kind:'notice',ack:[]}:{})});
  desk='company';photo='';closeOver();toast('Posted');lastRoute='';go('home');
}
function addTask(title,who,from,chat){const id=nid('t');S.tasks.unshift({id,title,who,by:S.me,st:'todo',t:Date.now(),...(who!==S.me?{nw:1}:{}),from:from||'',chat:chat||''});log(`Gave ${first(who)} the task "${title}"`,{task:id});
  if(who!==S.me)put(dm(S.me,who),{text:'New task for you.',task:id});return id}

// ---------- the assistant: fixed rules over the sample records ----------
function answer(t,c){
  const s=t.toLowerCase().replace(/@devil/g,'').trim(),room=c.srv?srv(c.srv):null,shared=!c.who.includes('devil');
  // In a room, Devil says only what everyone there may know. Private lists go to the person's own chat with Devil.
  const open=x=>!shared||!x.chat||x.chat===c.id,W=waits(),K=stuck().filter(open);
  const block=id=>room&&!can(room,'apps')?'Your role here does not let you ask about apps.':room&&!room.apps.includes(id)?`${app(id).name} is not shared with this server. A lead can share it.`:!appFor(id)?`You do not have access to ${app(id).name}. ${first(STAFF.find(p=>level(p)==='owner'))} decides that.`:'';
  if(shared&&/wait|approv|pending|for me|catch|summar/.test(s)){const d=dm(S.me,'devil');put(d,{by:'devil',...answer(t,d)});return{text:'That is about your own work, so I sent it to you privately.'}}
  let m=s.match(/^(?:please\s+)?(?:ask|tell|assign|get)\s+(\w+)\s+(?:to\s+)?(.{3,})/);
  if(m){const p=STAFF.find(x=>x===m[1]||(m[1]==='me'&&x===S.me));if(p){const what=m[2][0].toUpperCase()+m[2].slice(1).replace(/[.?]+$/,'');return{text:`Shall I give ${p===S.me?'you':first(p)} this task: "${what}"?`,offer:{who:p,title:what}}}}
  const p=STAFF.find(x=>s.includes(x));
  if(/stuck|late|delay|problem/.test(s))return{text:K.length?`${K.length} ${K.length>1?'things are':'thing is'} stuck.\n${K.map(x=>`• ${x.title}. ${x.stuck}. ${first(x.who)} has it.`).join('\n')}`:'Nothing is stuck right now.',src:'From your tasks'};
  if(/wait|approv|pending|for me/.test(s)){const n=W.reduce((a,x)=>a+(x.amount||0),0);return{text:W.length?`${W.length} waiting for you${n?', worth '+rs(n)+' in all':''}.\n${W.map(x=>'• '+x.title+(x.amount?', '+rs(x.amount):'')).join('\n')}`:'Nothing is waiting for you.',src:'From your requests',ask:W[0]?.id}}
  if(/turmeric|stock|left|chilli|jaggery|cumin/.test(s)){const k=[['turmeric','640 kg of turmeric. At this week\'s pace that is about 8 days.'],['chilli','480 kg of chilli came in today. 20 kg more is due on Monday.'],['jaggery','210 kg of jaggery. Festival orders are using it faster than usual.'],['cumin','The cumin delivery is not entered yet, so I cannot be sure. Suresh has that task.']].find(x=>s.includes(x[0]));const no=block('tally');if(no)return{text:no};return{text:k?k[1]:'Which item? I can check turmeric, chilli, jaggery or cumin.',src:k?'Sample figure, as if from TallyPrime':''}}
  if(/busy|who is|doing what|free/.test(s)&&!p)return{text:STAFF.map(x=>[x,S.tasks.filter(y=>y.who===x&&y.st!=='done'&&seesTask(y)&&open(y)).length]).sort((a,b)=>b[1]-a[1]).map(([x,n])=>`• ${first(x)}: ${n||'no'} open ${n===1?'task':'tasks'}`).join('\n'),src:'From your tasks'};
  if(p){const T=S.tasks.filter(x=>x.who===p&&x.st!=='done'&&seesTask(x)&&open(x));return{text:T.length?`${first(p)} has ${T.length} open:\n${T.map(x=>'• '+x.title+' ('+ST[x.st].toLowerCase()+')').join('\n')}`:`${first(p)} has no open tasks.`,src:'From your tasks'}}
  if(/catch|summar|today|happen|news/.test(s))return{text:`Here is today.\n• ${W.length} waiting for you\n• ${K.length} stuck\n${posts().filter(x=>x.by!=='devil'&&x.by!==S.me).slice(0,3).map(x=>`• ${first(x.by)}: ${x.en||x.text}`).join('\n')}`,src:'From the feed and your work'};
  return{text:'This sample only knows a few things: what is waiting, what is stuck, who is busy, stock, and handing out tasks. The real one would use AI and your connected apps.'};
}
const PLINES=['Ha, yes!','Okay, see you then.','Tell me everything later.','Send a photo!'];
const LINES=['Okay, noted.','Seen. I will do it.','Thanks for telling me.','Give me ten minutes.'];
function respond(c,text){
  const bot=c.who.includes('devil')||(!c.per&&/@devil/i.test(text)),me=S.me;
  const crowd=c.who.filter(p=>p!==me&&canSay(c,p)),who=bot?'devil':crowd[c.msgs.length%Math.max(1,crowd.length)];
  if(!who||(!bot&&(c.auto||0)>=3))return;
  const cid=c.id,ans=bot?answer(text,c):{text:(c.per?PLINES:LINES)[(c.auto||0)%LINES.length]};
  setTimeout(()=>{typing=cid;draw()},500);
  setTimeout(()=>{typing='';const x=chatBy(cid);if(x&&S.me===me){x.auto=(x.auto||0)+(bot?0:1);put(x,{by:who,...ans})}draw();if(route()[1]===cid)$('view').scrollTop=1e9},1700);
}
function send(text,pc){
  const c=chatBy(route()[1]);text=(text||'').trim();if(!c||!canSay(c)||(!text&&!pc))return;
  put(c,{text,pic:pc,re:quote?.id});if(quote)for(const x of S.qs)if(x.m===quote.id&&x.who===S.me&&!x.end)qEnd(x,'done');quote=null;delete S.drafts[S.me+'chat-'+c.id];
  const s=$('say');if(s){s.value='';size(s);}draw();$('view').scrollTop=1e9;if(text)respond(c,text);
}

// ---------- actions ----------
const findMsg=id=>{for(const c of[...S.chats,...S.per.chats]){const m=by(c.msgs,id);if(m)return[c,m]}return[]};
function decide(a,ok,why){
  if(!mayDecide(a)){closeOver();toast('This one is not yours to decide');return}
  keep();a.status=ok?'yes':'no';a.done=S.me;a.doneT=Date.now();a.why=why||'';log(`${ok?'Approved':'Turned down'} "${a.title}"${why?': '+why:''}`,{ask:a.id});
  const c=(a.chat&&by(S.chats,a.chat))||dm(S.me,a.from);put(c,{by:'devil',text:`${first(S.me)} ${ok?'approved':'turned down'} "${a.title}".${why?' Reason: '+why:''}`});
  closeOver();toast(ok?`Approved. ${first(a.from)} knows.`:`Turned down. ${first(a.from)} knows.`,true);draw();
}
const A={
 go:d=>go(d.id),back,root:d=>{q='';cat='all';if(route()[0]===d.id)$('view').scrollTo({top:0,behavior:'smooth'});go(d.id)},
 find(){q='';go('search');setTimeout(()=>$('q')?.focus(),60)},try:d=>{q=d.id;draw()},
 work:d=>{wt='mine';tab=d.id;go('work')},tab:d=>{tab=d.id;draw();$('view').scrollTop=0},mine:d=>{mine=!!d.id;draw()},cat:d=>{cat=d.id;draw();$('view').scrollTop=0},
 dm:d=>go('chat-'+dm(S.me,d.id).id),shut:(d,ev)=>{if(ev.target.classList.contains('veil'))closeOver()},
 undo(){if(undoTo){S=JSON.parse(undoTo);undoTo=null;$('toast').innerHTML='';draw();toast('Undone')}},
 like(d){const l=by(S.posts,d.id).likes,i=l.indexOf(S.me);i<0?l.push(S.me):l.splice(i,1);draw()},
 vote(d){by(S.posts,d.id).opts.forEach((o,i)=>{const k=o[1].indexOf(S.me);if(k>=0)o[1].splice(k,1);else if(i==d.i)o[1].push(S.me)});draw()},
 ack(d){const p=by(S.posts,d.id);p.ack.push(S.me);log('Read the notice from '+first(p.by));draw()},
 remind(d){const p=by(S.posts,d.id),l=STAFF.filter(x=>x!==p.by&&!p.ack.includes(x));l.forEach(x=>put(dm(S.me,x),{text:'Please read the notice in the feed.'}));toast('Reminded '+l.map(first).join(' and '));draw()},
 lang:d=>{shown[d.id]=!shown[d.id];draw()},
 yes(d){const a=by(S.asks,d.id);if(a.bad&&!a.okwhy&&mayDecide(a)){sheet(`<h2>A check failed</h2><p>${esc(a.bad)}</p><label class="f" style="margin-top:12px">Why is a yes still right?<input id="yw" autocomplete="off"></label><button class="btn go" style="width:100%" data-do="yeswhy" data-id="${a.id}">Say yes with this reason</button>`);return}if(isMoney(a)&&a.amount>10000&&mayDecide(a)){sheet(`<h2>Confirm it is you</h2><p><b>${rs(a.amount)}</b><br>${esc(a.title)}</p><button class="btn go" style="width:100%;margin-top:14px;min-height:58px" data-do="confirmyes" data-id="${a.id}">${ic('fingerprint')}Use fingerprint or PIN</button><p class="small soft" style="margin-top:10px">Sample only. The real app asks for your phone's own lock before a yes to money, so a message that looks like it is from you cannot move money.</p>`);return}decide(a,true,a.okwhy)},
 no(d){sheet(`<h2>Why not?</h2><div class="row wrap" style="margin-bottom:12px">${['Too costly','Not now','Need more details'].map(x=>`<button class="btn q" data-do="why" data-id="${d.id}" data-to="${x}">${x}</button>`).join('')}</div><label class="f">Or write a reason<input id="fr" autocomplete="off"></label><button class="btn go" style="width:100%" data-do="why" data-id="${d.id}">Turn down</button>`)},
 why(d){const w=d.to||$('fr').value.trim();if(!w){toast('Give a short reason');return}decide(by(S.asks,d.id),false,w)},
 nudge(d){const t=by(S.tasks,d.id);put(dm(S.me,t.who),{text:'Can you look at this today?',task:t.id});log(`Nudged ${first(t.who)} about "${t.title}"`);toast(`Sent ${first(t.who)} a message`);draw()},
 nudgeask(d){const a=by(S.asks,d.id);put(dm(S.me,a.who),{text:'A gentle reminder about this.',ask:a.id});toast(`Reminded ${first(a.who)}`);draw()},
 take(d){keep();const t=by(S.tasks,d.id);log(`Took "${t.title}" from ${first(t.who)}`);t.who=S.me;t.st='doing';toast('It is yours now',true);draw()},
 move(d){const t=by(S.tasks,d.id);if(t.st===d.to)return;keep();t.st=d.to;if(d.to==='done'){t.stuck='';delete t.wait;delete t.nw;log(`Finished "${t.title}"`)}toast('Moved to '+ST[d.to],true);draw()},
 pass(d){sheet(`<h2>Who should do it?</h2>${STAFF.map(p=>`<button class="pickrow" data-do="give" data-id="${d.id}" data-to="${p}">${face(p)}<span><b>${esc(P(p).name)}</b><br><span class="small soft">${esc(P(p).role)}</span></span></button>`).join('')}`)},
 give(d){keep();const t=by(S.tasks,d.id);t.who=d.to;log(`Gave "${t.title}" to ${first(d.to)}`);delete t.due;delete t.wait;t.stuck='';if(d.to!==S.me){t.nw=1;t.by=S.me;t.t=Date.now()}closeOver();toast(`${first(d.to)} has it now`,true);draw()},
 postmenu(d){const p=by(S.posts,d.id);sheet(`<button class="pickrow" data-do="topost" data-id="${p.id}">${ic('list-checks')}Make a task from this</button><button class="pickrow" data-do="toask" data-id="${p.id}">${ic('circle-check-big')}Ask someone for a yes</button>${p.by===S.me?`<button class="pickrow" data-do="del" data-id="${p.id}">${ic('trash-2')}Delete post</button>`:''}`)},
 del(d){keep();S.posts=S.posts.filter(p=>p.id!==d.id);closeOver();toast('Post deleted',true);if(route()[0]==='post')go('home');else draw()},
 topost(d){const p=by(S.posts,d.id);S.srcChat='';S.src=first(p.by)+': '+(p.en||p.text);form('task',{p:P(p.by).bot?S.me:p.by,text:(p.en||p.text).slice(0,80)})},
 toask(d){const p=by(S.posts,d.id);form('ask',{text:(p.en||p.text).slice(0,80)})},
 msgmenu(d){const[c,m]=findMsg(d.id);sheet(`<div class="reacts">${[['heart','Love it'],['check','Got it'],['hand-helping','Thanks']].map(([i,n])=>`<button data-do="react" data-id="${m.id}" data-to="${i}">${ic(i,'s')}${n}</button>`).join('')}</div><button class="pickrow" data-do="quote" data-id="${m.id}">${ic('reply')}Reply</button>${!c.per&&m.by===S.me?`<button class="pickrow" data-do="qask" data-id="${m.id}">${ic('hourglass')}I still need an answer</button>`:''}${c.per?'':`<button class="pickrow" data-do="msgtask" data-id="${m.id}">${ic('list-checks')}Make a task from this</button><button class="pickrow" data-do="msgask" data-id="${m.id}">${ic('circle-check-big')}Ask someone for a yes</button>`}<button class="pickrow" data-do="copy" data-id="${m.id}">${ic('copy')}Copy</button>${canWipe(d.id)?`<button class="pickrow" data-do="wipe" data-id="${m.id}">${ic('trash-2')}Remove message</button>`:''}`)},
 react(d){const[,m]=findMsg(d.id);m.like=m.like||{};if(m.like[S.me]===d.to)delete m.like[S.me];else m.like[S.me]=d.to;closeOver();draw()},
 quote(d){quote=findMsg(d.id)[1];closeOver();draw();$('say')?.focus()},noquote(){quote=null;draw()},
 msgtask(d){const[c,m]=findMsg(d.id);S.src=first(m.by)+' in '+cname(c)+': '+(m.en||m.text);S.srcChat=c.id;form('task',{text:(m.en||m.text).slice(0,80),p:STAFF.includes(m.by)?m.by:S.me})},
 msgask(d){const[,m]=findMsg(d.id);form('ask',{text:(m.en||m.text).slice(0,80)})},
 async copy(d){const[,m]=findMsg(d.id);try{await navigator.clipboard.writeText(m.text);toast('Copied')}catch{toast('Could not copy here')}closeOver()},
 members(d){const c=chatBy(d.id),s=srv(c.srv);if(c.per){sheet(`<h2>${esc(c.name)}</h2>${c.who.map(p=>`<button class="pickrow" ${p===S.me?'disabled':''} data-do="pal" data-id="${p}">${face(p)}<b>${p===S.me?'You':esc(P(p).name)}</b></button>`).join('')}`);return}sheet(`<h2>${esc(cname(c))}</h2><p class="soft small" style="margin-bottom:8px">These people can see this room. It follows from their roles in ${esc(s.name)}.</p>${c.who.map(p=>`<button class="pickrow" data-do="go" data-id="who-${p}">${face(p)}<span class="grow"><b>${esc(P(p).name)}</b><br><span class="tags">${tags(s,p)}</span></span></button>`).join('')}${can(s,'rooms')?`<button class="btn q" style="width:100%;margin-top:10px" data-do="go" data-id="room-${c.id}">${ic('settings','s')}Room settings</button>`:''}`)},
 send:()=>send($('say').value),quick:d=>send(d.id),
 reply(d){const t=$('say').value.trim();if(!t)return;by(S.posts,d.id).talk.push({by:S.me,t:Date.now(),text:t});delete S.drafts[S.me+'post-'+d.id];$('say').value='';draw();$('view').scrollTop=1e9},
 offer(d){const[c,m]=findMsg(d.id),o=m.offer;delete m.offer;const id=addTask(o.title,o.who,'Asked through Devil');put(c,{by:'devil',text:`Done. ${o.who===S.me?'You have':first(o.who)+' has'} it.`,task:id});draw();$('view').scrollTop=1e9},
 nooffer(d){const[c,m]=findMsg(d.id);delete m.offer;put(c,{by:'devil',text:'Okay, I have not done anything.'});draw();$('view').scrollTop=1e9},
 new(d){S.src=S.srcChat='';if(d.id)return form(d.id,{p:d.p,srv:route()[0]==='chats'?route()[1]:''});sheet(`<h2>Create</h2><div class="six">${Object.entries(KINDS).map(([k,[n,i]])=>`<button data-do="new" data-id="${k}">${ic(i)}${n}</button>`).join('')}<button data-do="dm" data-id="devil"><span class="face m">${devilMark()}</span>Ask Devil</button>${canMake()?`<button data-do="go" data-id="newsrv">${ic('layers')}Server</button>`:''}</div>`)},
 make:d=>make(d.id),photo:()=>$('pick').click(),
 story:d=>playStory(storyList().findIndex(s=>s.id===d.id)),step:d=>playStory(story+Number(d.id)),endstory(){closeOver();draw()},
 sreply(d){const t=$('sr').value.trim(),s=by(storyList(),d.id);if(!t||!s)return;put(S.side==='me'?pdm(S.me,s.by):dm(S.me,s.by),{text:t,pic:s.pic});closeOver();toast('Sent to '+first(s.by));draw()},
 connect(d){if(!isOwner())return;const s=S.apps[d.id];s.on=!s.on;log(`Switched ${app(d.id).name} ${s.on?'on':'off'}`);toast(s.on?'On in this sample. No account was linked.':'Switched off');draw()},
 may(d){if(!isOwner())return;S.apps[d.id].does[d.i]=d.to;log(`Set "${app(d.id).does[d.i].replace('*','')}" in ${app(d.id).name} to ${{off:'never',ask:'ask first',yes:'go ahead'}[d.to]}`);draw()},
 whouse(d){if(!isOwner())return;S.apps[d.id].who=d.to;draw()},
 side(d){if(S.side!==d.id)flip()},tipoff(){S.flipped=1;draw()},
 be(d){S.me=d.id;tab='today';quote=null;toast('You are now '+P(d.id).name);draw()},look(d){S.look=d.id;draw()},
 reset(){keep();const me=S.look;S=seed();S.look=me;tab='today';toast('Back to the start',true);go('chats')},
 plan(d){const v=$('ns').value;plan=d.id;draw();$('ns').value=v},
 inv(d){const v=$('ns').value,i=draft.who.indexOf(d.id);i<0?draft.who.push(d.id):draft.who.splice(i,1);draw();$('ns').value=v},
 mksrv(){
  if(!canMake())return;const name=$('ns').value.trim();if(!name){toast('Give it a name');$('ns').focus();return}
  const [,about,icon,roles,rooms]=PLANS[plan],id=nid('s'),who={[S.me]:['lead']};draft.who.forEach(p=>{if(p!==S.me)who[p]=[]});
  S.servers.push({id,name,icon,about,apps:[],roles:roles(),who});
  rooms.forEach(([sec,n,quiet,see,part])=>S.chats.push({id:nid('c'),name:n,icon:quiet?'megaphone':'message-square',srv:id,sec,msgs:[],t:Date.now(),say:quiet?['lead']:null,see:see||null,part:!!part}));
  Object.keys(who).forEach(p=>{if(p!==S.me)put(dm(S.me,p),{text:`I added you to the server "${name}".`})});
  log(`Made the server "${name}"`,{srv:id});draft={name:'',who:[]};plan='team';toast('Server ready');go('chats-'+id)},
 srvtab(d){stab=d.to;go('srv-'+d.id)},stab(d){stab=d.id;draw();$('view').scrollTop=0},
 sicon(d){const s=srv(d.id);if(isLead(s))s.icon=d.to;draw()},
 sapp(d){const s=srv(d.id);if(!isLead(s)||!appFor(d.to))return;const i=s.apps.indexOf(d.to);i<0?s.apps.push(d.to):s.apps.splice(i,1);log(`${i<0?'Shared':'Stopped sharing'} ${app(d.to).name}`,{srv:s.id});draw()},
 person(d){const s=srv(d.id),p=d.p,R=s.roles.filter(r=>r.id!=='all'&&!!r.out===!!P(p).outside);
  sheet(`<div class="row" style="margin-bottom:8px">${face(p,'l')}<span class="grow"><h2 style="margin:0">${esc(P(p).name)}</h2><span class="soft">${esc(P(p).role)}</span></span></div>${p===S.me?'<p class="soft small">You cannot change your own roles. Another Lead has to.</p>':''}${R.map(r=>sw(s.who[p].includes(r.id),'hand',`data-id="${s.id}.${r.id}" data-p="${p}" data-re="1"`,tag(r),canHand(s,p,r)?'':'x')).join('')}
  <button class="pickrow" data-do="go" data-id="who-${p}">${ic('user')}See profile</button>${canDrop(s,p)?`<button class="pickrow" data-do="drop" data-id="${s.id}" data-p="${p}">${ic('user-minus')}Remove from this server</button>`:''}`)},
 hand(d){const [sid,rid]=d.id.split('.'),s=srv(sid),r=by(s.roles,rid),w=s.who[d.p];if(!r||!w||!canHand(s,d.p,r))return;const i=w.indexOf(rid);
  i<0?w.push(rid):w.splice(i,1);log(`${i<0?'Gave':'Took from'} ${first(d.p)} the role ${r.name}`,{srv:sid});draw();if(d.re)A.person({id:sid,p:d.p})},
 drop(d){const s=srv(d.id);if(!canDrop(s,d.p))return;keep();delete s.who[d.p];log(`Removed ${first(d.p)}`,{srv:s.id});closeOver();toast(`${first(d.p)} is out of ${s.name}`,true);draw()},
 addppl(d){const s=srv(d.id),l=Object.keys(PEOPLE).filter(p=>!P(p).bot&&!s.who[p]&&(!P(p).outside||isLead(s)));
  sheet(`<h2>Add people</h2>${l.map(p=>`<button class="pickrow" data-do="addone" data-id="${s.id}" data-p="${p}">${face(p)}<span class="grow"><b>${esc(P(p).name)}</b><br><span class="small soft">${esc(P(p).role)}${P(p).outside?'. Outside your company, sees only rooms opened to partners':''}</span></span>${ic('plus')}</button>`).join('')||'<p class="soft">Everyone is already here.</p>'}`)},
 addone(d){const s=srv(d.id),o=P(d.p).outside;if(!can(s,'people')||(o&&!isLead(s)))return;if(o&&!by(s.roles,'partner'))s.roles.splice(-1,0,PARTNER());
  s.who[d.p]=o?['partner']:[];log(`Added ${first(d.p)}`,{srv:s.id});if(!o)put(dm(S.me,d.p),{text:`I added you to the server "${s.name}".`});closeOver();toast(`${first(d.p)} is in`);draw()},
 newrole(d){const s=srv(d.id);if(!can(s,'roles'))return;const r=role(nid('r'),'New role',TINTS[1+s.roles.length%(TINTS.length-1)],'post');s.roles.splice(-1,0,r);log('Made a new role',{srv:s.id});go(`role-${s.id}.${r.id}`);setTimeout(()=>$('rn')?.select(),80)},
 perm(d){const [a,b]=d.id.split('.'),s=srv(a),r=by(s.roles,b);if(!canRole(s,r)||!can(s,d.to)||(r.out&&d.to!=='post'))return;r.can[d.to]=!r.can[d.to];log(`${r.can[d.to]?'Allowed':'Stopped'} "${PERMS[d.to][0]}" for ${r.name}`,{srv:a});draw()},
 tint(d){const [a,b]=d.id.split('.'),s=srv(a),r=by(s.roles,b);if(canRole(s,r))r.tint=d.to;draw()},
 delrole(d){const [a,b]=d.id.split('.'),s=srv(a),r=by(s.roles,b);if(!canRole(s,r)||b==='all')return;keep();s.roles=s.roles.filter(x=>x!==r);
  Object.values(s.who).forEach(w=>{const i=w.indexOf(b);if(i>=0)w.splice(i,1)});S.chats.filter(c=>c.srv===a).forEach(c=>['see','say'].forEach(k=>{if(c[k])c[k]=c[k].filter(x=>x!==b)}));
  log(`Deleted the role ${r.name}`,{srv:a});toast('Role deleted',true);stab='roles';go('srv-'+a)},
 newroom(d){sheet(`<h2>New room</h2><label class="f">Name<input id="nr" placeholder="For example, Order problems" autocomplete="off"></label><label class="f">Under<input id="nx" value="General" autocomplete="off"></label><button class="btn go" style="width:100%" data-do="mkroom" data-id="${d.id}">Add room</button>`);$('nr').focus()},
 mkroom(d){const s=srv(d.id),n=$('nr').value.trim();if(!can(s,'rooms'))return;if(!n){toast('Give it a name');return}const id=nid('c');S.chats.push({id,name:n,icon:'message-square',srv:s.id,sec:$('nx').value.trim()||'General',msgs:[],t:Date.now(),see:null,say:null});log(`Added the room "${n}"`,{srv:s.id});closeOver();go('room-'+id)},
 see:d=>roomSet(d,'see'),sayw:d=>roomSet(d,'say'),
 part(d){const c=by(S.chats,d.id),s=srv(c.srv);if(!isLead(s))return;c.part=!c.part;log(`${c.part?'Opened':'Closed'} "${c.name}" to partners`,{srv:s.id});draw()},
 delroom(d){const c=by(S.chats,d.id),s=srv(c.srv);if(!can(s,'rooms')||!c.who.includes(S.me))return;if(S.chats.filter(x=>x.srv===s.id).length<2){toast('A server needs at least one room');return}keep();S.chats=S.chats.filter(x=>x!==c);log(`Deleted the room "${c.name}"`,{srv:s.id});toast('Room deleted',true);go('chats-'+s.id)},
 leave(d){const s=srv(d.id);if(isLead(s)&&Object.keys(s.who).filter(p=>isLead(s,p)).length<2){toast('Make someone else a Lead first');return}keep();log('Left the server',{srv:s.id});delete s.who[S.me];toast('You left '+s.name,true);go('chats')},
 closesrv(d){const s=srv(d.id);sheet(`<h2>Delete ${esc(s.name)}?</h2><p>All its rooms and messages go for everyone. Requests and answers stay in the record.</p><button class="btn go" style="width:100%;margin-top:14px" data-do="closeyes" data-id="${s.id}">Delete server</button>`)},
 closeyes(d){const s=srv(d.id);if(!isLead(s)||s.id==='hq')return;keep();S.chats=S.chats.filter(c=>c.srv!==s.id);S.posts=S.posts.filter(p=>p.srv!==s.id);S.servers=S.servers.filter(x=>x!==s);log(`Deleted the server "${s.name}"`);toast('Server deleted',true);go('chats')},
 join(d){const s=srv(d.id);if(!isOwner())return;s.who[S.me]=['lead'];log('Joined as the owner',{srv:s.id});sync();const c=roomsOf(s)[0];if(c)put(c,{by:'devil',text:`${first(S.me)} joined this server as the owner.`});toast('You are in');go('chats-'+s.id)},
 setmake(d){if(!isOwner())return;S.make=d.id;log('Changed who can make a server');draw()},
 wipe(d){if(!canWipe(d.id))return;const[c,m]=findMsg(d.id);keep();c.msgs=c.msgs.filter(x=>x!==m);if(m.by!==S.me)log(`Removed a message by ${first(m.by)} in "${cname(c)}"`,c.srv?{srv:c.srv}:{});closeOver();toast('Message removed',true);draw()},
 bar(d){bar=Number(d.id);draw()},
 pal(d){const p=d.id;if(!isPal(S.me,p)){sheet(`<div class="row">${face(p,'l')}<h2 style="margin:0">${esc(P(p).name)}</h2></div><p class="soft" style="margin:10px 0">You are not friends here.</p>${palsOf(p).includes(S.me)?'':`<button class="btn go" style="width:100%" data-do="pask" data-id="${p}">Ask to be friends</button>`}`);return}
  const cl=(S.per.close[S.me]||[]).includes(p);
  sheet(`<div class="row" style="margin-bottom:8px">${face(p,'l')}<span class="grow"><h2 style="margin:0">${esc(P(p).name)}</h2><span class="soft">${relOf(p)}</span></span></div><button class="pickrow" data-do="pmsg" data-id="${p}">${ic('message-circle')}Message</button>${sw(cl,'pclose',`data-id="${p}"`,'<b>Close friend</b><br><span class="small soft">Sees what you share with close friends. They are not told.</span>')}<button class="pickrow" data-do="punpal" data-id="${p}">${ic('user-minus')}Remove friend</button><button class="pickrow" data-do="pblock" data-id="${p}">${ic('ban')}Block</button>`)},
 pmsg(d){if(isPal(S.me,d.id))go('chat-'+pdm(S.me,d.id).id)},
 pclose(d){const l=S.per.close[S.me]=S.per.close[S.me]||[],i=l.indexOf(d.id);i<0?l.push(d.id):l.splice(i,1);draw();A.pal(d)},
 punpal(d){keep();for(const[a,b]of[[S.me,d.id],[d.id,S.me]]){if(S.per.pals[a])S.per.pals[a]=S.per.pals[a].filter(x=>x!==b);if(S.per.close[a])S.per.close[a]=S.per.close[a].filter(x=>x!==b)}closeOver();toast(first(d.id)+' is removed. They are not told.',true);draw()},
 pblock(d){A.punpal(d);(S.per.blocked[S.me]=S.per.blocked[S.me]||[]).push(d.id);toast(first(d.id)+' is blocked',true);draw()},
 pyes(d){const l=S.per.asks[S.me];l.splice(l.indexOf(d.id),1);for(const[a,b]of[[S.me,d.id],[d.id,S.me]])if(STAFF.includes(a)){S.per.pals[a]=S.per.pals[a]||[];if(!S.per.pals[a].includes(b))S.per.pals[a].push(b)}toast('You and '+first(d.id)+' are friends');draw()},
 pno(d){keep();const l=S.per.asks[S.me];l.splice(l.indexOf(d.id),1);toast('Ignored. They are not told.',true);draw()},
 padd(){const l=STAFF.filter(p=>p!==S.me&&!isPal(S.me,p)&&!(S.per.blocked[S.me]||[]).includes(p));
  sheet(`<h2>Add a friend</h2><div class="card row">${ic('link')}<span class="grow"><b>Send an invite link</b><br><span class="small soft">Shown only. The sample cannot reach other phones.</span></span></div><h2 style="margin:16px 0 4px">People you know from work</h2><p class="small soft">They choose. Your company is not told.</p>${l.map(p=>{const sent=(S.per.asks[p]||[]).includes(S.me);return `<div class="pickrow">${face(p)}<b class="grow">${esc(P(p).name)}</b><button class="btn ${sent?'q':'go'}" ${sent?'disabled':''} data-do="pask" data-id="${p}">${sent?'Asked':'Ask'}</button></div>`}).join('')||'<p class="soft">You already know everyone.</p>'}`)},
 pask(d){const l=S.per.asks[d.id]=S.per.asks[d.id]||[];if((S.per.asks[S.me]||[]).includes(d.id)){closeOver();return A.pyes(d)}
  if(!l.includes(S.me)&&!(S.per.blocked[d.id]||[]).includes(S.me))l.push(S.me);save();closeOver();toast('Asked '+first(d.id))},
 pnew(){sheet(`<h2>Message a friend</h2>${palsOf().map(p=>`<button class="pickrow" data-do="pmsg" data-id="${p}">${face(p)}<span class="grow"><b>${esc(P(p).name)}</b><br><span class="small soft">${relOf(p)}</span></span></button>`).join('')||'<p class="soft">Add a friend first.</p>'}<button class="pickrow" data-do="padd">${ic('user-plus')}Add a friend</button>`)},
 pform(d){const k=d.id;photo='';sheetFor='p'+k;
  sheet(k==='todo'?`<h2>Add to my list</h2><label class="f">What?<input id="ft" autocomplete="off"></label><button class="btn go" style="width:100%" data-do="pmake" data-id="todo">Add</button>`
  :`<h2>${k==='status'?'Your status':'Share'}</h2><label class="f">${k==='status'?'What are you up to?':'What do you want to share?'}<textarea id="ft"></textarea></label><div id="fp"></div><button class="btn q" data-do="photo" style="margin-bottom:12px">${ic('image','s')}Add a photo</button><label class="f">Who sees it?<select id="fs"><option value="">All my friends</option><option value="close">Close friends</option><option value="pick">People I choose</option>${k==='share'?`<option value="all" ${shelf==='all'?'selected':''}>Everyone on the app</option>`:''}</select></label><div id="aud"></div><button class="btn go" style="width:100%" data-do="pmake" data-id="${k}">Share</button>`);chosen=[];audPick();$('ft').focus()},
 pmake(d){const t=$('ft').value.trim();if(!t&&!photo){toast('Write something first');return}
  if(d.id==='todo')(S.per.todo[S.me]=S.per.todo[S.me]||[]).push({id:nid('td'),text:t});
  else{const x={id:nid('ps'),by:S.me,t:Date.now(),text:t,pic:photo,to:$('fs').value==='pick'?[...chosen]:$('fs').value};if(Array.isArray(x.to)&&!x.to.length){toast('Choose at least one person');return}d.id==='status'?S.per.status.unshift(x):S.per.shares.unshift({...x,likes:[],talk:[]})}
  photo='';closeOver();toast(d.id==='todo'?'Added':'Shared');draw()},
 ptick(d){const t=by(S.per.todo[S.me],d.id);t.done=!t.done;draw()},pclear(){keep();S.per.todo[S.me]=S.per.todo[S.me].filter(t=>!t.done);toast('Cleared',true);draw()},
 plike(d){const l=by(S.per.shares,d.id).likes,i=l.indexOf(S.me);i<0?l.push(S.me):l.splice(i,1);draw()},
 ptalk(d){sheet(`<h2>Reply</h2><label class="f">Your reply<input id="ft" autocomplete="off"></label><button class="btn go" style="width:100%" data-do="ptalkyes" data-id="${d.id}">Send</button>`);$('ft').focus()},
 ptalkyes(d){const t=$('ft').value.trim();if(!t)return;by(S.per.shares,d.id).talk.push({by:S.me,t:Date.now(),text:t});closeOver();draw()},
 pdel(d){const p=by(S.per.shares,d.id);if(p?.by!==S.me)return;keep();closeOver();S.per.shares=S.per.shares.filter(x=>x!==p);toast('Deleted',true);draw()},
 span(d){span=d.id;bar=-1;draw()},
 boardwho(d){sheet(`<h2>Who sees ${BOARDS[d.id].name}</h2>${STAFF.map(p=>sw(level(p)==='owner'||S.boards[d.id].includes(p),'boardset',`data-id="${d.id}" data-p="${p}"`,`<span class="row">${face(p,'m')}<span><b>${esc(P(p).name)}</b><br><span class="small soft">${esc(P(p).role)}</span></span></span>`,level(p)==='owner'?'x':'')).join('')}`)},
 boardset(d){if(!isOwner()||level(d.p)==='owner')return;const l=S.boards[d.id],i=l.indexOf(d.p);i<0?l.push(d.p):l.splice(i,1);log(`${i<0?'Opened':'Closed'} the ${BOARDS[d.id].name} numbers ${i<0?'to':'for'} ${first(d.p)}`);draw();A.boardwho(d)},
 desk(d){desk=d.id;draw();$('view').scrollTop=0},
 ntopics(){const t=topics(),job=JOB_TOPICS[S.me]||[];sheet(`<h2>Your interests</h2><p class="soft small">We start with what fits your job. Only you see this list.</p>${Object.entries(SECTIONS).map(([s,n])=>`<div class="sec" style="padding:14px 6px 0">${n}</div>${Object.entries(TOPICS).filter(x=>x[1][1]===s).map(([k,[a]])=>sw(t.includes(k),'ntopic',`data-id="${k}"`,`${a}${job.includes(k)?'<br><span class="small soft">From your job</span>':''}`)).join('')}`).join('')}<button class="btn go" style="width:100%;margin-top:12px" data-do="ndone">Done</button>`)},
 ntopic(d){const l=S.topics[S.me]=[...topics()],i=l.indexOf(d.id);i<0?l.push(d.id):l.splice(i,1);const y=document.querySelector('.sheet').scrollTop;draw();A.ntopics();document.querySelector('.sheet').scrollTop=y},
 ndone(){closeOver();draw()},
 nkeep(d){const l=S.kept[S.me]=S.kept[S.me]||[],i=l.indexOf(d.id);i<0?l.push(d.id):l.splice(i,1);draw()},
 nless(d){keep();(S.nohide[S.me]=S.nohide[S.me]||[]).push(d.id);toast('Hidden',true);draw()},
 nsend(d){sheet(`<h2>Send to</h2>${myChats().filter(c=>canSay(c)&&!c.who.includes('devil')).map(c=>`<button class="pickrow" data-do="nsent" data-id="${d.id}" data-to="${c.id}">${cface(c)}<span class="grow"><b>${esc(cname(c))}</b><br><span class="small soft">${c.srv?esc(srv(c.srv).name):'Direct chat'}${c.outside?', includes partners':''}</span></span></button>`).join('')}`)},
 nsent(d){const n=by(NEWS,d.id),c=by(S.chats,d.to);if(!c||!canSay(c))return;put(c,{text:`${n.title}\n${n.text}`,src:'Sample story'});closeOver();toast('Sent to '+cname(c));draw()},
 shelf(d){shelf=d.id;draw();$('view').scrollTop=0},
 pchoose(d){const i=chosen.indexOf(d.id);i<0?chosen.push(d.id):chosen.splice(i,1);$('who').outerHTML=pickPals()},
 pmenu(d){const p=by(S.per.shares,d.id);sheet(p.by===S.me?`<h2>Who sees this?</h2>${Object.entries(AUD).map(([k,[n,i]])=>`<button class="pickrow" data-do="paud" data-id="${p.id}" data-to="${k}">${ic(i)}<b class="grow">${n}</b>${(p.to||'')===k?ic('check'):''}</button>`).join('')}<button class="pickrow" data-do="pdel" data-id="${p.id}">${ic('trash-2')}Delete</button>`
   :`<button class="pickrow" data-do="phide" data-id="${p.id}">${ic('eye')}Hide this</button><button class="pickrow" data-do="phide" data-id="${p.id}" data-to="report">${ic('flag')}Report it</button><button class="pickrow" data-do="pblock" data-id="${p.by}">${ic('ban')}Block ${esc(first(p.by))}</button>`)},
 paud(d){const p=by(S.per.shares,d.id);if(p.by!==S.me)return;p.to=d.to;closeOver();toast('Now seen by '+AUD[d.to][0].toLowerCase());draw()},
 phide(d){keep();(S.per.hide[S.me]=S.per.hide[S.me]||[]).push(d.id);closeOver();toast(d.to?'Hidden. In the real app, a person would check it.':'Hidden',true);draw()},
 locform(){chosen=[];locFor=60;sheet(`<h2>Share my location</h2><p class="soft small">Pick each person. Nobody is chosen for you.</p>${pickPals()}<h2 style="margin:14px 0 0">For how long?</h2><div class="on3" id="lt">${[[15,'15 min'],[60,'1 hour'],[240,'4 hours']].map(([m,n])=>`<button class="${m===60?'on':''}" data-do="locfor" data-id="${m}">${n}</button>`).join('')}</div><button class="btn go" style="width:100%;margin-top:16px" data-do="locon">Start sharing</button>`)},
 locfor(d){locFor=Number(d.id);document.querySelectorAll('#lt button').forEach(b=>b.classList.toggle('on',b.dataset.id===d.id))},
 locon(){const to=chosen.filter(p=>isPal(S.me,p));if(!to.length){toast('Pick at least one person');return}S.per.loc[S.me]={to,start:Date.now(),until:Date.now()+locFor*6e4,spot:0};closeOver();shelf='loc';toast('On. It stops by itself.');draw()},
 locgo(){shelf='loc';go('share')},
 locoff(){delete S.per.loc[S.me];toast('Stopped. Nobody can see where you are.');draw()},
 wt(d){wt=d.id;draw();$('view').scrollTop=0},shelfl(d){shelfL=d.id;draw()},
 vplay(d){clearInterval(vidT);const l=by(LESSONS,d.id);if(vid.on&&vid.id===d.id)vid.on=false;else{if(learnt(d.id).at>=l.steps.length*STEP)learnSet(d.id,{at:0});vid={id:d.id,on:true};vidT=setInterval(vidTick,250)}draw()},
 page(d){const n=by(LESSONS,d.id).steps.length;learnSet(d.id,{at:Math.max(0,Math.min(n-1,Number(d.to)))});draw()},
 quiz(d){const l=by(LESSONS,d.id),i=Number(d.to),r=i===l.q[2];learnSet(l.id,{pick:i,...(r?{done:true}:{})});draw()},
 ppick(d){const x=pracOf(d.id);if(x.done||x.shown)return;const v={...x.v};v[d.to]=!v[d.to];pracSet(d.id,{v,checked:false});draw();document.querySelector(`[data-do=ppick][data-to="${d.to}"]`)?.focus()},
 pcheck(d){const p=PRACTICE[d.id],x=pracOf(d.id);if(!Object.values(x.v).some(Boolean)){toast(p.type==='find'?'Pick at least one line':'Type an answer first');return}
  pracSet(d.id,{checked:true,tried:x.tried+1,done:p.rows.every((r,i)=>pracRight(p,x)(i))});draw()},
 pshow(d){pracSet(d.id,{shown:true});draw()},pagain(d){pracSet(d.id,{v:{},tried:0,checked:false,done:false,shown:false});draw()},
 prst(d){const p=by(S.prs,d.id);if(!((p.rev===S.me&&p.st==='review'&&d.to==='ready')||(p.by===S.me&&p.st==='changes'&&d.to==='review')))return;keep();p.st=d.to;if(d.to==='ready')p.talk.push({by:S.me,t:Date.now(),text:'Looks good.'});toast(d.to==='ready'?`${first(p.by)} can see your review`:'Sent back to '+first(p.rev),true);draw()},
 prask(d){sheet(`<h2>What should change?</h2><label class="f">Your comment<textarea id="prc"></textarea></label><button class="btn go" style="width:100%" data-do="prsend" data-id="${d.id}">Send</button>`);$('prc').focus()},
 prsend(d){const p=by(S.prs,d.id),t=$('prc').value.trim();if(p.rev!==S.me||p.st!=='review')return;if(!t){toast('Say what should change');return}p.talk.push({by:S.me,t:Date.now(),text:t});p.st='changes';closeOver();toast('Sent to '+first(p.by));draw()},
 prnudge(d){const p=by(S.prs,d.id);put(dm(S.me,p.rev),{text:`Can you review #${p.no} today? ${p.title}`});toast('Sent '+first(p.rev)+' a message');draw()},
 aloud(){try{speechSynthesis.cancel();const u=new SpeechSynthesisUtterance(readText(nextUp()[0]));u.lang='en-IN';speechSynthesis.speak(u)}catch{toast('Reading aloud is not available here')}},
 prom(d){const t=by(S.tasks,d.id);if(!t||t.who!==S.me)return;keep();t.due=Number(d.to);delete t.nw;delete t.wait;t.stuck='';if(t.st==='todo')t.st='doing';log(`Said "${t.title}" will be done by ${whenBy(t.due)}`,{task:t.id});if(t.by&&t.by!==S.me)put(dm(S.me,t.by),{text:`I will do it by ${whenBy(t.due)}.`,task:t.id});closeOver();toast(t.by&&t.by!==S.me?first(t.by)+' knows':'Time saved',true);draw()},
 promday(d){const o=[['This evening, 8 PM',at(0,20)],['Tomorrow, 11 AM',at(1,11)],['Tomorrow, 5 PM',at(1,17)],['In three days, 5 PM',at(3,17)]].filter(x=>x[1]>Date.now());sheet(`<h2>When can it be done?</h2>${o.map(([n,t])=>`<button class="pickrow" data-do="prom" data-id="${d.id}" data-to="${t}">${ic('clock')}<b>${n}</b></button>`).join('')}`)},
 cant(d){sheet(`<h2>What is it waiting for?</h2>${WAITS.map(([k,i,n])=>`<button class="pickrow" data-do="${k==='person'?'waitwho':'wait'}" data-id="${d.id}" data-to="${k}">${ic(i)}<b>${n}</b></button>`).join('')}`)},
 waitwho(d){sheet(`<h2>Who?</h2>${STAFF.filter(p=>p!==S.me).map(p=>`<button class="pickrow" data-do="wait" data-id="${d.id}" data-to="p:${p}">${face(p)}<span><b>${esc(P(p).name)}</b><br><span class="small soft">${esc(P(p).role)}</span></span></button>`).join('')}`)},
 wait(d){const t=by(S.tasks,d.id);if(!t||t.who!==S.me)return;keep();const p=d.to.startsWith('p:')?d.to.slice(2):'',n=p?first(p):{stock:'material',urgent:'something more urgent',big:'a new plan, it is bigger than we thought'}[d.to];t.wait=n;t.stuck='';delete t.nw;t.t=Date.now();log(`"${t.title}" is waiting for ${n}`,{task:t.id});
  const tell=p||(t.by&&t.by!==S.me?t.by:'');if(tell){put(dm(S.me,tell),{text:p?'I need you for this. Can you help?':`This is waiting for ${n}.`,task:t.id})}closeOver();toast(tell?`${first(tell)} knows`:'Marked as waiting',true);draw()},
 askfor(){sheet(`<h2>What do you need?</h2><div class="six">${NEEDS.map(([k,i,n])=>`<button data-do="need" data-id="${k}">${ic(i)}${n}</button>`).join('')}</div>`)},
 need(d){const k=d.id;if(k==='other')return form('ask');
  const day=iso,priv=['leave','adv'].includes(k),kind={money:'money',adv:'money',discount:'discount'}[k]||'other',w=deciders(kind,k==='adv'?99999:0,S.me)[0],a=away(w);
  const f=(id,l,x='')=>`<label class="f">${l}<input id="${id}" autocomplete="off" ${x}></label>`;
  sheet(`<h2>${NEEDS.find(x=>x[0]===k)[2]}</h2>${k==='leave'?`<div class="pair">${f('n1','First day',`type="date" value="${day(1)}" `)}${f('n2','Last day',`type="date" value="${day(1)}" `)}</div>${f('nw','Reason, only if you want to')}`:k==='fix'?f('nt','What is broken?','placeholder="For example, sealing machine 2"'):`${k==='adv'?'':f('nt',k==='money'?'What do you want to buy?':'For which customer?')}${f('nm',k==='discount'?'Discount in percent':'How many rupees?','inputmode="decimal"')}<p id="nv" class="small soft" style="margin:-6px 0 12px" aria-live="polite"></p>`}
   <p class="small soft row" style="margin-bottom:12px">${ic(priv?'lock':'user','s')}<span>${priv?`Only ${[...new Set([w,'ravi'])].filter(p=>p!==S.me).map(first).join(' and ')||'you'} will read this.`:a?`${first(w)} is away. ${first(a.to)} answers.`:k==='money'||k==='adv'?'Your company rules pick who decides.':first(w)+' decides this.'}</span></p>
   <div id="nf"></div><button class="btn go" style="width:100%" data-do="needgo" data-id="${k}">Send</button>`);if($('nm')&&k!=='discount')$('nm').oninput=()=>{const v=rupees($('nm').value);const u=guess($('nm').value);$('nv').innerHTML=!$('nm').value.trim()?'':v?inWords(v):u?`<button type="button" class="btn q" data-do="amt" data-id="${u}">Did you mean ${rs(u)}?</button>`:'Write it like 1500 or 1500.50'}},
 needgo(d){const k=d.id,g=i=>($(i)?.value||'').trim(),n=k==='discount'?(/^\d{1,3}(\.\d)?%?$/.test(g('nm'))?parseFloat(g('nm')):0):$('nm')?rupees(g('nm')):0,nice=v=>new Date(v+'T12:00').toLocaleDateString('en-IN',{day:'numeric',month:'long'});
  if(k==='leave'){if(!g('n1')||!g('n2')||g('n2')<g('n1')){toast('The last day must be after the first');return}if(g('n1')<iso(0)&&!d.past){$('nf').innerHTML=`<p><b>These days have passed.</b> Is it sick leave you already took?</p><div class="pair" style="margin:10px 0"><button class="btn go" data-do="needgo" data-id="leave" data-past="1">Yes, send it</button><button class="btn" data-do="need" data-id="leave">Change the days</button></div>`;return}}if(!['leave','adv'].includes(k)&&!g('nt')){toast('Write what it is');return}
  if(k==='discount'&&!(n>0&&n<=100)){toast('Write a percentage from 1 to 100');return}if($('nm')&&k!=='discount'&&!(n>0)){toast('Write the amount like 1500 or 1500.50');return}
  const T={leave:()=>`Leave, ${nice(g('n1'))}${g('n2')!==g('n1')?' to '+nice(g('n2')):''}`,money:()=>'Buy '+g('nt'),fix:()=>'Repair: '+g('nt'),adv:()=>'Salary advance',discount:()=>`${n}% discount for ${g('nt')}`}[k]();
  const off=k==='leave'?S.asks.filter(a=>a.status==='yes'&&a.n1&&a.n1<=g('n2')&&a.n2>=g('n1')).map(a=>first(a.from)):[];
  pend={k,kind:{money:'money',adv:'money',discount:'discount'}[k]||'other',T,n:['money','adv'].includes(k)?n:0,priv:['leave','adv'].includes(k),want:k==='adv'?'ravi':'',facts:k==='leave'?[...(g('nw')?[['Reason',g('nw')]]:[]),['Also away then',off.join(', ')||'Nobody']]:[],n1:g('n1'),n2:g('n2')};
  const can=deciders(pend.kind,pend.n,S.me),w=pend.want||can[0],v=away(w);
  if(v&&(pend.priv||!can.includes(v.to))){sheet(`<h2>${first(w)} is back ${backOn(v.until)}</h2><p style="margin-bottom:12px">Nobody else may ${pend.priv?'read this':pend.n?`approve ${rs(pend.n)}`:'decide this'}.</p><button class="pickrow" data-do="sendit">${ic('clock')}<b>It can wait</b></button>${k==='money'?`<button class="pickrow" data-do="need" data-id="money">${ic('wallet')}<b>Ask for a smaller amount</b></button>`:''}<button class="pickrow" data-do="sendit" data-id="now">${ic('zap')}<span><b>It cannot wait</b><br><span class="small soft">${first(w)} gets one alert now</span></span></button>`);return}
  A.sendit({})},
 amt(d){$('nm').value=d.id;$('nm').oninput()},
 qask(d){const[c,m]=findMsg(d.id),l=c.who.filter(p=>p!==S.me&&STAFF.includes(p));if(l.length===1)return A.qset({id:m.id,to:l[0]});sheet(`<h2>Who should answer?</h2>${l.map(p=>`<button class="pickrow" data-do="qset" data-id="${m.id}" data-to="${p}">${face(p)}<b>${esc(P(p).name)}</b></button>`).join('')}<p class="small soft">Only the two of you see that an answer is missing.</p>`)},
 qset(d){S.qs=S.qs.filter(q=>q.m!==d.id||q.who!==d.to);S.qs.push({id:nid('q'),m:d.id,from:S.me,who:d.to,t:Date.now()});closeOver();toast(`It stays open until ${first(d.to)} answers`);draw()},
 qans(d){const q=by(S.qs,d.id),[c,m]=findMsg(q.m);go('chat-'+c.id);setTimeout(()=>{quote=m;draw();$('say')?.focus()},80)},
 qlater(d){const q=by(S.qs,d.id);q.later=at(1,11);toast(`${first(q.from)} knows: ${whenBy(q.later)}`);draw()},
 qnot(d){const q=by(S.qs,d.id);qEnd(q,'not');put(dm(S.me,q.from),{text:`I am not the right person for this: "${qMsg(q).en||qMsg(q).text}"`});toast(first(q.from)+' knows');draw()},
 qdone(d){qEnd(by(S.qs,d.id),'done');toast('Closed');draw()},
 sendit(d){const p=pend;if(!p)return;pend=null;const x=askSend(p.kind,p.T,p.n,p.facts,p.priv,p.want);if(p.k==='leave')Object.assign(x,{n1:p.n1,n2:p.n2});if(d.id==='now')x.now=1;closeOver();toast(`Sent to ${first(x.who)}${x.for?', who answers for '+first(x.for):''}`);draw()},
 awayf(){const L=leads(),mine=S.tasks.filter(t=>t.who===S.me&&t.st!=='done').length,n=p=>waits().filter(a=>!a.priv&&a.from!==p&&deciders(kindOf(a),a.amount,a.from).includes(p)).length,ok=STAFF.filter(p=>p!==S.me&&(!L||['owner','manager'].includes(level(p)))).sort((a,b)=>L?n(b)-n(a):0),top=deciders('money',1e9,'');
  sheet(`<h2>I'll be away</h2><label class="f">Until<select id="au"><option value="${at(0,23)}">The end of today</option><option value="${at(1,23)}">The end of tomorrow</option><option value="${at(3,23)}">Three days</option><option value="${at(7,23)}">One week</option></select></label><label class="f">${L?'Who answers for you?':'Who takes your tasks?'}<select id="aw">${ok.map(p=>`<option value="${p}">${esc(P(p).name)}</option>`).join('')}</select></label><p id="an" class="soft" style="margin-bottom:12px" aria-live="polite"></p>${L&&top.length===1&&top[0]===S.me?`<p class="small soft row" style="margin-bottom:12px">${ic('triangle-alert','s')}<span>Nobody else may approve payments above ${rs(RULES.money.bands[0][0])}. Those wait for you.</span></p>`:''}<button class="btn go" style="width:100%" data-do="awaygo">Start</button>`);
  const say=()=>{const p=$('aw').value,w=waits().length,c=n(p);$('an').textContent=L?w?`${first(p)} can answer ${c} of the ${w} waiting now. ${w-c?`${w-c} wait until you're back.`:''}`:'Nothing is waiting for you now. It ends by itself.':mine?`${first(p)} is asked to take ${mine===1?'your task':`your ${mine} tasks`}. They come back to you after.`:'You have no open tasks now.'};$('aw').onchange=say;say()},
 awaygo(){keep();const L=leads(),to=$('aw').value,until=Number($('au').value);S.away[S.me]={to,until};let n=0;if(L){for(const a of waits())if(!a.priv&&a.from!==to&&deciders(kindOf(a),a.amount,a.from).includes(to)){a.for=S.me;a.who=to;n++}}else for(const t of S.tasks)if(t.who===S.me&&t.st!=='done'){Object.assign(t,{was:S.me,by:S.me,who:to,nw:1});delete t.due;n++}
  log(`Is away, back ${backOn(until)}. ${first(to)} ${L?'answers':'has the tasks'}.`);closeOver();toast(n?`${n} went to ${first(to)}`:'You are marked as away',true);draw()},
 back2(){delete S.away[S.me];for(const a of S.asks)if(a.for===S.me&&a.status==='wait'){a.who=S.me;delete a.for}for(const t of S.tasks)if(t.was===S.me&&t.st!=='done'){t.who=S.me;delete t.was;delete t.nw}toast('Welcome back');draw()},
 line(d){const ask=d.to==='ask',x=by(ask?S.asks:S.tasks,d.id);if(!x)return;const mine=ask&&mayDecide(x);
  sheet(`<h2>${esc(x.title)}</h2><p class="soft" style="margin-bottom:12px">${ask?`${x.amount?rs(x.amount)+', ':''}${first(x.from)} asked ${x.who===S.me?'you':first(x.who)} ${ago(x.t)} ago`:esc(promiseLine(x))+(x.who===S.me?'':', with '+first(x.who))}</p>
   ${mine?`<button class="pickrow" data-do="yes" data-id="${x.id}">${ic('check')}<b>Yes</b></button><button class="pickrow" data-do="no" data-id="${x.id}">${ic('x')}<b>No</b></button>`:ask?`<button class="pickrow" data-do="lineask" data-id="${x.id}">${ic('bell-ring')}<b>${x.who===S.me?'Open it':'Ask '+first(x.who)+' to answer'}</b></button>`:`<button class="pickrow" data-do="lineend" data-id="${x.id}">${ic('check')}<b>It is solved</b></button><button class="pickrow" data-do="pass" data-id="${x.id}">${ic('user')}<b>Give it to someone</b></button>`}
   <button class="pickrow" data-do="carry" data-id="${x.id}">${ic('undo-2')}<b>Look again tomorrow</b></button>`)},
 lineask(d){const a=by(S.asks,d.id);if(a.who===S.me){closeOver();return go('ask-'+a.id)}put(dm(S.me,a.who),{text:'Can you answer this today?',ask:a.id});S.carry[d.id]=Date.now()+4*H;closeOver();toast(first(a.who)+' has been asked');draw()},
 lineend(d){keep();const t=by(S.tasks,d.id);t.st='done';t.stuck='';delete t.wait;log(`Marked "${t.title}" as solved`,{task:t.id});closeOver();toast('Solved',true);draw()},
 carry(d){S.carry[d.id]=at(1,6);closeOver();toast('Back on the sheet tomorrow');draw()},
 three(d){S.three=d.id;if(d.id==='yes')log('Asked Devil to draft a fix for missing rates on dispatch slips');toast(d.id==='yes'?'Devil will draft it':'It comes back if it keeps happening');draw()},
 wago(){const t=addTask('Pack 40 boxes for Nizam Caterers','lakshmi','Nizam Caterers on WhatsApp: bhai 40 box kar do, 15% less?'),a=S.me==='ravi'?null:askSend('discount','15% discount for Nizam Caterers',0,[['Order','40 boxes'],['You can give','10%']],false,'ravi');
  const ask=a||(()=>{const x={id:nid('a'),title:'15% discount for Nizam Caterers',amount:0,from:'divya',who:'ravi',kind:'discount',t:Date.now(),status:'wait',facts:[['Order','40 boxes']],checks:[]};S.asks.unshift(x);return x})();S.wa={task:t,ask:ask.id};toast('Both have been asked');draw()},
 waover(){S.wa=null;draw()},
 async wacopy(){try{await navigator.clipboard.writeText($('warep').textContent);toast('Copied')}catch{toast('Could not copy here')}},
 yeswhy(d){const w=$('yw').value.trim();if(!w){toast('Write one line');return}by(S.asks,d.id).okwhy=w;A.yes(d)},
 confirmyes(d){closeOver();const a=by(S.asks,d.id);decide(a,true,a.okwhy)},
 async mic(d){try{await speech.start()}catch{toast('Speaking is not available here')}}
};
document.addEventListener('click',ev=>{const b=ev.target.closest('[data-do]');if(b&&!b.disabled)A[b.dataset.do]?.(b.dataset,ev)});
// Photos in the feed: one tap opens the post, two taps like it.
let tapT=0,tapId='';
document.addEventListener('click',ev=>{const b=ev.target.closest('[data-pic]');if(!b)return;const id=b.dataset.pic;
  if(tapT&&tapId===id){clearTimeout(tapT);tapT=0;const l=by(S.posts,id).likes;if(!l.includes(S.me))l.push(S.me);draw();
    const n=document.querySelector(`[data-pic="${id}"]`);n.insertAdjacentHTML('beforeend',`<span class="big">${ic('heart')}</span>`);setTimeout(()=>n.querySelector('.big')?.remove(),800);return}
  tapId=id;clearTimeout(tapT);tapT=setTimeout(()=>{tapT=0;if(route()[0]!=='post')go('post-'+id)},260)});
// Press and hold the middle button to change sides. A normal tap still opens its page.
let sideT,sx=0,sy=0;
const letGo=()=>{clearTimeout(sideT);document.querySelector('.holding')?.classList.remove('holding')};
$('tabs').addEventListener('pointerdown',ev=>{const b=ev.target.closest('[data-hold]');if(!b||ev.button>0)return;held=0;sx=ev.clientX;sy=ev.clientY;b.classList.add('holding');
  clearTimeout(sideT);sideT=setTimeout(()=>{held=Date.now();letGo();try{navigator.vibrate?.(20)}catch{}flip()},480)});
for(const e of['pointerup','pointercancel'])document.addEventListener(e,()=>{letGo();if(held)held=Date.now()});
document.addEventListener('pointermove',ev=>{if(sideT&&Math.hypot(ev.clientX-sx,ev.clientY-sy)>14)letGo()});
$('tabs').addEventListener('contextmenu',ev=>{if(ev.target.closest('[data-hold]'))ev.preventDefault()});
document.addEventListener('click',ev=>{if(held&&Date.now()-held<500&&ev.target.closest('#tabs')){ev.stopImmediatePropagation();ev.preventDefault()}held=0},true);
// A fresh touch is never part of the last hold.
document.addEventListener('pointerdown',()=>{held=0},true);
let holdT;
document.addEventListener('pointerdown',ev=>{const m=ev.target.closest('.bub');clearTimeout(holdT);if(m&&ev.pointerType==='touch'&&!ev.target.closest('button'))holdT=setTimeout(()=>A.msgmenu({id:m.parentElement.dataset.msg}),480)});
for(const e of['pointerup','pointercancel','pointermove'])document.addEventListener(e,ev=>{if(e!=='pointermove'||Math.abs(ev.movementY)>4)clearTimeout(holdT)});
document.addEventListener('contextmenu',ev=>{const m=ev.target.closest('.bub');if(m){ev.preventDefault();A.msgmenu({id:m.parentElement.dataset.msg})}});
document.addEventListener('input',ev=>{const t=ev.target;if(t.id==='fk'||t.id==='fm')pickDeciders();if(t.id==='rn')rename(t);if(t.dataset.pf){const x=pracOf(t.dataset.pf);if(!x.done&&!x.shown)pracSet(t.dataset.pf,{v:{...x.v,[t.dataset.i]:t.value}});save()}if(t.id==='vr'){learnSet(t.dataset.les,{at:Number(t.value)});draw();$('vr')?.focus()}if(t.id==='fs')audPick();if(t.id==='q'){q=t.value;draw()}if(t.id==='say'){size(t);S.drafts[S.me+route().join('-')]=t.value;save()}});
document.addEventListener('keydown',ev=>{if(ev.key==='Escape')closeOver();if(ev.key==='Enter'&&!ev.shiftKey&&!ev.isComposing){if(ev.target.id==='say'&&matchMedia('(hover:hover)').matches){ev.preventDefault();document.querySelector('#foot .snd').click()}if(ev.target.id==='sr')document.querySelector('.story .snd').click()}});
$('pick').addEventListener('change',async ev=>{
  const f=ev.target.files[0];ev.target.value='';if(!f)return;
  try{const b=await createImageBitmap(f),k=Math.min(1,900/Math.max(b.width,b.height)),c=document.createElement('canvas');c.width=b.width*k;c.height=b.height*k;c.getContext('2d').drawImage(b,0,0,c.width,c.height);const u=c.toDataURL('image/jpeg',.72);
    if($('fp')){photo=u;$('fp').innerHTML=`<div style="border-radius:14px;overflow:hidden;margin-bottom:10px">${pic(u)}</div>`}else send($('say')?.value||'',u)}
  catch{toast('That picture could not be opened')}});
addEventListener('hashchange',()=>{if(story!==null||$('over').innerHTML)closeOver();quote=null;if(!['chats','pchats','apps','search'].includes(route()[0]))q='';draw()});

// ---------- start ----------
function start(d){load(d);draw();setInterval(()=>{if(!$('over').innerHTML&&!['q','say','rn','ns'].includes(document.activeElement?.id))draw()},60000)}
window.claude?.hot?.snapshot?.(()=>S);
if(window.claude?.hot?.ready)window.claude.hot.ready(start);else start(window.claude?.hot?.data);
window.claude?.use?.('dictation').then(d=>{if(!d)return;speech=d;d.onFinal(({text})=>{const s=$('say');if(s){s.value=(s.value+' '+text).trim();size(s);S.drafts[S.me+route().join('-')]=s.value}});draw()}).catch(()=>{});
// A photo has no height until it is decoded, so keep the newest message in sight once it is.
$('view').addEventListener('load',()=>{if(route()[0]==='chat')$('view').scrollTop=1e9},true);
