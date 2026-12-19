/* ---- MIGRATION START ---- */
function buildPlan(WB,ctx){
  const {findTeam,norm,bare,properName,TEAMS}=ctx;
  const log=[],plan={meta:{},teams:{},season:{id:'',records:{},power:{},direction:{},market:{},playoffEdits:{}},players:{},stats:{},picks:{},tx:{},notes:{},log};
  const sheet=re=>{const k=Object.keys(WB).find(n=>re.test(n));return k?WB[k]:null};
  const cell=(r,i)=>String((r||[])[i]??'').trim();
  const tcode=s=>{const c=findTeam(s);return c&&c!=='FA'?c:''};
  const pid=n=>'p_'+bare(n).replace(/ /g,'-').slice(0,120);
  const hdrIdx=(H,re)=>H.findIndex(h=>re.test(String(h).trim()));

  /* names we can display in proper case */
  const proper=new Map();
  const addProper=n=>{n=String(n||'').trim();if(n&&/[a-z]/.test(n)&&!proper.has(bare(n)))proper.set(bare(n),n)};
  for(const n of Object.keys(WB)){if(/team rosters/i.test(n))WB[n].slice(1).forEach(r=>r.forEach(addProper))}
  for(const n of Object.keys(WB)){if(/per ?36/i.test(n)){const H=WB[n][0]||[],i=hdrIdx(H,/^player$/i);WB[n].slice(1).forEach(r=>addProper(cell(r,i)))}}
  const disp=n=>proper.get(bare(n))||properName(n);

  /* ---- season tab: conferences, divisions, records, power rankings, direction ---- */
  const sKey=Object.keys(WB).find(n=>/^\d{4}-\d{2}\b/.test(n));
  const season=sKey?sKey.match(/^\d{4}-\d{2}/)[0]:'2024-25';plan.season.id=season;
  const divs={R:[],F:[]},teamDiv={};const cps=['Pre OVR','Pre TP','Dec','Jan','ASG','Final'];
  if(sKey){const S=WB[sKey];const blocks=[];
    (S[0]||[]).forEach((c,i)=>{if(/conference/i.test(c))blocks.push({i,conf:/forge/i.test(c)?'F':'R',name:properName(c)})});
    plan.meta.confNames={};blocks.forEach(b=>plan.meta.confNames[b.conf]=b.name);
    let dirStart=S.findIndex(r=>/^team direction$/i.test(cell(r,0)));if(dirStart<0)dirStart=S.length;
    for(let ri=1;ri<dirStart;ri++){const r=S[ri];for(const b of blocks){const o=b.i,a=cell(r,o);if(!a)continue;
      const code=tcode(a);
      if(code&&/^\d+\s*-\s*\d+$/.test(cell(r,o+3))){const [w,l]=cell(r,o+3).split('-').map(x=>parseInt(x));plan.season.records[code]={w,l};
        const d=divs[b.conf];teamDiv[code]={conf:b.conf,div:Math.max(0,d.length-1)};
        plan.season.direction[code]={dir:cell(r,o+1)};
        const vals=[cell(r,o+9),cell(r,o+10),cell(r,o+8),cell(r,o+7),cell(r,o+6),cell(r,o+5)];const p={};vals.forEach((v,k)=>{if(/^\d+$/.test(v))p[cps[k]]=+v});plan.season.power[code]=p}
      else if(/^[A-Z][A-Z .'-]+$/.test(a)&&!/avg/i.test(a)&&!code&&/^(ovr)$/i.test(cell(r,o+9)))divs[b.conf].push(properName(a))}}
    for(let ri=dirStart+1;ri<S.length;ri++){const r=S[ri];for(const o of [0,12]){const code=tcode(cell(r,o));if(!code)continue;const d=plan.season.direction[code]=plan.season.direction[code]||{};
      if(cell(r,o+2))d.setting=cell(r,o+2);if(cell(r,o+3))d.updated=cell(r,o+3);const notes=[];for(let k=o+4;k<(o===0?12:r.length);k++)if(cell(r,k))notes.push(cell(r,k));if(notes.length)d.note=notes.join(' ')}}
    const MK=/^(buy|sell|market|tryout|contend|rebuild)$/i;
    S.forEach(r=>r.forEach((c,i)=>{if(i>=24){const code=tcode(c);if(code&&MK.test(cell(r,i+1)))plan.season.market[code]=cell(r,i+1)}}));
    log.push(`${sKey}: ${Object.keys(plan.season.records).length} team records, divisions ${divs.R.join('/')} and ${divs.F.join('/')}`)}
  plan.meta.season=season;plan.meta.seasons=[season];plan.meta.checkpoints=cps;
  plan.meta.divs={R:divs.R.length?divs.R:['Division 1','Division 2','Division 3'],F:divs.F.length?divs.F:['Division 4','Division 5','Division 6']};
  plan.meta.teams=teamDiv;

  /* ---- fantasy draft: coaches, styles, owner notes, draft rosters ---- */
  const FD=sheet(/fantasy draft/i);
  if(FD){const hi=FD.findIndex(r=>r.some(c=>/^pick$/i.test(c))&&r.some(c=>/^coach$/i.test(c)));const H=FD[hi]||[];
    const ix=k=>hdrIdx(H,k);const iP=ix(/^pick$/i),iTP=ix(/tp rank/i),iT=ix(/^team$/i),iS=ix(/^style$/i),iSN=ix(/style note/i),iC=ix(/^coach$/i),iO=ix(/owner/i),i2k=ix(/2k salary/i),iDS=ix(/draft salary/i),iTax=ix(/tax space/i),iHC=ix(/^hard cap/i);
    const rc=[];H.forEach((h,i)=>{if(/^\d+(\(|$)/.test(String(h).trim())&&i>iHC)rc.push(i)});
    const coachName=s=>s.replace(/([a-z])([A-Z])/g,'$1 $2').replace(/([A-Z]+)([A-Z][a-z])/g,'$1 $2').trim();
    for(const r of FD.slice(hi+1)){const code=tcode(cell(r,iT));if(!code)continue;
      plan.teams[code]={coach:coachName(cell(r,iC)),style:cell(r,iS),styleNote:cell(r,iSN),ownerNote:cell(r,iO),draftPick:parseInt(cell(r,iP))||'',tpRank:parseInt(cell(r,iTP))||'',salary2k:cell(r,i2k),draftSalary:cell(r,iDS),taxSpace:cell(r,iTax),hardCap:cell(r,iHC),draftRoster:rc.map(i=>cell(r,i)).filter(v=>v&&!/^\$/.test(v))}}
    log.push(`Fantasy draft: ${Object.keys(plan.teams).length} teams with coach, style and draft roster`)}

  /* ---- ratings ---- */
  const RT=sheet(/data.*ratings/i);
  if(RT){const H=RT[0].map(h=>String(h).trim());const iN=hdrIdx(H,/^player$/i),iNN=hdrIdx(H,/normalized/i),iPos=hdrIdx(H,/^position$/i),iO=hdrIdx(H,/^overall$/i),iPot=hdrIdx(H,/^potential$/i);
    const attr=[],badge=[];H.forEach((h,i)=>{if(/^badge:/i.test(h))badge.push([i,h.replace(/^badge:\s*/i,'')]);else if(i>iO&&i!==iPot&&h)attr.push([i,h])});
    plan.meta.attrs=attr.map(a=>a[1]);plan.meta.badges=badge.map(b=>b[1]);
    for(const r of RT.slice(1)){const raw=cell(r,iN)||cell(r,iNN);if(!raw)continue;const id=pid(raw);const o={name:disp(raw),pos:cell(r,iPos),ovr:parseInt(cell(r,iO))||'',pot:cell(r,iPot),team:'FA',r:{},b:{}};
      attr.forEach(([i,h])=>{const v=cell(r,i);if(v!=='')o.r[h]=/^\d+$/.test(v)?+v:v});badge.forEach(([i,h])=>{const v=cell(r,i).toUpperCase();if(v&&v!=='0')o.b[h]=v});
      if(o.ovr)o.hist=[{d:'workbook',ovr:o.ovr}];plan.players[id]=o}
    log.push(`Ratings: ${Object.keys(plan.players).length} players with full attributes and badges`)}

  /* ---- rosters: full team-roster columns first, then fantasy-draft picks for the rest ---- */
  const TR=sheet(/team rosters/i),src={};const assigned=new Set();
  const ensure=(name,code)=>{const id=pid(name);if(!plan.players[id])plan.players[id]={name:disp(name),pos:'',ovr:'',team:'FA',r:{},b:{}};plan.players[id].team=code;assigned.add(id);return id};
  if(TR){const H=TR[0];const cols=H.map((h,i)=>({i,code:tcode(h),names:TR.slice(1).map(r=>cell(r,i)).filter(Boolean)}));
    cols.filter(c=>c.code&&c.names.length>=13).forEach(c=>{c.names.forEach(n=>ensure(n,c.code));src[c.code]='roster'});
    cols.filter(c=>c.code&&c.names.length&&c.names.length<13&&!src[c.code]).forEach(c=>{c.names.forEach(n=>{if(!assigned.has(pid(n)))ensure(n,c.code)});src[c.code]='partial'})}
  const cands=Object.entries(plan.players).map(([id,p])=>({id,t:bare(p.name).split(' ')}));
  const unresolved=[];
  for(const [code,t] of Object.entries(plan.teams)){if(src[code]==='roster')continue;let n=0;
    for(const s0 of t.draftRoster||[]){if(/^\$/.test(s0))continue;const s=bare(s0.replace(/[*^]/g,''));if(!s)continue;const st=s.split(' ');
      let m=cands.filter(c=>c.t.join(' ')===s);
      if(!m.length)m=cands.filter(c=>c.t.length>=st.length&&c.t.slice(-st.length).join(' ')===s);
      if(!m.length&&st.length>1)m=cands.filter(c=>c.t.length===st.length&&c.t[0].startsWith(st[0])&&c.t.slice(1).join(' ')===st.slice(1).join(' '));
      if(!m.length&&st.length>1)m=cands.filter(c=>c.t.length>st.length&&c.t[0].startsWith(st[0])&&c.t.slice(-(st.length-1)).join(' ')===st.slice(1).join(' '));
      if(!m.length&&st.length===1)m=cands.filter(c=>c.t[0]===s||(s.length>3&&c.t[0].startsWith(s))||(c.t.length>1&&c.t.slice(-1)[0].startsWith(s)&&s.length>4));
      if(m.length>1){const free=m.filter(c=>!assigned.has(c.id));if(free.length)m=free}
      if(m.length>1){const ov=c=>+plan.players[c.id].ovr||0;m.sort((a,b)=>ov(b)-ov(a));if(ov(m[0])===ov(m[1]))m=[]}
      if(m.length&&!assigned.has(m[0].id)){plan.players[m[0].id].team=code;assigned.add(m[0].id);n++}else if(!m.length)unresolved.push(`${s0} (${code})`)}
    src[code]=src[code]||'draft'}
  Object.entries(src).forEach(([c,s])=>{plan.teams[c]=plan.teams[c]||{};plan.teams[c].rosterSource=s});
  log.push(`Rosters: ${Object.values(src).filter(s=>s==='roster').length} teams from DATA - TEAM ROSTERS, ${Object.values(src).filter(s=>s!=='roster').length} from the fantasy draft (check these for later trades)`);
  if(unresolved.length)log.push(`Could not match ${unresolved.length} fantasy-draft names: ${unresolved.join(', ')}`);

  /* ---- per-36 stats ---- */
  for(const n of Object.keys(WB)){const m=/per ?36\D*(\d{4})/i.exec(n);if(!m)continue;const R=WB[n],H=R[0]||[];
    const iN=hdrIdx(H,/^player$/i),iT=hdrIdx(H,/^team$/i),iG=hdrIdx(H,/^(g|gp|games)$/i),iF=hdrIdx(H,/fga/i),i3=hdrIdx(H,/3pa/i);
    const rows=R.slice(1).filter(r=>cell(r,iN)).map(r=>[disp(cell(r,iN)),cell(r,iT),cell(r,iG),cell(r,iF),cell(r,i3)].join('\t'));
    plan.stats['per36-'+m[1]]={label:m[1],kind:'per36',rows,source:n};log.push(`${n}: ${rows.length} player stat lines`)}

  /* ---- draft picks ---- */
  const DP=sheet(/data.*draft ?picks/i);
  if(DP){const H=DP[0];const ix=re=>hdrIdx(H,re);const iY=ix(/^year$/i),iR=ix(/^round$/i),iO=ix(/original/i),iC=ix(/current owner/i),iP=ix(/^protection$/i),iPD=ix(/protection detail/i),iSW=ix(/swap with/i),iSR=ix(/swap received/i),iN=ix(/^notes$/i);
    for(const r of DP.slice(1)){const y=cell(r,iY);if(!/^\d{4}$/.test(y))continue;const o=tcode(cell(r,iO));if(!o)continue;
      const doc=plan.picks[y]=plan.picks[y]||{year:+y,rows:[]};doc.rows.push({r:+cell(r,iR)||1,orig:o,owner:tcode(cell(r,iC))||o,prot:cell(r,iP),protDetail:cell(r,iPD),swapWith:tcode(cell(r,iSW)),swapRecv:cell(r,iSR),notes:cell(r,iN)})}
    const prot=new Set(),swap=new Set();DP.slice(1).forEach(r=>{if(/^(top|lottery|freeze)/i.test(cell(r,17)))prot.add(cell(r,17));if(/^(best|worst)$/i.test(cell(r,18)))swap.add(cell(r,18))});
    plan.meta.protections=[...prot];log.push(`Draft picks: ${Object.values(plan.picks).reduce((a,d)=>a+d.rows.length,0)} picks across ${Object.keys(plan.picks).length} drafts`)}

  /* ---- trades, signings, coaching ---- */
  const TX=sheet(/trades and trx/i);let base=Date.UTC(2025,5,30),seq=0;const tsNext=()=>base-(seq++)*60000;
  if(TX){const hi=TX.findIndex(r=>/^trades$/i.test(cell(r,0)));const sc=hi>=0?TX[hi].findIndex(c=>/extensions and signings/i.test(c)):-1;
    let cur=null,date='';const trades=[];const close=()=>{if(cur&&cur.parts.length)trades.push(cur);cur=null};
    for(let ri=hi+1;hi>=0&&ri<TX.length;ri++){const r=TX[ri],d=cell(r,0),t=cell(r,1);
      if(/^\d{1,2}\/\d{1,2}$/.test(d)){close();date=d}
      if(!t){close();continue}
      if(t.startsWith('+')&&cur&&cur.parts.length){cur.parts[cur.parts.length-1].gets+=' '+t;continue}
      const m=/^(.*?)\s+receive[rs]*\s+(.*)$/i.exec(t);if(!m)continue;const code=tcode(m[1]);
      if(!cur||cur.parts.some(p=>p.team===code))close();cur=cur||{date,parts:[]};cur.parts.push({team:code,gets:m[2].replace(/\s+/g,' ').trim()})}
    close();
    trades.forEach(tr=>{const teams=[...new Set(tr.parts.map(p=>p.team).filter(Boolean))];plan.tx['wb-trade-'+(seq)]={season,date:tr.date,type:'Trade',teams,parts:tr.parts,moves:[],text:tr.parts.map(p=>`${p.team||'?'} receive ${p.gets}`).join('; '),ts:tsNext(),src:'workbook'}});
    let ns=0;if(sc>0)for(let ri=hi+1;ri<TX.length;ri++){const t=cell(TX[ri],sc);if(!t)continue;const m=/^(.*?)\s+(sign|extend|re-sign)s?\b/i.exec(t);const code=m?tcode(m[1]):'';
      plan.tx['wb-sign-'+(seq)]={season,date:'',type:/extend/i.test(t)?'Extension':'Signing',teams:code?[code]:[],moves:[],text:t,ts:tsNext(),src:'workbook'};ns++}
    let nc=0;const ci=TX.findIndex(r=>r.some(c=>/coaching hot seat/i.test(c)));
    if(ci>=0){const col=TX[ci].findIndex(c=>/coaching hot seat/i.test(c));
      for(let ri=ci+1;ri<TX.length;ri++){const d=cell(TX[ri],col),t=cell(TX[ri],col+1);if(!t||/^hot seat/i.test(d))continue;const seg=t.split(/\s+-\s+/);const code=tcode(seg[0]);if(!code)continue;
        const coach=seg[1]||'',rest=seg.slice(2).join(' - ');const tm=plan.teams[code]=plan.teams[code]||{};
        const hired=/hired\s+(.+?)(\s*\(x-x\))?$/i.exec(rest);
        if(/fired/i.test(rest)){tm.coach=hired?properName(hired[1].replace(/\(interim\)/i,'').trim())+(/interim/i.test(hired[1])?' (interim)':''):'';tm.hotSeat=false;tm.coachHistory=[{coach,until:((/fired\s+([\d/]+)/i.exec(rest)||[])[1]||'')}]}
        else{tm.hotSeat=true;tm.hotSeatSince=d}
        plan.tx['wb-coach-'+seq]={season,date:d,type:'Coaching',teams:[code],moves:[],text:/fired/i.test(rest)?`${coach} on the hot seat ${d}; ${rest.replace(/\s*\(x-x\)/i,'').toLowerCase().replace(/\b\w/g,c=>c.toUpperCase())}`:`${coach} on the hot seat`,ts:tsNext(),src:'workbook'};nc++}}
    log.push(`Transactions: ${trades.length} trades, ${ns} signings and extensions, ${nc} coaching entries`);
    const rules=[],ext=[];for(let ri=1;ri<Math.max(hi,1);ri++){const r=TX[ri];const a=[cell(r,0),cell(r,1)].filter(Boolean).join(' ');if(a)rules.push(a);if(cell(r,9))ext.push(cell(r,9))}
    if(rules.length)plan.notes['salary-cap-trades']={title:'Salary cap trade rules',body:rules.join('\n'),order:1};
    if(ext.length)plan.notes['unrealistic-extensions']={title:'Unrealistic extensions',body:ext.join('\n'),order:2}}

  /* ---- playoff edits ---- */
  const PE=sheet(/playoff edits/i);
  if(PE){let n=0;const rules=[];for(const r of PE.slice(1)){const code=tcode(cell(r,0));
      if(!code){const t=r.map(c=>String(c).trim()).filter(c=>c&&!/^\d+$/.test(c)&&c.length>3);if(t.length)rules.push(t.join(' — '));continue}
      const g=[];for(let i=6;i<r.length;i+=3){const p=cell(r,i);if(p)g.push({p,shot:cell(r,i+1),touch:cell(r,i+2)})}
      plan.season.playoffEdits[code]={coach:cell(r,1),rotation:cell(r,2),mins:cell(r,3),helpd:cell(r,4),pass:cell(r,5),groups:g,done:true};n++}
    if(rules.length)plan.notes['playoff-adjustments']={title:'Playoff adjustments',body:rules.join('\n'),order:3};log.push(`Playoff edits: ${n} teams`)}

  /* ---- roster update tracker ---- */
  const RU=sheet(/roster update helper/i);
  if(RU){const hi=RU.findIndex(r=>/^ratings$/i.test(cell(r,1))&&/^badges$/i.test(cell(r,2)));let n=0;const todo=[];
    if(hi>=0){for(const r of RU.slice(hi+1)){const code=tcode(cell(r,0));if(code){const tm=plan.teams[code]=plan.teams[code]||{};tm.updates={ratings:cell(r,1),badges:cell(r,2),tend:cell(r,4),playoffs:/done/i.test(cell(r,7))};n++}
      for(let i=8;i<r.length;i++){const c=cell(r,i);if(c&&!/^playoff updates todo$/i.test(c))todo.push(c)}}}
    if(todo.length)plan.notes['playoff-sliders']={title:'Playoff slider updates',body:todo.join('\n'),order:4};log.push(`Roster update tracker: ${n} teams`)}

  /* ---- slider log, trade and free-agency rules ---- */
  const SL=sheet(/slider/i);
  if(SL){const col=(c,from)=>SL.slice(from).map(r=>cell(r,c)).filter(v=>v&&!/^-?[\d.]+$/.test(v));
    const a=col(13,30),b=col(37,30),c=col(41,10);const body=[a.length?'Version notes\n'+a.join('\n'):'',b.length?'Adjustments\n'+b.join('\n'):'',c.length?'Fixes tried\n'+c.join('\n'):''].filter(Boolean).join('\n\n');
    if(body)plan.notes['sliders']={title:'Slider tuning log',body,order:5}}
  const TC=sheet(/trade creator/i);
  if(TC){const lines=[];const hi=TC.findIndex(r=>/asset valuation/i.test(cell(r,0)));if(hi>=0)for(let k=hi+1;k<hi+5;k++){const t=(TC[k]||[]).slice(0,4).map(String).filter(Boolean);if(t.length)lines.push(t.join(' · '))}
    const pi=TC.findIndex(r=>r.some(c=>/standard draft pick asset table/i.test(c)));if(pi>=0){const c0=TC[pi].findIndex(c=>/standard draft pick/i.test(c));lines.push('','Standard draft pick asset table');for(let k=pi+1;k<TC.length;k++){const t=(TC[k]||[]).slice(c0-1,c0+5).map(x=>String(x).trim()).filter(Boolean);if(t.length)lines.push(t.join(' · '))}}
    TC.forEach(r=>r.forEach(c=>{if(/^\*|if need|if negative|system fit:/i.test(String(c).trim()))lines.push(String(c).trim())}));
    if(lines.length)plan.notes['trade-valuation']={title:'Trade valuation',body:lines.join('\n'),order:6}}
  const FA=sheet(/free agent/i);
  if(FA){const lines=[];FA.forEach(r=>r.forEach(c=>{const s=String(c).trim();if(/^(contenders|market players|tryouts)\b.*-/i.test(s)||/^\+/.test(s))lines.push(s)}));
    const wi=FA.findIndex(r=>/^winner$/i.test(cell(r,0)));if(wi>0){lines.unshift('Team valuation weights: '+(FA[wi]||[]).slice(0,5).map((h,i)=>`${properName(h)} ${cell(FA[wi-1],i)}`).join(', '))}
    const bi=FA.findIndex(r=>/notable buyouts/i.test(cell(r,0)));if(bi>=0){lines.push('','Notable buyouts');for(let k=bi+1;k<FA.length;k++){const t=[cell(FA[k],0),cell(FA[k],3)].filter(Boolean);if(!t.length)break;lines.push(t.join('; '))}}
    if(lines.length)plan.notes['free-agency']={title:'Free agency rules',body:[...new Set(lines)].join('\n'),order:7}}
  log.push(`Rulebook: ${Object.keys(plan.notes).length} sections`);
  return plan}
/* ---- MIGRATION END ---- */
