/* ---------- GitHub Sync: league storage when the tracker runs outside Claude (GitHub Pages) ----------
   The league lives in a private GitHub repo as data/<collection>.json, one document per line ({"id":{...},...}).
   This module gives the app the same small database interface the Claude artifact provided:
     db.collection(c).onSnapshot(cb, err)   cb({docs:[{id, data()}], metadata:{fromCache}})
     db.collection(c).doc(id).set(obj) / .delete()
   Saves go into an outbox kept in this browser (so nothing is lost if the page closes), then are committed with the
   GitHub contents API a moment later, one commit per collection. A conflict with a save from another device is merged
   per document: the other device's documents are kept, this device's changed documents are written on top.
   Other devices' saves are picked up every 30 seconds while the page is open, and when it comes back into view.
   The access token is stored only in this browser (localStorage), never in the app's files. */
(function(){
const CFGK='mynba-gh',OUTK='mynba-gh-outbox',DEFREPO='tantacl/mynba-tracker-data',DIR='data';
const LS=typeof localStorage!=='undefined'?localStorage:{getItem:()=>null,setItem:()=>{},removeItem:()=>{}};
const rd=k=>{try{return JSON.parse(LS.getItem(k)||'null')}catch(e){return null}};
let cfg=rd(CFGK);                       // {repo:'owner/name', token, api?} | {local:true} | null
let outbox=rd(OUTK)||{};                // {'collection/id': doc | null}
const cache={};                         // collection -> {sha, docs}
const subs={};                          // collection -> [{cb, err}]
let ready=false,flushing=false,flushT=0,pollT=0,lastPoll=0,polling=false,status='',failN=0;

const api=()=>(cfg&&cfg.api)||'https://api.github.com';
const b64e=s=>{const b=new TextEncoder().encode(s);let o='';for(let i=0;i<b.length;i+=0x8000)o+=String.fromCharCode.apply(null,b.subarray(i,i+0x8000));return btoa(o)};
const fmt=docs=>{const ids=Object.keys(docs).sort();return ids.length?'{\n'+ids.map(id=>JSON.stringify(id)+':'+JSON.stringify(docs[id])).join(',\n')+'\n}\n':'{}\n'};
const devName=()=>typeof navigator!=='undefined'&&/Mobi|Android/i.test(navigator.userAgent||'')?'phone':'computer';
let soT=0;const saveOutSoon=()=>{if(!soT)soT=setTimeout(()=>{soT=0;saveOut()},250)};
const saveOut=()=>{clearTimeout(soT);soT=0;try{LS.setItem(OUTK,JSON.stringify(outbox))}catch(e){setStatus('err','This browser is out of room to hold unsaved changes. Keep the page open until they reach GitHub.')}};

function ghErr(r,what){const e=new Error(r.status===401?'GitHub didn’t accept the access token. It may have expired: paste a new one.':
  r.status===403&&r.headers.get('x-ratelimit-remaining')==='0'?'GitHub’s hourly limit was reached. Saving resumes on its own shortly.':
  r.status===403||r.status===404?`The access token can’t reach ${cfg.repo}. Check the repo name, and that the token has Contents: Read and write on it.`:
  `GitHub answered ${r.status}${what?' while '+what:''}. Trying again shortly.`);
  e.status=r.status;e.auth=r.status===401||(r.status===403&&r.headers.get('x-ratelimit-remaining')!=='0')||r.status===404;return e}
async function gh(path,opt={},raw){let r;
  try{r=await fetch(`${api()}/repos/${cfg.repo}${path}`,{cache:'no-store',...opt,headers:{Accept:raw?'application/vnd.github.raw+json':'application/vnd.github+json',Authorization:'Bearer '+cfg.token,'X-GitHub-Api-Version':'2022-11-28',...(opt.body?{'Content-Type':'application/json'}:{})}})}
  catch(e){const x=new Error('Can’t reach GitHub. Check your internet connection.');x.net=true;throw x}
  return r}

/* the data folder's listing: collection -> blob sha */
async function listing(){const r=await gh('/contents/'+DIR);
  if(r.status===404){const q=await gh('');if(!q.ok)throw ghErr(q,'opening the repo');return {}}   // repo reachable, no data yet
  if(!r.ok)throw ghErr(r,'listing your data');const out={};
  for(const f of await r.json()){const m=/^(.+)\.json$/.exec(f.name);if(m&&f.type==='file')out[m[1]]=f.sha}return out}
/* one-click pulls: the data repo's "Pull ratings" workflow runs the scraper when asked, and leaves its progress and results on
   that repo's pulls branch. Both need only the token's Contents permission. */
async function askPull(req){const r=await gh('/dispatches',{method:'POST',body:JSON.stringify({event_type:'mynba-pull',client_payload:req})});if(!r.ok)throw ghErr(r,'starting the pull')}
async function pullFile(name){const r=await gh(`/contents/${name}?ref=pulls`,{},1);if(r.status===404)return null;if(!r.ok)throw ghErr(r,'reading the pull');return r.json()}
async function blob(sha){const r=await gh('/git/blobs/'+sha,{},1);if(!r.ok)throw ghErr(r,'reading your data');const t=await r.text();return t.trim()?JSON.parse(t):{}}
/* bring the cache up to date with GitHub; returns the collections whose contents changed */
async function pull(){const L=await listing(),changed=[];
  await Promise.all(Object.entries(L).map(async([c,sha])=>{if(cache[c]&&cache[c].sha===sha)return;cache[c]={sha,docs:await blob(sha)};changed.push(c)}));
  for(const c of Object.keys(cache))if(!(c in L)&&cache[c].sha){cache[c]={sha:null,docs:{}};changed.push(c)}
  return changed}

/* what the app sees: GitHub's copy with this device's unsaved changes on top */
function view(c){const d={...((cache[c]||{}).docs||{})};for(const [k,v] of Object.entries(outbox)){const i=k.indexOf('/');if(k.slice(0,i)!==c)continue;const id=k.slice(i+1);if(v===null)delete d[id];else d[id]=v}return d}
function emit(c){const d=view(c),snap={docs:Object.keys(d).map(id=>({id,data:()=>d[id]})),metadata:{fromCache:false}};(subs[c]||[]).forEach(s=>{try{s.cb(snap)}catch(e){console.error(e)}})}

/* commit the outbox: one PUT per collection; on a conflict, re-read that collection and write this device's documents on top */
async function flush(){clearTimeout(flushT);if(flushing||!cfg||!cfg.token)return;const keys=Object.keys(outbox);if(!keys.length){setStatus('');return}
  flushing=true;setStatus('saving');let err=null;
  const byC={};keys.forEach(k=>{const i=k.indexOf('/');(byC[k.slice(0,i)]=byC[k.slice(0,i)]||[]).push(k)});
  for(const [c,ks] of Object.entries(byC)){
    let merged=false;
    try{for(let t=0;t<5;t++){const snapV=ks.map(k=>outbox[k]),base=cache[c]||{sha:null,docs:{}},next={...base.docs};
        ks.forEach((k,j)=>{const id=k.slice(c.length+1);if(snapV[j]===null)delete next[id];else next[id]=snapV[j]});
        const n=ks.length,body=JSON.stringify({message:`Update ${c} (${n} ${n===1?'change':'changes'}) from ${devName()}`,content:b64e(fmt(next)),...(base.sha?{sha:base.sha}:{})});
        const r=await gh(`/contents/${DIR}/${c}.json`,{method:'PUT',body});
        if(r.status===409||r.status===422||(r.status===404&&base.sha)){const L=await listing();cache[c]=L[c]?{sha:L[c],docs:await blob(L[c])}:{sha:null,docs:{}};merged=true;continue}
        if(!r.ok)throw ghErr(r,'saving '+c);const j=await r.json();cache[c]={sha:j.content.sha,docs:next};
        ks.forEach((k,i)=>{if(outbox[k]===snapV[i])delete outbox[k]});saveOut();if(merged)emit(c);break}}
    catch(e){err=e;break}}
  flushing=false;
  if(err){failN++;if(err.auth){setStatus('err',err.message);openSetup(err.message);return}setStatus('err',err.message+' Your changes are kept in this browser.');flushT=setTimeout(flush,Math.min(60000,4000*2**Math.min(failN,4)));return}
  failN=0;if(Object.keys(outbox).length)flushT=setTimeout(flush,300);else setStatus('saved')}
const soon=()=>{clearTimeout(flushT);setStatus('saving');flushT=setTimeout(flush,1200)};

async function poll(force){if(!ready||polling||flushing||!cfg||!cfg.token)return;if(!force&&Date.now()-lastPoll<5000)return;lastPoll=Date.now();polling=true;
  try{const ch=await pull();ch.forEach(emit);if(status==='err'&&!Object.keys(outbox).length)setStatus('')}
  catch(e){if(e.auth){setStatus('err',e.message);openSetup(e.message)}}
  finally{polling=false}}

const db={collection:c=>({
  onSnapshot(cb,err){(subs[c]=subs[c]||[]).push({cb,err});if(ready)Promise.resolve().then(()=>emit(c));return ()=>{subs[c]=(subs[c]||[]).filter(s=>s.cb!==cb)}},
  doc:id=>({set:async o=>{outbox[c+'/'+id]=JSON.parse(JSON.stringify(o));saveOutSoon();soon()},delete:async()=>{outbox[c+'/'+id]=null;saveOutSoon();soon()}})})};

/* ---------- small status pill and the GitHub Sync dialog ---------- */
let pill=null,pillT=0,cssDone=false;
function ghCss(){if(cssDone)return;cssDone=true;const st=document.createElement('style');st.textContent='#ghPill{position:fixed;left:12px;bottom:12px;z-index:45;max-width:min(520px,calc(100vw - 24px));background:var(--mast,#1f1a2b);color:#fff;border-radius:10px;padding:7px 12px;font-size:13.5px;box-shadow:0 4px 18px rgb(0 0 0/.3);opacity:0;transform:translateY(8px);transition:opacity .25s,transform .25s;pointer-events:none}#ghPill.on{opacity:1;transform:none;pointer-events:auto}#ghPill.err{background:#8a1f2b}#ghPill button{margin-left:8px;min-height:30px;padding:0 10px;font-size:13px;background:#fff;color:#16131d;border:0;border-radius:8px}'+
    '.ghs{position:fixed;inset:0;z-index:60;background:rgb(10 8 16/.6);display:flex;align-items:center;justify-content:center;padding:16px}.ghs form{background:var(--bg,#fff);color:var(--ink,#16131d);border-radius:14px;padding:20px;width:min(480px,100%);max-height:92vh;overflow:auto;box-shadow:0 14px 40px rgb(0 0 0/.35)}.ghs h2{margin:0 0 8px}.ghs p{margin:0 0 10px;font-size:14.5px}.ghs label{display:block;font-size:13px;color:var(--mut,#666);margin:10px 0 4px}.ghs input{width:100%;box-sizing:border-box;min-height:42px;font-size:15px}.ghs .acts{display:flex;flex-wrap:wrap;gap:8px;justify-content:flex-end;margin-top:16px}.ghs .msg{color:#c0392b;font-weight:600}.ghs a{color:inherit}';
  document.head.appendChild(st)}
function setStatus(s,msg){status=s;if(typeof document==='undefined')return;
  if(!pill){ghCss();pill=document.createElement('div');pill.id='ghPill';pill.setAttribute('role','status');document.body.appendChild(pill)}
  clearTimeout(pillT);pill.className=s==='err'?'on err':s?'on':'';
  pill.textContent=s==='saving'?'Saving to GitHub…':s==='saved'?'Saved to GitHub':s==='err'?msg:'';
  if(s==='err'&&cfg&&cfg.token){const b=document.createElement('button');b.textContent='Retry';b.onclick=()=>{failN=0;flush();poll(true)};pill.appendChild(b)}
  if(s==='saved')pillT=setTimeout(()=>{if(status==='saved')pill.className=''},1600)}

let setupOpen=false,setupDone=null;
function openSetup(msg,first){if(typeof document==='undefined'||setupOpen)return;setupOpen=true;ghCss();const on=!!(cfg&&cfg.token);
  const w=document.createElement('div');w.className='ghs';const esc=s=>String(s).replace(/[&<>"]/g,ch=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[ch]));
  w.innerHTML=`<form><h2>GitHub sync</h2>
  <p>Your league is saved in a private GitHub repo, so your phone and computer show the same league. Each device needs an access token once; it’s stored only in this browser.</p>
  ${msg?`<p class="msg">${esc(msg)}</p>`:''}
  <label for="ghRepo">Data repo</label><input id="ghRepo" value="${esc((cfg&&cfg.repo)||DEFREPO)}" autocapitalize="off" autocorrect="off" spellcheck="false" required>
  <label for="ghTok">Access token</label><input id="ghTok" type="password" autocomplete="off" autocapitalize="off" spellcheck="false" placeholder="${on?'Saved. Paste a new one to replace it.':'github_pat_…'}" ${on?'':'required'}>
  <p style="margin-top:10px" class="small"><a href="https://github.com/settings/personal-access-tokens/new" target="_blank" rel="noopener">Create a Token on GitHub</a>. Under Repository access pick Only select repositories and the data repo; under Permissions add Contents with Read and write.</p>
  <div class="acts">${first?'<button type="button" class="ghost" data-k="local">Use This Device Only</button>':on?'<button type="button" class="ghost" data-k="off">Turn Off on This Device</button><button type="button" class="ghost" data-k="cancel">Cancel</button>':'<button type="button" class="ghost" data-k="cancel">Cancel</button>'}<button type="submit">${on?'Save':'Connect'}</button></div></form>`;
  document.body.appendChild(w);const f=w.querySelector('form'),close=()=>{w.remove();setupOpen=false};
  f.addEventListener('click',e=>{const k=e.target.dataset&&e.target.dataset.k;if(!k)return;
    if(k==='cancel'){close();if(first&&setupDone)setupDone(null)}
    else if(k==='local'){cfg={local:true};LS.setItem(CFGK,JSON.stringify(cfg));close();if(setupDone)setupDone(null)}
    else if(k==='off'){if(Object.keys(outbox).length&&!confirm('Some changes haven’t reached GitHub yet. Turn off anyway? They stay in this browser.'))return;
      LS.removeItem(CFGK);close();location.reload()}});
  f.addEventListener('submit',async e=>{e.preventDefault();const repo=f.querySelector('#ghRepo').value.trim().replace(/^https?:\/\/github\.com\//i,'').replace(/(\.git)?\/?$/,''),tok=f.querySelector('#ghTok').value.trim()||(cfg&&cfg.token);
    const m=f.querySelector('.msg')||f.insertBefore(Object.assign(document.createElement('p'),{className:'msg'}),f.querySelector('label'));
    if(!/^[\w.-]+\/[\w.-]+$/.test(repo)){m.textContent='Enter the repo as owner/name, such as '+DEFREPO;return}if(!tok)return;
    const prev=cfg;cfg={repo,token:tok,...(prev&&prev.api?{api:prev.api}:{})};const btn=f.querySelector('[type=submit]');btn.disabled=true;btn.textContent='Checking…';
    try{const r=await gh('');if(!r.ok)throw ghErr(r,'opening the repo');const j=await r.json();if(j.permissions&&!j.permissions.push)throw new Error('This token can read the repo but not save to it. Give it Contents: Read and write.')}
    catch(err){cfg=prev;btn.disabled=false;btn.textContent=prev&&prev.token?'Save':'Connect';m.textContent=err.message;return}
    LS.setItem(CFGK,JSON.stringify(cfg));close();
    if(setupDone){const d=setupDone;setupDone=null;d('go')}else if(!ready)location.reload();else{failN=0;setStatus('');flush();poll(true)}})}

async function start(){await pull();ready=true;Object.keys(subs).forEach(emit);
  if(typeof document!=='undefined'){
    pollT=setInterval(()=>{if(document.visibilityState==='visible')poll(true)},30000);
    document.addEventListener('visibilitychange',()=>{if(document.hidden)flush();else poll()});
    addEventListener('focus',()=>poll());
    addEventListener('pagehide',()=>saveOut());addEventListener('beforeunload',e=>{if(Object.keys(outbox).length){saveOut();flush();e.preventDefault();e.returnValue=''}})}
  if(Object.keys(outbox).length)soon();return db}

/* connect: resolves to the database, or null to run on this device only (the app's own localStorage mode) */
async function connect(){if(cfg&&cfg.local)return null;
  for(;;){if(!cfg||!cfg.token){const go=await new Promise(r=>{setupDone=r;openSetup('',true)});if(!go)return null}
    try{return await start()}
    catch(e){if(e.auth){const msg=e.message;cfg={...cfg,token:''};const go=await new Promise(r=>{setupDone=r;setupOpen=false;openSetup(msg,true)});if(!go)return null;continue}
      if(typeof document!=='undefined'){const go=await new Promise(r=>{const n=document.getElementById('main');if(n)n.innerHTML=`<div style="padding:24px"><h2>Can’t reach GitHub</h2><p style="margin:8px 0 14px">${e.message}</p><button id="ghRetry">Try Again</button></div>`;const b=document.getElementById('ghRetry');if(b)b.onclick=()=>r(1)});if(go)continue}
      throw e}}}

const G={connect,flush,poll,askPull,pullFile,setup:()=>openSetup('',false),get active(){return !!(cfg&&cfg.token&&ready)},get repo(){return cfg&&cfg.repo},get pending(){return Object.keys(outbox).length},_cache:cache,_fmt:fmt,_setCfg:c=>{cfg=c}};
if(typeof window!=='undefined')window.GHStore=G;if(typeof module!=='undefined')module.exports=G;
})();
