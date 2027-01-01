const $=s=>document.querySelector(s), main=$('main'), esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
let db,leads,current,timer
const msg=t=>$('#msg').textContent=t, btn=(cmd,title,css='')=>`<button class="${css}" data-cmd="${cmd}">${title}</button>`
async function call(path,body){
 let r=await fetch('/api/'+path,{method:body?'POST':'GET',headers:{Authorization:'Bearer '+sessionStorage.fieldworkAccess,'Content-Type':'application/json'},body:body?JSON.stringify(body):undefined})
 if(!r.ok){if(r.status===401){sessionStorage.removeItem('fieldworkAccess');login()}throw Error((await r.json().catch(()=>({}))).detail||'Request failed. Check server and Drive settings.')}
 return path==='export'?r.blob():r.json()
}
function login(){ $('nav').innerHTML=$('#user').innerHTML='';main.innerHTML='<form class="panel login"><h2>Open your workspace</h2><label>Dashboard access key<input id="key" type="password" required autofocus></label><button class="primary">Sign in</button></form>'; $('form').onsubmit=ev=>{ev.preventDefault();sessionStorage.fieldworkAccess=$('#key').value;refresh().catch(e=>msg(e.message))} }
async function refresh(){db=await call('data');leads=Object.values(db.leads).reverse();render();msg(db.failure||'')}
function field(k,title,val,type='text'){return `<label>${title}<input type="${type}" id="${k}" value="${esc(val)}"></label>`}
const tag=t=>`<span class="tag ${esc(t)}">${esc(t)}</span>`
function localClock(l){
 if(!l.timezone)return 'Time zone needed'
 try{return new Intl.DateTimeFormat('en-GB',{timeZone:l.timezone,weekday:'short',hour:'2-digit',minute:'2-digit'}).format(new Date())+' '+l.timezone}
 catch{return 'Check time zone'}
}
function list(){
 let q=$('#query').value.toLowerCase(),stage=$('#stage').value
 let arr=leads.filter(l=>(!stage||l.stage===stage||(stage==='unfinished'&&(l.outstanding||l.pending_reason))||(stage==='pending'&&l.pending_reason)||(stage==='complete'&&l.complete)||(stage==='missing'&&!l.email))&&[l.name,l.city,l.region,l.country,db.markets[l.country],l.industry,l.email,l.phone,l.service].join(' ').toLowerCase().includes(q))
 $('#results').innerHTML=arr.length?`<table><thead><tr><th>Business</th><th>Contact</th><th>Website</th><th>Suggested service</th><th>Service fit</th><th>Status</th></tr></thead><tbody>${arr.map(l=>`<tr data-id="${l.id}"><td><a href="#lead/${l.id}"><b>${esc(l.name)}</b></a><small>${esc([l.industry,l.city,l.region,l.country].filter(Boolean).join(' · '))}</small><small>${esc(localClock(l))}</small></td><td>${esc(l.email||'-')}<small>${esc(l.phone)}</small></td><td>${esc(l.status_site)}</td><td>${esc(l.service||'-')}</td><td>${l.score}</td><td>${tag(l.pending_reason||(l.email_parked?'Email paused':l.complete?'Completed':l.stage))}</td></tr>`).join('')}</tbody></table>`:`<div class="empty"><h2>${leads.length?'No matching leads':'Find your first prospects'}</h2>${leads.length?'Adjust your search or filter.':'Choose countries in Settings and run discovery, or import a CSV.'}</div>`
}
function render(){
 if(!db)return
 let [page,id]=(location.hash.slice(1)||'Leads').split('/')
 $('nav').innerHTML=['Leads','Buyers','Inbox','Activity','Settings'].map(k=>btn('nav/'+k,k,page===k?'active':'')).join('')
 $('#user').innerHTML=btn('logout','Sign out')
 const s=db.settings
 current=db.leads[id]
 let l=current
 if(l){
 let partial=false,editable=partial||['Approved','Review','Research'].includes(l.stage)
 main.innerHTML=`<a href="#Leads">← All leads</a><div class="row"><h1>${esc(l.name)}</h1>${tag(l.pending_reason||(l.email_parked?'Email paused':l.complete?'Completed':l.stage))}</div>
 <div class="grid"><section><div class="panel"><h2>Business</h2><p>Recipient local time &middot; ${esc(localClock(l))}</p>
 ${editable?'':field('timezone','Recipient time zone',l.timezone)+btn('timezone','Save time zone')}<p>${esc([l.industry,l.address,l.city,l.region,l.country].filter(Boolean).join(' · '))}</p><p>${esc(l.description)}</p><p>${esc([...l.emails,...l.phones,l.social].filter(Boolean).join(' · '))}</p>
 ${db.maps_embed?'<iframe title="Google Maps business search" width="100%" height="240" loading="lazy" referrerpolicy="strict-origin-when-cross-origin" src="https://www.google.com/maps/embed/v1/search?key='+encodeURIComponent(db.maps_embed)+'&amp;q='+encodeURIComponent([l.name,l.address,l.city,l.country].filter(Boolean).join(' '))+'"></iframe>':''}
 <a target="_blank" rel="noreferrer" href="https://www.google.com/maps/search/?api=1&query=${encodeURIComponent([l.name,l.address,l.city,l.country].filter(Boolean).join(' '))}">Look up on Google Maps ↗</a><hr><h2>Service fit ${esc(l.score)}/100</h2><p>${esc(l.fit_reason)}</p><h2>${esc(l.status_site)}</h2><p>${esc(l.website)}</p><p>${esc(l.audit)}</p><pre>${esc([...(l.mobile_fixes||[]),...(l.desktop_fixes||[])].join("\n"))}</pre><small>Source · ${esc(l.source||'Import')}</small></div>
 <div class="panel"><h2>Conversation</h2>${db.history.filter(h=>h.lead===id).map(h=>`<small>${esc(h.time+' · '+h.direction+' · '+h.kind)}</small><pre>${esc(h.body)}</pre>`).join('')||'No messages yet.'}</div></section>
 <section class="panel"><h2>${esc(l.subject||'Research pending')}</h2>
 ${editable?`<div class="grid">${field('email','Email',l.email)}${field('phone','Phone',l.phone)}${field('timezone','Time zone',l.timezone)}</div>
 <label>Proposal<textarea rows="10" id="draft">${esc(l.draft)}</textarea></label>
 <p class="muted">Optional overnight email target 5-10 from 17:30 to 08:30 IST. Email 07:00-09:00 or 18:00-20:00 in the recipient's local time zone. Email queues automatically.</p>
 <div class="row">${partial?'':btn('edit','Save draft')}${partial?'':btn('redraft','Regenerate')}${l.stage==='Approved'?btn('hold','Unqueue'):btn('approve','Queue','primary')}</div>`:`<pre>${esc(l.draft)}</pre>`}<hr><div class="row">${btn('take','Take over')}${btn('close','Do not contact','danger')}</div></section></div>`
 return}
 if(page==='Buyers'){
 const items=Object.values(db.opportunities).sort((a,b)=>(b.stage==='Handoff')-(a.stage==='Handoff')||b.score-a.score)
 main.innerHTML=`<div class="row"><h1 class="grow">Buyer requests</h1>${btn('refresh','Refresh')}${btn('run/poll','Check replies')}</div>
 <p>Open a search to review posts. Public search results may include other countries.</p>
 <div class="row">${Object.entries(db.buyer_links).map(([label,url])=>'<a target="_blank" rel="noreferrer" href="'+esc(url)+'">'+esc(label)+'</a>').join('')}</div>
 <details class="panel"><summary>Add a buyer request</summary>${field('buyerTitle','Title','')}${field('buyerUrl','Post URL','')}<label>Request<textarea id="buyerBody"></textarea></label>${btn('buyer/add','Create draft')}</details>
 <label>Filter requests<input id="buyerFilter" placeholder="Channel, status, skill or keyword"></label>
 ${items.map(x=>`<section class="panel opportunity" data-key="${esc(x.id)}"><div class="row">${tag(x.stage)}<b>${esc(x.channel)} &middot; ${esc(x.score)}/100</b> ${esc(x.budget)} &middot; ${esc(x.topic)}</div><h2>${esc(x.title)}</h2><p>${esc(x.description)}</p><a href="${esc(x.url)}" target="_blank" rel="noreferrer">Open original</a><pre>${esc(x.history.join('\n'))}</pre>
 ${['Draft','Clarification','Check delivery'].includes(x.stage)?'<label>Suggested message<textarea class="copy">'+esc(x.next||x.draft)+'</textarea></label>'+btn('buyer/copy','Copy')+btn('buyer/sent','Mark sent'):''}
 ${x.stage!=='Closed'?btn('buyer/reply','Record reply')+btn('buyer/close','Close'):''}</section>`).join('')||'<p>Run discovery or add a post above.</p>'}`
 $('#buyerFilter').oninput=ev=>document.querySelectorAll('.opportunity').forEach(el=>el.hidden=!el.textContent.toLowerCase().includes(ev.target.value.toLowerCase()))
 return}
 if(page==='Settings'){
 main.innerHTML=`<h1>Campaign settings</h1>
 <section class="panel">
 <div class="row"><h2 class="grow">Target countries</h2>${btn('all','Select all 18')}${btn('none','Clear')}</div>
 <p class="muted">Areas and business categories are handled automatically.</p>
 <div class="markets">${Object.entries(db.markets).map(([k,v])=>`<label><input type="checkbox" name="country" value="${k}" ${s.countries.includes(k)?'checked':''}> ${esc(v)} <small>${k}</small></label>`).join('')}</div>
 <div class="row"><span id="selected" class="grow muted"></span>${btn('settings','Save settings')}${btn('searchnow','Save &amp; run discovery','primary')}</div></section>
 <details class="panel"><summary>Advanced settings</summary><p>Tue-Fri &middot; Discovery after initial outreach clears &middot; Report 08:00 IST. Optional overnight email target 5-10 from 17:30 to 08:30 IST. Email 07:00-09:00 or 18:00-20:00 in each recipient’s local time.</p><div class="grid">${Object.entries({batch:'Search batch (1-50)',cap:'Combined daily limit (0-100)',pitch:'Service description'}).map(([k,v])=>field(k,v,s[k],typeof s[k]==='number'?'number':'text')).join('')}
 ${Object.entries({osm:'Enable country discovery',wiki:'Wikidata fallback for empty areas',paused:'Pause scheduled discovery and delivery',psi:'PageSpeed mobile and desktop checks',auto:'Automatically answer one clarification or smaller-scope question',follow:'Up to 3 follow-ups, each 7 days apart',}).map(([k,v])=>`<label><input type="checkbox" id="${k}" ${s[k]?'checked':''}> ${v}</label>`).join('')}
 <div class="wide">${btn('settings','Save settings','primary')}</div></div><p class="muted">Alerts via ${db.notifications}. Storage on ${db.drive?'Google Drive':'local disk'}.</p><hr><label>Buyer RSS or Atom feed<input id="feedUrl" type="url" placeholder="https://"></label>${btn('feed','Import feed')}</details>`
 $('.markets').onchange=()=>{$('#selected').textContent=document.querySelectorAll('[name=country]:checked').length+' selected'}
 $('.markets').onchange()
 return}
 if(page==='Activity'||page==='Inbox'){
 let inbox=page==='Inbox',rows=inbox?db.history:db.events
 main.innerHTML=`<div class="row"><h1 class="grow">${page}</h1>${btn('refresh','Refresh')}${inbox?btn('run/poll','Check replies'):btn('run/report','Report now')+btn('run/sync','Back up')}</div>
 ${inbox&&db.alerts.length?`<section class="panel"><h2>Pending alerts</h2>${db.alerts.slice(-10).reverse().map(a=>'<pre>'+esc(a)+'</pre><hr>').join('')}${btn('clear-alerts','Dismiss all alerts')}</section>`:''}
 ${!inbox&&db.reports.length?'<section class="panel">'+esc(Object.entries(db.reports.at(-1)).map(([k,v])=>k+' '+v).join(' · '))+'</section>':''}
 <section class="panel">${rows.slice(-500).reverse().map(h=>`<small>${esc(h.time)}</small> <a href="#lead/${esc(h.lead)}">${esc(db.leads[h.lead]?.name||'')}</a> <b>${esc(h.action||h.direction+' · '+h.kind)}</b><pre>${esc(h.note||h.body)}</pre><hr>`).join('')||'No activity recorded.'}</section>`
 return}
 const blockers=leads.filter(l=>l.pending_reason)
 const research=blockers.some(l=>l.stage==='Research')
 main.innerHTML=`<div class="row"><h1 class="grow">Lead pipeline</h1>${btn('refresh','Refresh')}${btn('export','Export Excel')}${!blockers.length?btn('run/discover','Run discovery','primary'):research?btn('run/discover','Research current leads','primary'):''}</div>
 ${!db.email_enabled?'<p><strong>Email paused</strong> &middot; Drafts are saved.</p>':db.email_session?`<p>Session starting ${esc(db.email_session.start)} at 17:30 IST &middot; ${db.email_session.sent} of ${db.email_session.target} emails sent &middot; ${(db.email_session.gap/60).toFixed(1)} minutes apart</p>`:''}
 ${db.morning_mode?`<p>Morning discovery &middot; 07:45-08:45 IST &middot; 5 businesses and up to 2 per platform. Overnight paused. ${db.morning?.date?esc(db.morning.date)+' / '+db.morning.sent+' recommendations sent':''}</p>`:''}
 <p>${blockers.length?'Discovery waiting on '+blockers.length+' current leads. '+btn('pending','Show pending'):'The current batch is clear.'}</p>
 <div class="muted">${s.countries.length===1?esc(db.markets[s.countries[0]]):s.countries.length+' countries'} · ${db.live?'Live sending enabled':'Preview mode · Sending off'} · ${s.paused?'Paused':'Last discovery '+(db.last_run||'pending')}</div>
 <div class="row" style="margin-top:12px">${btn("nav/Settings","Choose countries")} ${s.osm?"":"Country discovery disabled"}</div>
 ${db.country_results.length?`<details class="panel"><summary>Last country search · ${db.country_results.reduce((a,r)=>a+r.new,0)} new · ${db.country_results.filter(r=>r.issue).length} with errors</summary><div class="markets">${db.country_results.map(r=>`<div><b>${esc(db.markets[r.code])}</b><br><small>${r.new} new / ${r.checked} checked</small> <span class="danger">${esc(r.issue)}</span></div>`).join('')}</div></details>`:''}
 <div class="stats">${[['Total leads',leads.length],['Awaiting review',leads.filter(l=>l.stage.toLowerCase().includes('review')).length],['Messages sent',db.history.filter(h=>h.direction==='Out').length],['Handed over',leads.filter(l=>l.stage==='Handoff').length]].map(([k,v])=>`<div><small>${k}</small><b>${v}</b></div>`).join('')}</div>
 <div class="row"><input id="query" placeholder="Search leads" aria-label="Search leads"><select id="stage" aria-label="Filter status"><option value="unfinished" selected>Unfinished</option><option value="">All leads</option><option value="pending">Blocking discovery</option><option value="complete">Completed</option><option value="missing">No email</option>${[...new Set(leads.map(l=>l.stage))].map(t=>'<option>'+esc(t)+'</option>').join('')}</select><div class="grow"></div>${btn('run/send','Process queue')}</div>
 <div class="panel scroll" id="results"></div><div class="row"><input id="csv" aria-label="Choose CSV" type="file" accept=".csv">${btn('import','Import CSV')}<small>© OpenStreetMap contributors · ODbL</small></div>`
 $('#query').oninput=list;$('#stage').onchange=list;list()
}
async function monitor(){
 const r=await call('status')
 if(r.busy){msg('Running '+r.busy+'.');timer=setTimeout(()=>monitor().catch(e=>msg(e.message)),2000)}
 else await refresh()
}
document.addEventListener('click',async ev=>{
 const row=ev.target.closest('tr[data-id]');if(row)location.hash='lead/'+row.dataset.id
 const b=ev.target.closest('[data-cmd]');if(!b)return
 let cmd=b.dataset.cmd,p={cmd,id:current?.id};msg('');b.disabled=true
 try{
 if(cmd.startsWith('buyer/')){
 const operation=cmd.split('/')[1],card=b.closest('[data-key]')
 p={cmd:'buyer',operation,key:card?.dataset.key,text:card?.querySelector('.copy')?.value||''}
 if(operation==='copy'){await navigator.clipboard.writeText(p.text);msg('Copied');return}
 if(operation==='add')Object.assign(p,{title:$('#buyerTitle').value,url:$('#buyerUrl').value,text:$('#buyerBody').value})
 if(operation==='reply'){p.text=prompt('Paste the exact reply');if(!p.text)return}
 if(operation==='close'&&!confirm('Stop outreach to this request?'))return
 }
 if(cmd==='logout'){clearTimeout(timer);sessionStorage.removeItem('fieldworkAccess');location.reload();return}
 if(cmd.startsWith('nav/')){location.hash=cmd.split('/')[1];return}
 if(cmd==='pending'){$('#stage').value='pending';$('#query').value='';list();return}
 if(cmd==='refresh')return await refresh()
 if(cmd==='export'){let a=document.createElement('a');a.href=URL.createObjectURL(await call('export'));a.download='Outreach.xlsx';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),5000);return}
 if(cmd.startsWith('run/')){await call(cmd,{});await monitor();return}
 if(cmd==='all'||cmd==='none'){
  document.querySelectorAll('[name=country]').forEach(x=>x.checked=cmd==='all'&&db.default_markets.includes(x.value))
  $('.markets').onchange()
  return
 }
 if(cmd==='feed')p.url=$('#feedUrl').value
 if(cmd==='settings'||cmd==='searchnow'){
  p.cmd='settings'
  const countries=Array.from(document.querySelectorAll('[name=country]:checked'),x=>x.value)
  if(!countries.length)throw Error('Choose at least one country')
  p.settings=Object.fromEntries(Object.entries(db.settings).map(([k,v])=>[k,k==='countries'?countries:typeof v==='boolean'?$('#'+k).checked:typeof v==='number'?Number($('#'+k).value):$('#'+k).value]))
  if(cmd==='searchnow'){
   p.settings.osm=true
   await call('change',p)
   db.settings=p.settings
   location.hash='Leads'
   await call('run/discover',{})
   return await monitor()
  }
 }
 if(cmd==='import'){let f=$('#csv').files[0];if(!f)throw Error('Select a CSV first');p.csv=await f.text()}
 if(cmd==='timezone')p.timezone=$('#timezone').value
 if(['edit','approve','redraft'].includes(cmd))for(let k of ['email','phone','timezone','draft'])p[k]=$('#'+k)?.value||''
 if(['close','clear-alerts'].includes(cmd)&&!confirm('Confirm this action?'))return
 await call('change',p);await refresh();msg('Saved')
 }catch(e){msg(e.message)}finally{b.disabled=false}
})
window.onhashchange=render
if(sessionStorage.fieldworkAccess)refresh().catch(e=>msg(e.message));else login()