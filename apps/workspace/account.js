(()=> {
const $=id=>document.getElementById(id);
let token=null, generation=0, selectedAgent='', refreshOverview=null, refreshMonitor=null;
document.addEventListener('aadhi-route',({detail})=>{
 if(detail.signedIn&&['/workspace','/app'].includes(detail.path))void refreshOverview?.();
 if(detail.signedIn&&detail.path==='/runs')void refreshMonitor?.();
});
const draftAgents=new Map();
function setSession(signedIn){document.body.dataset.signedIn=String(signedIn);document.dispatchEvent(new Event('aadhi-session'));}
const status=$('account-status');
function downloadFile(name, content, type){
 const url=URL.createObjectURL(new Blob([content],{type}));
 const link=document.createElement('a');
 link.href=url;link.download=name;link.click();
 setTimeout(()=>URL.revokeObjectURL(url),1000);
}

async function apiResponse(path,method='GET',body){
 const requestToken=token;
 const headers={};
 if(token)headers.Authorization='Bearer '+token;
 if(body!==undefined)headers['Content-Type']='application/json';
 const r=await fetch('/api/'+path,{method,headers,body:body===undefined?undefined:JSON.stringify(body),cache:'no-store'});
 if(r.status===422||r.status===502){
  const error=await r.json().catch(()=>null);
  if(typeof error?.detail==='string')throw Error(error.detail);
 }
 if(!r.ok){if(r.status===401&&requestToken&&token===requestToken)reset();throw Error(r.status===403?'Access denied':r.status===401?'Authentication required or invalid credentials':r.status===409?'Request conflicts with current state or limits':'Request failed ('+r.status+')');}
 return r;
}
async function api(path,method='GET',body){
 const response=await apiResponse(path,method,body);
 return response.status===204?null:response.json();
}
function reset(){generation++;refreshOverview=null;refreshMonitor=null;token=null;selectedAgent='';draftAgents.clear();setSession(false);$('auth-forms').hidden=false;$('tenant-workspace').hidden=true;$('tenant').replaceChildren();for(const id of ['jobs','tower-content','schedule-content','run-content','application-content','team-content','trading-content'])$(id).replaceChildren();$('browser-workspace').replaceChildren();$('assistant-tools').replaceChildren();$('browser-signin').hidden=Boolean(token);$('draft').reset();$('join-team').reset();$('join-team').parentElement.open=false;status.textContent='Sign in to access your organization, AI Browser sessions, and task drafts.';}
async function refresh(){
 const g=++generation, tenant=$('tenant').value;
 for(const id of ['jobs','tower-content','schedule-content','run-content','application-content','team-content','trading-content'])$(id).replaceChildren();$('browser-workspace').replaceChildren();$('assistant-tools').replaceChildren();$('browser-signin').hidden=Boolean(token);
 if(!tenant)return;
 $('workspace-summary-metrics').replaceChildren();
 $('workspace-priorities').hidden=true;
 $('workspace-dashboard-panels').hidden=true;
 for(const metric of ['succeeded','failed','total'])$('automation-'+metric).textContent='—';
 $('workspace-summary-status').textContent='Loading workspace overview…';
 const updateOverview=refreshOverview=controlPanel(tenant,g);
 const role=$('tenant').selectedOptions[0]?.dataset.role;
 const canManage=['owner','admin'].includes(role);
 if(canManage)teamPanel(tenant,g,role==='owner');
 tradingPanel(tenant,g,canManage,role==='owner');
 const schedules=schedulePanel(tenant,g,canManage,updateOverview);
 const applications=applicationPanel(tenant,g,updateOverview,canManage);
 await Promise.all([
  monitorPanel(tenant,g,updateOverview,canManage),
  browserPanel(tenant,g,updateOverview),
  showJobs(tenant,g,updateOverview,schedules,applications,canManage).catch(e=>{
   if(g===generation)status.textContent='Task drafts unavailable: '+e.message;
  })
 ]);
}

function tradingPanel(tenant,g,canManage,isOwner){
 const root=$('trading-content');root.replaceChildren();
 const path='tenants/'+encodeURIComponent(tenant)+'/trading';
 const el=(tag,props={},...children)=>{const node=Object.assign(document.createElement(tag),props);node.append(...children);return node;};
 const money=(value,currency)=>{try{return new Intl.NumberFormat(undefined,{style:'currency',currency,maximumFractionDigits:2}).format(value);}catch{return Number(value).toFixed(2)+' '+currency;}};
 const time=value=>value?new Intl.DateTimeFormat(undefined,{dateStyle:'medium',timeStyle:'short'}).format(value*1000):'—';
 const qty=value=>new Intl.NumberFormat(undefined,{maximumFractionDigits:6}).format(value);
 const labels={daily_loss_limit_reached:'Daily loss limit reached',daily_profit_target_reached:'Daily profit target reached',automation_stopped:'Automation stopped in Control Tower'};
 const message=el('p',{className:'trading-message'});message.setAttribute('role','status');
 const body=el('div',{className:'trading-body'});
 root.append(message,body);
 function table(caption,headers,rows){
  if(!rows.length)return el('p',{className:'trading-empty',textContent:'No '+caption.toLowerCase()+' yet.'});
  const head=el('tr',{},...headers.map(h=>el('th',{scope:'col',textContent:h})));
  const tbody=el('tbody');
  for(const cells of rows)tbody.append(el('tr',{},...cells.map((cell,i)=>{const td=el('td');td.dataset.label=headers[i];td.append(cell??'');return td;})));
  return el('div',{className:'trading-table'},el('table',{},el('caption',{className:'visually-hidden',textContent:caption}),el('thead',{},head),tbody));
 }
 async function act(fn,done){
  message.textContent='Working…';
  try{const result=await fn();if(g!==generation)return;message.textContent=done(result);await load();}
  catch(e){if(g===generation)message.textContent=e.message;}
 }
 function settingsForm(data){
  const s=data.settings, form=el('form',{className:'trading-settings'});
  const field=(name,label,type,extra={})=>{
   const input=el('input',{name,type,...extra});
   if(type==='checkbox')input.checked=Boolean(s[name]);else input.value=s[name];
   const wrap=el('label',{className:type==='checkbox'?'trading-check':''});
   if(type==='checkbox')wrap.append(input,' '+label);else wrap.append(label,input);
   return wrap;
  };
  const select=(name,label,options)=>{
   const input=el('select',{name},...options.map(([value,text])=>el('option',{value,textContent:text})));input.value=s[name];
   return el('label',{},label,input);
  };
  const num={step:'any',min:'0',inputMode:'decimal'};
  const groups=[
   ['Agent',[field('enabled','Agent on','checkbox'),field('auto_run','Run automatically','checkbox'),
    field('interval_seconds','Check every (seconds)','number',{min:'60',max:'86400',step:'1'}),
    select('mode','Trading mode',[['paper','Paper (simulated)'],['live','Live (real money)']]),
    select('live_approval','Live order approval',[['every_order','Approve every live order'],['above_threshold','Auto within limits, approve large entries']]),
    field('approval_threshold','Approve entries above','number',num)]],
   ['Risk limits',[field('capital','Capital','number',num),field('currency','Currency','text',{maxLength:5,pattern:'[A-Z]{3,5}'}),
    field('max_position_pct','Max position (% of capital)','number',num),field('stop_loss_pct','Stop-loss (%)','number',{...num,min:'0.1'}),
    field('take_profit_pct','Take-profit (%)','number',num),field('daily_loss_limit','Daily loss limit','number',num),
    field('daily_profit_target','Daily profit target (stops new trades)','number',num),
    field('max_open_positions','Max open positions','number',{min:'1',max:'50',step:'1'}),
    field('max_trades_per_day','Max entries per day','number',{min:'1',max:'500',step:'1'})]],
   ['Strategy',[field('fast_window','Fast average (bars)','number',{min:'2',max:'100',step:'1'}),
    field('slow_window','Slow average (bars)','number',{min:'3',max:'400',step:'1'}),
    field('fee_bps','Fees per side (basis points)','number',num),field('timezone','Trading day timezone','text')]],
  ];
  for(const [title,fields] of groups)form.append(el('fieldset',{},el('legend',{textContent:title}),el('div',{className:'trading-fields'},...fields)));
  const symbols=el('textarea',{name:'symbols',rows:4,spellcheck:false,value:s.symbols.map(x=>x.symbol+' '+x.market).join('\n')});
  form.append(el('label',{},'Symbols, one per line as SYMBOL market (crypto or stock). Example: BTCUSDT crypto, NSE:INFY stock',symbols));
  const acknowledge=el('input',{type:'checkbox',name:'acknowledge'});
  const ackLabel=el('label',{className:'trading-check trading-ack'},acknowledge,' I have read the risk disclosure and accept that live trading can lose money.');
  form.append(ackLabel,el('button',{textContent:'Save settings'}));
  form.onsubmit=event=>{
   event.preventDefault();
   const values=new FormData(form);
   const settings={};
   for(const key of Object.keys(s)){
    if(key==='symbols')continue;
    const input=form.elements[key];if(!input)continue;
    if(input.type==='checkbox')settings[key]=input.checked;
    else if(input.type==='number')settings[key]=['max_open_positions','max_trades_per_day','fast_window','slow_window','interval_seconds'].includes(key)?parseInt(input.value,10):Number(input.value);
    else settings[key]=String(values.get(key)).trim();
   }
   settings.symbols=String(values.get('symbols')).split('\n').map(line=>line.trim()).filter(Boolean).map(line=>{const [symbol,market='crypto']=line.split(/[\s,]+/);return {symbol:symbol.toUpperCase(),market:market.toLowerCase()};});
   if(settings.mode==='live'&&!isOwner){message.textContent='Only the organization owner can turn on live trading.';return;}
   void act(()=>api(path+'/settings','PUT',{settings,acknowledge_risk:acknowledge.checked}),()=>'Trading settings saved.');
  };
  return el('details',{className:'trading-card trading-settings-card',open:!s.enabled},el('summary',{textContent:'Agent settings and risk limits'}),form);
 }
 async function load(){
  if(g!==generation)return;
  let data;
  try{data=await api(path);}catch(e){if(g===generation)message.textContent='Trading agent unavailable: '+e.message;return;}
  if(g!==generation)return;
  const s=data.settings,c=s.currency,today=data.today;
  const mode=el('span',{className:'trading-mode',textContent:s.mode==='live'?'Live trading':'Paper trading'});mode.dataset.mode=s.mode;
  const state=el('span',{className:'trading-state',textContent:!s.enabled?'Agent off':today.halted?labels[today.halted]||today.halted:s.auto_run?'Running automatically':'On, manual runs'});
  state.dataset.halted=String(Boolean(today.halted||!s.enabled));
  const pnl=el('strong',{textContent:money(today.realized_pnl,c)});pnl.dataset.sign=today.realized_pnl<0?'negative':today.realized_pnl>0?'positive':'zero';
  const lossMeter=el('progress',{max:today.loss_limit,value:Math.min(Math.max(-today.realized_pnl,0),today.loss_limit)});lossMeter.setAttribute('aria-label','Daily loss limit used');
  const targetMeter=el('progress',{max:today.profit_target||1,value:today.profit_target?Math.min(Math.max(today.realized_pnl,0),today.profit_target):0});targetMeter.setAttribute('aria-label','Daily profit target progress');
  const metrics=el('div',{className:'trading-metrics'},
   el('article',{},el('span',{textContent:'Realized today'}),pnl,el('small',{textContent:today.closed_trades+' closed trades · '+today.entries+' entries'})),
   el('article',{},el('span',{textContent:'Daily loss limit'}),el('strong',{textContent:money(today.loss_limit,c)}),lossMeter),
   el('article',{},el('span',{textContent:'Daily profit target'}),el('strong',{textContent:today.profit_target?money(today.profit_target,c):'Off'}),targetMeter),
   el('article',{},el('span',{textContent:'Available cash'}),el('strong',{textContent:money(data.cash,c)}),el('small',{textContent:'Last run '+time(data.last_run_at)})));
  const brokers=el('ul',{className:'trading-brokers'},...['crypto','stock'].map(market=>{
   const name=data.brokers[market];
   const item=el('li',{textContent:(market==='crypto'?'Crypto: ':'Stocks: ')+(name?name+' connected':'no broker keys on the server')});item.dataset.connected=String(Boolean(name));return item;}));
  const controls=el('div',{className:'trading-controls'});
  if(canManage){
   const run=el('button',{type:'button',className:'cta',textContent:'Run agent now',disabled:!s.enabled});
   run.onclick=()=>act(()=>api(path+'/run','POST',{}),r=>r.halted?'Run finished: '+(labels[r.halted]||r.halted)+'.':'Run finished with '+r.actions.length+' order'+(r.actions.length===1?'':'s')+'.');
   controls.append(run);
  }
  const reload=el('button',{type:'button',textContent:'Refresh'});reload.onclick=()=>{message.textContent='';void load();};
  controls.append(reload,state,mode);
  const disclosure=el('section',{className:'trading-disclaimer'},el('strong',{textContent:'Risk disclosure'}),el('p',{textContent:data.disclaimer}));
  const approvals=table('Orders awaiting approval',['Symbol','Side','Quantity','Price','Reason','Expires',''],data.pending_approvals.map(o=>{
   const actions=el('span',{className:'trading-actions'});
   if(canManage){
    const approve=el('button',{type:'button',textContent:'Approve'});approve.onclick=()=>act(()=>api('tenants/'+encodeURIComponent(tenant)+'/trading/orders/'+encodeURIComponent(o.id)+'/review','POST',{decision:'approved'}),r=>r.status==='submitted'?'Order sent to broker ('+r.broker_ref+').':'Broker did not accept the order: '+(r.error||r.status));
    const reject=el('button',{type:'button',textContent:'Reject'});reject.onclick=()=>act(()=>api('tenants/'+encodeURIComponent(tenant)+'/trading/orders/'+encodeURIComponent(o.id)+'/review','POST',{decision:'rejected'}),()=>'Order rejected.');
    actions.append(approve,reject);
   }
   return [o.symbol,o.side,qty(o.quantity),money(o.price,c),o.reason.replace(/_/g,' '),time(o.expires_at),actions];}));
  const positions=table('Open positions',['Symbol','Market','Quantity','Entry','Stop-loss','Take-profit','Opened'],data.positions.map(p=>[p.symbol,p.market,qty(p.quantity),money(p.entry_price,c),money(p.stop_price,c),money(p.target_price,c),time(p.opened_at)]));
  const orders=table('Recent orders',['Time','Symbol','Side','Quantity','Price','Mode','Status','Reason'],data.orders.map(o=>{const st=el('span',{className:'run-state',textContent:o.status.replace(/_/g,' ')});st.dataset.status=o.status;return [time(o.created_at),o.symbol,o.side,qty(o.quantity),money(o.price,c),o.mode,st,o.reason.replace(/_/g,' ')+(o.error?' · '+o.error:'')];}));
  const closed=table('Closed trades',['Closed','Symbol','Quantity','Entry','Exit','Result','Exit reason'],data.closed_positions.map(p=>{const v=el('span',{textContent:money(p.realized_pnl,c)});v.dataset.sign=p.realized_pnl<0?'negative':'positive';return [time(p.closed_at),p.symbol,qty(p.quantity),money(p.entry_price,c),money(p.exit_price,c),v,p.exit_reason.replace(/_/g,' ')];}));
  const section=(title,content)=>el('section',{className:'trading-card'},el('h2',{textContent:title}),content);
  const nodes=[el('div',{className:'trading-top'},controls,brokers),metrics,disclosure];
  if(data.pending_approvals.length||s.mode==='live')nodes.push(section('Orders awaiting approval',approvals));
  nodes.push(el('div',{className:'trading-grid'},section('Open positions',positions),section('Closed trades',closed)),section('Recent orders',orders));
  if(canManage){
   nodes.push(settingsForm(data));
   const prices=el('textarea',{rows:4,spellcheck:false,placeholder:'{"NSE:INFY":[1500,1502,1498, …]}'});
   const runPrices=el('button',{type:'button',textContent:'Run with these prices'});
   runPrices.onclick=()=>{let parsed;try{parsed=JSON.parse(prices.value);}catch{message.textContent='Enter prices as JSON: symbol to a list of closes, oldest first.';return;}
    void act(()=>api(path+'/run','POST',{prices:parsed}),r=>'Run finished with '+r.actions.length+' order'+(r.actions.length===1?'':'s')+'.');};
   nodes.push(el('details',{className:'trading-card'},el('summary',{textContent:'Run with your own price data'}),el('p',{textContent:'Supply recent closing prices for symbols in your list, oldest first. The strategy needs at least the slow average length plus one price to open a trade.'}),prices,runPrices));
  }
  body.replaceChildren(...nodes);
  if(message.textContent==='Loading trading agent…')message.textContent='';
 }
 message.textContent='Loading trading agent…';
 void load();
}

function teamPanel(tenant,g,canEdit){
 const path='tenants/'+encodeURIComponent(tenant)+'/members';
 const panel=document.createElement('section');panel.className='agent team-panel';
 const title=document.createElement('h3');title.textContent='Organization team';
 const layout=document.createElement('div');layout.className='access-layout';
 const roster=document.createElement('div');roster.className='access-card access-roster';
 const refresh=document.createElement('button');refresh.type='button';refresh.textContent='Refresh team';
 const message=document.createElement('p');message.setAttribute('role','status');
 const list=document.createElement('ul');list.className='team-list';
 let request=0;
 async function load(){
  if(g!==generation)return;
  const current=++request;
  const latest=()=>g===generation&&current===request;
  refresh.disabled=true;message.textContent='Loading team…';
  list.replaceChildren();
  try{
   const members=await api(path);
   if(!latest())return;
   for(const member of members){
    const item=document.createElement('li');
    const email=document.createElement('span');email.textContent=member.email;
    const role=document.createElement('strong');role.className='access-role';role.dataset.role=member.role;role.textContent=member.role;
    item.append(email,role);
    if(canEdit&&member.role!=='owner'){
     const nextRole=member.role==='admin'?'member':'admin';
     const change=document.createElement('button');
     change.type='button';change.textContent='Change to '+nextRole;
     change.setAttribute('aria-label','Change '+member.email+' to '+nextRole);
     change.onclick=async()=>{
      if(g!==generation||change.disabled)return;
      if(!confirm('Change '+member.email+' to '+nextRole+'?'))return;
      change.disabled=true;
      try{await api(path,'PATCH',{email:member.email,role:nextRole});await load();}
      catch(e){if(g===generation)message.textContent='Role change failed: '+e.message;}
      finally{change.disabled=false;}
     };
     item.append(change);
    }
    list.append(item);
   }
   message.textContent=members.length===1?'1 member':members.length+' members';
  }catch(e){if(latest())message.textContent='Team unavailable: '+e.message;}
  finally{if(latest())refresh.disabled=false;}
 }
 refresh.onclick=load;
 roster.append(title,refresh,message,list);layout.append(roster);panel.append(layout);
 if(canEdit){
  const path='tenants/'+encodeURIComponent(tenant)+'/invitations';
  const heading=document.createElement('h4');heading.textContent='Pending invitations';
  const invitations=document.createElement('section');invitations.className='access-card access-invites';
  const invitationTitle=document.createElement('h3');invitationTitle.textContent='Invite teammates';
  const pending=document.createElement('ul');pending.className='team-list';
  const pendingStatus=document.createElement('p');pendingStatus.setAttribute('role','status');
  const refreshInvites=document.createElement('button');refreshInvites.type='button';
  refreshInvites.textContent='Refresh invitations';
  let invitationRequest=0, issuedEmail;
  async function loadInvitations(){
   if(g!==generation)return;
   const current=++invitationRequest;
   const latest=()=>g===generation&&current===invitationRequest;
   refreshInvites.disabled=true;pendingStatus.textContent='Loading invitations…';
   pending.replaceChildren();
   try{
    const rows=await api(path);
    if(!latest())return;
    pendingStatus.textContent=rows.length?'':'No pending invitations.';
    for(const row of rows){
     const item=document.createElement('li');
     const details=document.createElement('span');
     details.textContent=row.email+' · Expires '+new Date(row.expires_at*1000).toLocaleString();
     const revoke=document.createElement('button');revoke.type='button';revoke.textContent='Revoke';
     revoke.setAttribute('aria-label','Revoke invitation for '+row.email);
     revoke.onclick=async()=>{
      if(g!==generation||revoke.disabled||!confirm('Revoke the invitation for '+row.email+'?'))return;
      revoke.disabled=true;
      try{
       await api(path+'/revoke','POST',{email:row.email});
       if(g!==generation)return;
       if(issuedEmail===row.email){result.hidden=true;code.value='';feedback.textContent='Invitation revoked.';}
       await loadInvitations();
      }catch(e){if(g===generation)pendingStatus.textContent='Revocation failed: '+e.message;}
      finally{revoke.disabled=false;}
     };
     item.append(details,revoke);pending.append(item);
    }
   }catch(e){if(latest())pendingStatus.textContent='Invitations unavailable: '+e.message;}
   finally{if(latest())refreshInvites.disabled=false;}
  }
  refreshInvites.onclick=loadInvitations;
  const invite=document.createElement('form');
  const label=document.createElement('label');label.textContent='Teammate email';
  const input=document.createElement('input');input.type='email';input.required=true;input.maxLength=254;
  const submit=document.createElement('button');submit.textContent='Create invitation';
  const feedback=document.createElement('p');feedback.setAttribute('role','status');
  const result=document.createElement('label');result.textContent='Invitation code';
  const code=document.createElement('input');code.readOnly=true;result.append(code);result.hidden=true;
  label.append(input);invite.append(label,submit,feedback,result);
  invite.onsubmit=async e=>{
   e.preventDefault();
   if(g!==generation||submit.disabled)return;
   submit.disabled=true;result.hidden=true;code.value='';feedback.textContent='';
   try{
    const email=input.value.trim().toLowerCase();
    const invitation=await api(path,'POST',{email});
    if(g===generation){
     issuedEmail=email;
     code.value=invitation.code;result.hidden=false;
     void loadInvitations();
     feedback.textContent='Share this one-time code with the teammate. It expires in 24 hours.';
    }
   }catch(e){if(g===generation)feedback.textContent=e.message;}
   finally{submit.disabled=false;}
  };
  invitations.append(invitationTitle,invite,heading,refreshInvites,pendingStatus,pending);layout.append(invitations);
  const audit=document.createElement('details');audit.className='access-card access-audit';
  const auditTitle=document.createElement('summary');auditTitle.textContent='Team access history';
  const auditStatus=document.createElement('p');auditStatus.setAttribute('role','status');
  const auditList=document.createElement('ul');auditList.className='team-list';
  const auditRefresh=document.createElement('button');auditRefresh.type='button';
  auditRefresh.textContent='Refresh access history';
  async function loadAudit(){
   if(g!==generation||auditRefresh.disabled)return;
   auditRefresh.disabled=true;auditStatus.textContent='Loading access history…';auditList.replaceChildren();
   try{
    const events=await api('tenants/'+encodeURIComponent(tenant)+'/team-audit');
    if(g!==generation)return;
    auditStatus.textContent=events.length?'Latest '+events.length+' events':'No team access changes recorded.';
    const labels={invitation_issued:'Invitation issued',invitation_accepted:'Invitation accepted',invitation_revoked:'Invitation revoked',role_changed:'Role changed'};
    for(const event of events){
     const item=document.createElement('li');
     const roles=event.action==='role_changed'?' ('+event.previous_role+' → '+event.new_role+')':'';
     item.textContent=labels[event.action]+': '+event.target_email+roles+' · By '+event.actor_email+' · '+new Date(event.occurred_at).toLocaleString();
     auditList.append(item);
    }
   }catch(e){if(g===generation)auditStatus.textContent='Access history unavailable: '+e.message;}
   finally{auditRefresh.disabled=false;}
  }
  audit.ontoggle=()=>{if(audit.open)void loadAudit();};
  auditRefresh.onclick=loadAudit;
  audit.append(auditTitle,auditRefresh,auditStatus,auditList);
  layout.append(audit);
  void loadInvitations();
 }
 $('team-content').append(panel);
 void load();
}

function planRevisionEditor(plan,catalogue,supported,g,onSave){
 const editor=document.createElement('details');editor.className='revision-editor';
 const title=document.createElement('summary');title.textContent='Edit as new revision';
 const form=document.createElement('form');
 const rows=document.createElement('div');rows.className='revision-steps';
 const feedback=document.createElement('p');feedback.setAttribute('role','status');
 const steps=plan.steps.map(({agent_id,task})=>({agent_id:String(agent_id),task}));
 const available=catalogue.filter(agent=>supported.has(String(agent.id)));
 const add=document.createElement('button');add.type='button';add.textContent='Add step';
 const save=document.createElement('button');save.textContent='Save for review';
 const note=document.createElement('p');note.textContent='Connect Data Analytics to an earlier column projection, or enter each step’s input directly.';
 function render(){
  rows.replaceChildren();
  add.disabled=steps.length>=20;
  steps.forEach((step,index)=>{
   const row=document.createElement('fieldset');
   const legend=document.createElement('legend');legend.textContent='Step '+(index+1);
   const agentLabel=document.createElement('label');agentLabel.textContent='Agent';
   const select=document.createElement('select');select.required=true;
   select.add(new Option('Select an available agent',''));
   for(const agent of available)select.add(new Option(agent.name,String(agent.id)));
   select.value=supported.has(step.agent_id)?step.agent_id:'';
   select.onchange=()=>{step.agent_id=select.value;render();rows.children[index].querySelector('select').focus();};
   agentLabel.append(select);
   const taskLabel=document.createElement('label');taskLabel.textContent='Task input';
   const task=document.createElement('textarea');task.required=true;task.maxLength=10000;task.rows=3;task.value=step.task;
   task.oninput=()=>{step.task=task.value;};
   taskLabel.append(task);
   const binding=document.createElement('details');binding.className='step-binding';
   const bindingTitle=document.createElement('summary');bindingTitle.textContent='Connect earlier output';
   const sourceLabel=document.createElement('label');sourceLabel.textContent='Source step';
   const source=document.createElement('select');source.add(new Option('Select a projection step',''));
   steps.slice(0,index).forEach((previous,position)=>{
    if(previous.agent_id==='55')source.add(new Option('Step '+(position+1)+' · '+(available.find(agent=>String(agent.id)==='55')?.name||'Column projection'),position));
   });
   const forecasts=step.agent_id==='57';
   binding.hidden=!['56','57'].includes(step.agent_id)||source.options.length<2;
   sourceLabel.append(source);
   const columnLabel=document.createElement('label');columnLabel.textContent='Projected column';
   const column=document.createElement('input');column.type='text';columnLabel.append(column);
   const periodsLabel=document.createElement('label');periodsLabel.textContent='Forecast periods';
   const periods=document.createElement('input');periods.type='number';periods.min='1';periods.max='30';periods.step='1';periods.value='1';
   periodsLabel.append(periods);periodsLabel.hidden=!forecasts;
   if(!binding.hidden){
    try{
     const current=JSON.parse(step.task);
     if(Number.isInteger(current?.from_step)&&typeof current.column==='string'&&
        [...source.options].some(option=>option.value===String(current.from_step))){
      source.value=String(current.from_step);
      column.value=current.column;
      if(forecasts&&Number.isInteger(current.periods))periods.value=String(current.periods);
     }
    }catch{ /* Raw task inputs are retained in the editor. */ }
   }
   const connect=document.createElement('button');connect.type='button';connect.textContent='Use column output';
   connect.onclick=()=>{
    if(source.value===''||!column.value.trim()){feedback.textContent='Select a source step and enter its column name.';return;}
    const input={from_step:Number(source.value),column:column.value.trim()};
    if(forecasts){
     const count=periods.valueAsNumber;
     if(!Number.isInteger(count)||count<1||count>30){feedback.textContent='Enter 1 to 30 forecast periods.';return;}
     input.periods=count;
    }
    task.value=step.task=JSON.stringify(input);
    feedback.textContent='Connected to step '+(Number(source.value)+1)+'. The connection follows the source when steps move.';
   };
   binding.append(bindingTitle,sourceLabel,columnLabel,periodsLabel,connect);
   const controls=document.createElement('div');controls.className='task-actions';
   for(const [label,disabled,action] of [
    ['Move up',index===0,()=>steps.splice(index-1,0,steps.splice(index,1)[0])],
    ['Move down',index===steps.length-1,()=>steps.splice(index+1,0,steps.splice(index,1)[0])],
    ['Remove step',steps.length===1,()=>steps.splice(index,1)],
   ]){
    const button=document.createElement('button');button.type='button';button.textContent=label;button.disabled=disabled;
    button.onclick=()=>{
     const previousOrder=[...steps];
     action();
     const connections=[];
     for(const target of steps){
      if(!['56','57'].includes(target.agent_id))continue;
      try{
       const input=JSON.parse(target.task);
       if(!Number.isInteger(input?.from_step))continue;
       const sourceIndex=steps.indexOf(previousOrder[input.from_step]);
       if(sourceIndex<0||sourceIndex>=steps.indexOf(target)){
        steps.splice(0,steps.length,...previousOrder);
        feedback.textContent='Clear the connection before removing or moving its source after the dependent step.';
        return;
       }
       connections.push([target,{...input,from_step:sourceIndex}]);
      }catch{continue;}
     }
     for(const [target,input] of connections)target.task=JSON.stringify(input);
     render();rows.children[Math.min(index,steps.length-1)].querySelector('select').focus();
    };
    controls.append(button);
   }
   row.append(legend,agentLabel,taskLabel,binding,controls);rows.append(row);
  });
 }
 add.onclick=()=>{steps.push({agent_id:'',task:''});render();rows.lastElementChild.querySelector('select').focus();};
 form.onsubmit=async event=>{
  event.preventDefault();
  if(g!==generation||save.disabled)return;
  save.disabled=true;feedback.textContent='Saving revision…';
  try{await onSave(steps);}
  catch(error){if(g===generation)feedback.textContent=error.message;}
  finally{save.disabled=false;}
 };
 render();
 form.append(note,rows,add,save,feedback);editor.append(title,form);
 return editor;
}

async function showJobs(tenant,g,updateOverview,schedules,applications,canManage){
 const list=document.createElement('div');list.className='cards task-drafts';
 $('jobs').append(list);
 const jobs=await api('tenants/'+encodeURIComponent(tenant)+'/jobs');
 if(g!==generation)return;
 if(!jobs.length){
  const empty=document.createElement('p');empty.textContent='No task drafts yet.';list.append(empty);
  return;
 }
 const [catalogue,capabilities]=await Promise.all([api('agents'),api('agents/capabilities')]).catch(()=>[[],{supported:[]}]);
 if(g!==generation)return;
 const supported=new Set(capabilities.supported);
 const agentNames=new Map(catalogue.map(agent=>[String(agent.id),agent.name]));
 for(const job of jobs){
 const el=document.createElement('article');el.className='agent task-card';el.dataset.jobId=job.id;
 const description=document.createElement('p');description.textContent=job.description;
 const badge=document.createElement('small');badge.className='task-state';badge.textContent=job.status;
 const controls=document.createElement('div');controls.className='task-actions';
 const picker=document.createElement('label');picker.textContent='Planning mode';
 const selection=document.createElement('select');
 selection.add(new Option('AI planner',''));
 for(const agent of catalogue){
  if(supported.has(String(agent.id)))selection.add(new Option(agent.name,String(agent.id)));
 }
 selection.value=draftAgents.get(job.id)||'';
 if(selection.selectedIndex<0)selection.value='';
 picker.append(selection);
 const feedback=document.createElement('p');feedback.className='task-feedback';feedback.setAttribute('role','status');
 el.append(badge,description,picker);
 for(const [label,action] of [['Generate plan',async()=>{
  const body=selection.value?{agent_id:selection.value}:undefined;
  await api('tenants/'+encodeURIComponent(tenant)+'/jobs/'+encodeURIComponent(job.id)+'/plans','POST',body);
  void updateOverview();await showPlans(true);
 }],['View plans',()=>showPlans(true)]]){
 const b=document.createElement('button');b.textContent=label;b.type='button';
 if(label==='View plans')b.dataset.viewPlans='';
 b.addEventListener('click',async()=>{
  b.disabled=true;feedback.textContent=label==='Generate plan'?'Preparing plan…':'Loading plans…';
  try{await action();feedback.textContent='';}catch(e){if(g===generation)feedback.textContent=e.message;}finally{b.disabled=false;}
 });controls.append(b);}
 const output=document.createElement('div');output.className='plan-results';output.tabIndex=-1;
 async function showPlans(focus=false){
 const plans=await api('tenants/'+encodeURIComponent(tenant)+'/jobs/'+encodeURIComponent(job.id)+'/plans');
 if(g!==generation)return;
 output.replaceChildren();
 for(const p of plans){
 const section=document.createElement('details');section.className='plan-detail';section.dataset.planId=p.id;section.open=true;
 const heading=document.createElement('summary');heading.textContent='Plan: '+p.status.replaceAll('_',' ');
 section.append(heading);
 const list=document.createElement('ol');list.className='plan-flow';list.setAttribute('aria-label','Planned execution steps');
 if(p.steps.length>1){list.dataset.layout='canvas';list.tabIndex=0;}
 for(const [index,step] of p.steps.entries()){
  const item=document.createElement('li');
  const number=document.createElement('span');number.className='plan-flow-position';number.textContent=index+1;number.setAttribute('aria-hidden','true');
  const content=document.createElement('div');content.className='plan-flow-content';
  const name=document.createElement('strong');name.textContent=agentNames.get(String(step.agent_id))||'Agent '+step.agent_id;
  const task=document.createElement('p');task.textContent=step.task;
  if(['56','57'].includes(String(step.agent_id))){
   let input;
   try{input=JSON.parse(step.task);}catch{}
   const source=input?.from_step;
   if(Number.isInteger(source)&&source>=0&&source<index&&
      String(p.steps[source].agent_id)==='55'&&typeof input.column==='string'){
    task.className='plan-connected-input';
    task.textContent='Input from step '+(source+1)+' · Column: '+input.column+
      (String(step.agent_id)==='57'?' · Forecast periods: '+input.periods:'');
   }
  }
  content.append(name,task);item.append(number,content);list.append(item);
 }
 section.append(list);
 const exportPlan=document.createElement('button');exportPlan.type='button';exportPlan.textContent='Download plan JSON';
 exportPlan.onclick=()=>downloadFile('plan-'+p.id+'.json',JSON.stringify(p,null,2),'application/json');
 section.append(exportPlan);
 if(p.status==='requires_review'&&canManage&&supported.size){
  section.append(planRevisionEditor(p,catalogue,supported,g,async steps=>{
   await api('tenants/'+encodeURIComponent(tenant)+'/plans/'+encodeURIComponent(p.id)+'/revisions','POST',{steps});
   if(g!==generation)return;
   feedback.textContent='Revision saved for review.';
   void updateOverview();await showPlans(true);
  }));
 }
 if(p.status==='requires_review'&&canManage){for(const decision of ['approved','rejected']){const b=document.createElement('button');b.type='button';b.textContent=decision==='approved'?'Approve':'Reject';b.addEventListener('click',async()=>{b.disabled=true;try{await api('tenants/'+encodeURIComponent(tenant)+'/plans/'+encodeURIComponent(p.id)+'/review','POST',{decision});await showPlans();}catch(e){if(g===generation)status.textContent=e.message;}finally{b.disabled=false;}});section.append(b);}}if(p.status==='approved'&&canManage){const b=document.createElement('button');b.textContent='Queue execution';b.type='button';b.onclick=async()=>{try{await api('tenants/'+encodeURIComponent(tenant)+'/plans/'+encodeURIComponent(p.id)+'/execute','POST');if(g===generation)status.textContent='Execution queued';void updateOverview();}catch(e){if(g===generation)status.textContent=e.message;}};section.append(b);section.append(schedules.form(p.id),applications.generateButton(p.id));}output.append(section);}
 if(!plans.length)output.textContent='No plans generated. Select a planning mode and generate a plan.';
 if(focus)output.focus();
 }
 el.append(controls,feedback,output);list.append(el);}
 if(!jobs.length)list.textContent='No task drafts yet.';
}

// Preview supports inert HTML and native controls. Generated code never runs here.
const previewElements=new Set('article aside b blockquote br button caption code dd details div dl dt em fieldset figcaption figure footer h1 h2 h3 h4 h5 h6 header hr i input label legend li main nav ol option p pre section select small span strong summary table tbody td textarea th thead tr ul'.split(' '));
const previewDiscard=new Set(['script','style','iframe','object','embed','template','svg','math','noscript','title']);
function staticApplicationPreview(source){
 const input=document.createElement('template');
 input.innerHTML=source;
 const result=document.createElement('template');
 function append(nodes,parent,depth){
  if(depth>64)return;
  for(const node of nodes){
   if(node.nodeType===Node.TEXT_NODE){parent.append(document.createTextNode(node.textContent));continue;}
   if(node.nodeType!==Node.ELEMENT_NODE||previewDiscard.has(node.localName))continue;
   if(!previewElements.has(node.localName)){append(node.childNodes,parent,depth+1);continue;}
   const element=document.createElement(node.localName);
   for(const attribute of ['id','for','placeholder','aria-label']){
    if(node.hasAttribute(attribute))element.setAttribute(attribute,node.getAttribute(attribute));
   }
   if(node.localName==='input'){
    const type=node.type;
    element.type=['text','email','number','checkbox','radio','date','search'].includes(type)?type:'text';
    for(const attribute of ['value','name','checked']){
     if(node.hasAttribute(attribute))element.setAttribute(attribute,node.getAttribute(attribute));
    }
   }
   if(node.localName==='option'){
    for(const attribute of ['value','selected']){
     if(node.hasAttribute(attribute))element.setAttribute(attribute,node.getAttribute(attribute));
    }
   }
   if(node.localName==='button')element.type='button';
   append(node.childNodes,element,depth+1);
   parent.append(element);
  }
 }
 append(input.content.childNodes,result.content,0);
 return '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'+
  '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; base-uri \'none\'; form-action \'none\'">'+result.innerHTML+'</html>';
}

function applicationPanel(tenant,g,updateOverview,canManage){
 const base='tenants/'+encodeURIComponent(tenant);
 const path=base+'/artifacts';
 const active=()=>g===generation;
 const panel=document.createElement('section');panel.className='agent application-panel';
 const title=document.createElement('h3');title.textContent='Generated applications';
 const intro=document.createElement('p');intro.textContent='Source bundles stored for this organization.';
 const refresh=document.createElement('button');refresh.type='button';refresh.textContent='Refresh applications';
 const message=document.createElement('p');message.setAttribute('role','status');
 const list=document.createElement('div');list.className='application-list';
 const activity=document.getElementById('factory-activity-results');
 const activityStatus=document.getElementById('factory-activity-status');
 const activityFilter=$('factory-activity-filter');
 activityFilter.value='';
 activityFilter.onchange=()=>{if(active()&&listedBundles)renderActivity(listedBundles);};
 const spotlightState=$('factory-spotlight-state');
 const spotlightBundle=$('factory-spotlight-bundle');
 const spotlightDetail=$('factory-spotlight-detail');
 const spotlightInspect=$('factory-spotlight-inspect');
 const spotlightStages=$('factory-spotlight-stages');
 const spotlightValidation=$('factory-spotlight-validation');
 const validationLabels={static_passed:'Passed',validation_failed:'Failed'};
 let listedBundles;
 let selectedBundle;
 let pendingGenerations=0;
 function showSpotlight(){
  const bundle=listedBundles?.find(row=>row.id===selectedBundle)??listedBundles?.[0];
  const generating=pendingGenerations>0;
  const validation=bundle?.validation_status;
  spotlightState.dataset.state=generating?'generating':validation??'awaiting';
  spotlightState.textContent=generating?'Generating source':bundle?validationLabels[validation]??'Awaiting validation':
   listedBundles===null?'Unavailable':listedBundles?'No bundles':'Loading';
  spotlightBundle.textContent=generating?'Application source generation':bundle?'Source bundle '+bundle.id.slice(0,8):'Source bundles';
  spotlightDetail.textContent=generating?'The workspace is waiting for the generation request to finish.':
   bundle?.validated_at?'Last static check · '+bundle.validated_at+' UTC':bundle?'Source is saved and awaiting a static check.':
   listedBundles===null?'Refresh applications to retry.':listedBundles?'Generate source from an approved plan.':'';
  spotlightStages.hidden=generating||!bundle;
  spotlightValidation.dataset.state=validation??'awaiting';
  spotlightValidation.textContent=validation==='static_passed'?'Static validation passed':
   validation==='validation_failed'?'Static validation failed':'Awaiting static validation';
  spotlightInspect.hidden=generating||!bundle;
  spotlightInspect.onclick=()=>{if(bundle)inspectBundle(bundle.id);};
 }
 const counters=['bundle','passed','failed','awaiting'].map(key=>document.getElementById('factory-'+key+'-count'));
 function setCounts(values){counters.forEach((counter,index)=>{counter.textContent=values?.[index]??'—';});}
 function showActivity(rows){
  listedBundles=rows;
  showSpotlight();
  setCounts(undefined);
  activityFilter.disabled=!rows?.length;
  if(!rows){
   activity.replaceChildren();
   activityStatus.textContent='Loading source bundle activity…';
   return;
  }
  const passed=rows.filter(row=>row.validation_status==='static_passed').length;
  const failed=rows.filter(row=>row.validation_status==='validation_failed').length;
  setCounts([rows.length,passed,failed,rows.length-passed-failed]);
  renderActivity(rows);
 }
 function renderActivity(rows){
  activity.replaceChildren();
  const filter=activityFilter.value;
  const matches=filter?rows.filter(row=>(row.validation_status??'awaiting')===filter):rows;
  activityStatus.textContent=!rows.length?'No source bundle activity yet.':
   !matches.length?'No bundles match this validation state.':'';
  if(!matches.length)return;
  const table=document.createElement('table');table.setAttribute('aria-label','Source bundle activity');
  const head=table.createTHead().insertRow();
  for(const label of ['Bundle','Static validation','Last checked','Source']){
   const cell=document.createElement('th');cell.scope='col';cell.textContent=label;head.append(cell);
  }
  const body=table.createTBody();
  for(const bundle of matches.slice(0,5)){
   const row=body.insertRow();
   const id=row.insertCell();id.textContent=bundle.id.slice(0,8);id.title=bundle.id;
   const state=row.insertCell();
   const badge=document.createElement('span');badge.className='factory-validation';
   badge.dataset.state=bundle.validation_status??'awaiting';
   badge.textContent=validationLabels[bundle.validation_status]??'Awaiting validation';
   state.append(badge);
   row.insertCell().textContent=bundle.validated_at?bundle.validated_at+' UTC':'—';
   const inspect=document.createElement('button');inspect.type='button';inspect.textContent='Inspect source';
   inspect.setAttribute('aria-label','Inspect source bundle '+bundle.id);
   inspect.onclick=()=>inspectBundle(bundle.id);
   row.insertCell().append(inspect);
  }
  activity.append(table);
 }
 function inspectBundle(id){
  const bundle=list.querySelector('[data-artifact-id="'+CSS.escape(id)+'"]');
  if(!bundle)return false;
  selectedBundle=id;
  showSpotlight();
  const review=bundle.querySelector('button');
  review.scrollIntoView({block:'nearest'});
  review.focus({preventScroll:true});
  review.click();
  return true;
 }
 showActivity(undefined);
 let request=0;
 async function load(){
  if(!active())return;
  const current=++request;
  const latest=()=>active()&&current===request;
  refresh.disabled=true;message.textContent='Loading applications…';
  showActivity(undefined);
  try{
   const rows=await api(path);
   if(!latest())return;
   list.replaceChildren(...rows.map(applicationCard));
   showActivity(rows);
   message.textContent=rows.length?'':'No generated applications yet.';
  }catch(e){if(latest()){
   listedBundles=null;
   showSpotlight();
   activityStatus.textContent='Source bundle activity unavailable.';
   message.textContent='Applications unavailable: '+e.message;
  }}
  finally{if(latest())refresh.disabled=false;}
 }
 function staticValidationButton(row){
  const button=document.createElement('button');
  button.type='button';button.textContent='Run static checks';
  button.onclick=async()=>{
   if(!active()||button.disabled)return;
   button.disabled=true;
   try{
    const result=await api(path+'/'+encodeURIComponent(row.id)+'/validations','POST');
    if(!active())return;
    selectedBundle=row.id;
    await load();
    if(!active())return;
    inspectBundle(row.id);
    message.textContent=result.status==='static_passed'?'Static checks passed.':'Static checks found invalid source structure.';
   }catch(e){if(active())message.textContent='Static checks unavailable: '+e.message;}
   finally{button.disabled=false;}
  };
  return button;
 }
 function activatePreviewButton(row){
  const button=document.createElement('button');
  button.type='button';button.textContent='Set as active static preview';
  button.onclick=async()=>{
   if(!active()||button.disabled)return;
   button.disabled=true;
   try{
    const target=base+'/plans/'+encodeURIComponent(row.plan_id)+'/artifacts/'+encodeURIComponent(row.id)+'/active-preview';
    await api(target,'PUT');
    if(!active())return;
    selectedBundle=row.id;
    await load();
    if(active())inspectBundle(row.id);
   }catch(e){if(active())message.textContent='Preview selection unavailable: '+e.message;}
   finally{button.disabled=false;}
  };
  return button;
 }
 function restoreButton(row){
  const button=document.createElement('button');
  button.type='button';button.textContent='Restore as new version';
  button.onclick=async()=>{
   if(!active()||button.disabled||!confirm('Restore these source files as a new version?'))return;
   button.disabled=true;pendingGenerations++;showSpotlight();
   message.textContent='Restoring source version…';
   try{
    const target=base+'/plans/'+encodeURIComponent(row.plan_id)+'/artifacts/'+encodeURIComponent(row.id)+'/restore';
    const result=await api(target,'POST');
    if(!active())return;
    selectedBundle=result.id;
    void updateOverview();
    await load();
    if(active()&&!inspectBundle(result.id))message.textContent='Version restored. Refresh applications to find '+result.id+'.';
   }catch(e){if(active())message.textContent='Source restore unavailable: '+e.message;}
   finally{pendingGenerations--;if(active())showSpotlight();button.disabled=false;}
  };
  return button;
 }
 function revisionForm(row){
  const form=document.createElement('form');form.className='bundle-revision';
  const label=document.createElement('label');label.textContent='Describe a source change';
  const input=document.createElement('textarea');input.required=true;input.maxLength=2000;input.rows=3;
  label.append(input);
  const submit=document.createElement('button');submit.type='submit';submit.textContent='Generate revised source';
  const feedback=document.createElement('p');feedback.setAttribute('role','status');
  form.append(label,submit,feedback);
  form.onsubmit=async event=>{
   event.preventDefault();
   if(!active()||submit.disabled)return;
   const change=input.value.trim();
   if(!change){feedback.textContent='Describe a change before generating.';return;}
   submit.disabled=true;input.readOnly=true;pendingGenerations++;showSpotlight();
   feedback.textContent='Generating source revision…';
   try{
    const target=base+'/plans/'+encodeURIComponent(row.plan_id)+'/artifacts/'+encodeURIComponent(row.id)+'/revisions';
    const result=await api(target,'POST',{change_request:change});
    if(!active())return;
    selectedBundle=result.id;
    void updateOverview();
    await load();
    if(active()&&!inspectBundle(result.id))message.textContent='Revision saved. Refresh applications to find '+result.id+'.';
   }catch(e){if(active())feedback.textContent='Source revision unavailable: '+e.message;}
   finally{pendingGenerations--;if(active())showSpotlight();submit.disabled=false;input.readOnly=false;}
  };
  return form;
 }
 function compareSource(row,files){
  const alternatives=(listedBundles??[]).filter(bundle=>bundle.plan_id===row.plan_id&&bundle.id!==row.id);
  if(!alternatives.length)return null;

  const section=document.createElement('section');section.className='bundle-comparison';
  const heading=document.createElement('h5');heading.textContent='Compare source versions';
  const label=document.createElement('label');label.textContent='Compare with bundle';
  const selection=document.createElement('select');
  for(const bundle of alternatives){
   const option=document.createElement('option');option.value=bundle.id;option.textContent=bundle.id;
   selection.append(option);
  }
  label.append(selection);
  const compare=document.createElement('button');compare.type='button';compare.textContent='Compare files';
  const summary=document.createElement('p');summary.setAttribute('role','status');
  const results=document.createElement('ul');results.className='bundle-change-list';results.setAttribute('aria-label','Source file changes');
  compare.onclick=async()=>{
   if(!active())return;
   const baseline=selection.value;
   compare.disabled=true;selection.disabled=true;
   results.replaceChildren();summary.textContent='Comparing source files…';
   try{
    const bundle=await api(path+'/'+encodeURIComponent(baseline));
    if(!active()||!section.isConnected)return;
    const previous=JSON.parse(bundle.files);
    const changes=[];
    for(const filename of [...new Set([...Object.keys(previous),...Object.keys(files)])].sort()){
     const before=Object.hasOwn(previous,filename);
     const after=Object.hasOwn(files,filename);
     const change=before?(after?(previous[filename]===files[filename]?'':'Modified'):'Removed'):'Added';
     if(change)changes.push([filename,change]);
    }
    summary.textContent=changes.length?changes.length+' changed files compared with '+baseline+'.':'The source files are identical.';
    for(const [filename,change] of changes){
     const entry=document.createElement('li');
     const name=document.createElement('code');name.textContent=filename;
     const state=document.createElement('strong');state.textContent=change;state.dataset.change=change.toLowerCase();
     entry.append(name,state);results.append(entry);
    }
   }catch(e){if(active()&&section.isConnected)summary.textContent='Comparison unavailable: '+e.message;}
   finally{compare.disabled=false;selection.disabled=false;}
  };
  selection.onchange=()=>{results.replaceChildren();summary.textContent='';};
  const controls=document.createElement('div');controls.className='bundle-comparison-controls';
  controls.append(label,compare);
  section.append(heading,controls,summary,results);
  return section;
 }
 function applicationCard(row){
  const item=document.createElement('article');item.className='application-item';item.dataset.artifactId=row.id;
  const name=document.createElement('h4');name.textContent='Source bundle '+row.id;
  const plan=document.createElement('p');plan.className='bundle-plan';plan.textContent='Plan '+row.plan_id;
  const review=document.createElement('button');review.type='button';review.textContent='Inspect bundle';
  const output=document.createElement('div');output.setAttribute('aria-live','polite');
  const openPreview=document.createElement('button');
  openPreview.type='button';openPreview.textContent='Open active preview';
  async function inspect(startPreview=false){
   if(!active()||review.disabled)return;
   review.disabled=true;openPreview.disabled=true;output.textContent='Loading source and checks…';
   const artifact=path+'/'+encodeURIComponent(row.id);
   try{
    const [bundle,reports]=await Promise.all([api(artifact),api(artifact+'/validations')]);
    if(!active()||!item.isConnected)return;
    const files=JSON.parse(bundle.files);
    const evidence=document.createElement('p');evidence.textContent='SHA-256 '+bundle.digest;
    const checks=document.createElement('p');
    checks.textContent=reports.length?'Recorded static checks':'No static checks recorded.';
    const stored=document.createElement('p');stored.textContent='Saved in this organization’s Application Factory.';
    output.replaceChildren(stored,evidence);
    if(bundle.base_id){
     const origin=document.createElement('p');origin.textContent='Revised from '+bundle.base_id;
     const change=document.createElement('p');change.textContent=bundle.change_request;
     output.append(origin,change);
    }
    output.append(checks);
    for(const report of reports){
     const line=document.createElement('p');
     line.textContent=(report.status==='static_passed'?'Static structure passed':'Static validation failed')+' · '+report.created_at;
     output.append(line);
     if(report.issues?.length){
      const issues=document.createElement('ul');issues.setAttribute('aria-label','Static check findings');
      for(const issue of report.issues){
       const entry=document.createElement('li');
       const location=issue.line?' (line '+issue.line+', column '+issue.column+')':'';
       entry.textContent=issue.file+location+' · '+issue.message;
       issues.append(entry);
      }
      output.append(issues);
     }
    }
    if(typeof files['index.html']==='string'){
     const preview=document.createElement('details');preview.className='bundle-preview';
     const heading=document.createElement('summary');heading.textContent='Open static application preview';
     const explanation=document.createElement('p');
     explanation.textContent='Inspect the HTML layout and try native controls. Scripts, submissions, and network access are disabled.';
     const toolbar=document.createElement('div');toolbar.className='preview-toolbar';
     const viewportLabel=document.createElement('label');viewportLabel.textContent='Preview width';
     const viewport=document.createElement('select');
     for(const [value,label] of [['available','Available width'],['mobile','Mobile · up to 360 px'],['tablet','Tablet · up to 768 px']]){
      const option=document.createElement('option');option.value=value;option.textContent=label;viewport.append(option);
     }
     viewportLabel.append(viewport);
     const reset=document.createElement('button');reset.type='button';reset.textContent='Reset preview';
     const stage=document.createElement('div');stage.className='preview-stage';
     const frame=document.createElement('iframe');frame.title='Static application preview';
     frame.setAttribute('sandbox','');
     const loadPreview=()=>{frame.srcdoc=staticApplicationPreview(files['index.html']);};
     reset.onclick=loadPreview;
     viewport.onchange=()=>{stage.dataset.viewport=viewport.value;};
     toolbar.append(viewportLabel,reset);
     preview.append(heading,explanation,toolbar,stage);
     preview.addEventListener('toggle',()=>{
      if(preview.open){
       loadPreview();
       stage.append(frame);
      }else frame.remove();
     });
     output.append(preview);
     if(startPreview){
      preview.open=true;
      heading.focus();
     }
    }else if(startPreview){
     const unavailable=document.createElement('p');unavailable.textContent='This source bundle has no HTML preview.';
     output.append(unavailable);
    }
    const sourceFiles=document.createElement('section');sourceFiles.className='bundle-files';
   const sourceTitle=document.createElement('h5');sourceTitle.textContent='Source files';
   const sourceHeader=document.createElement('div');sourceHeader.className='bundle-source-header';
   const archiveButton=document.createElement('button');archiveButton.type='button';archiveButton.textContent='Download source ZIP';
   const archiveStatus=document.createElement('p');archiveStatus.setAttribute('role','status');
   archiveButton.onclick=async()=>{
    if(!active()||!archiveButton.isConnected)return;
    archiveButton.disabled=true;archiveStatus.textContent='Preparing source ZIP…';
    try{
     const response=await apiResponse(artifact+'/archive');
     const zip=await response.blob();
     if(!active()||!archiveButton.isConnected)return;
     downloadFile('aadhi-source-'+row.id+'.zip',zip,'application/zip');
     archiveStatus.textContent='Source ZIP downloaded.';
    }catch(e){if(active()&&archiveButton.isConnected)archiveStatus.textContent='Source ZIP unavailable: '+e.message;}
    finally{archiveButton.disabled=false;}
   };
   sourceHeader.append(sourceTitle,archiveButton);
   sourceFiles.append(sourceHeader,archiveStatus);
   const folders=new Map([['',sourceFiles]]);
   for(const [filename,source] of Object.entries(files).sort(([left],[right])=>left.localeCompare(right))){
    const segments=filename.split('/');
    const basename=segments.pop();
    let folderPath='';
    let parent=sourceFiles;
    for(const segment of segments){
     folderPath+=segment+'/';
     if(!folders.has(folderPath)){
      const folder=document.createElement('details');folder.className='bundle-folder';
      const folderLabel=document.createElement('summary');folderLabel.textContent=segment+'/';
      const children=document.createElement('div');children.className='bundle-folder-children';
      folder.append(folderLabel,children);parent.append(folder);folders.set(folderPath,children);
     }
     parent=folders.get(folderPath);
    }
    const file=document.createElement('details');file.className='bundle-file';
    const label=document.createElement('summary');label.textContent=basename;label.title=filename;
    const location=document.createElement('p');location.className='bundle-plan';location.textContent=filename;
    const content=document.createElement('pre');content.textContent=source;
    const download=document.createElement('button');download.type='button';download.textContent='Download file';
    download.onclick=()=>downloadFile(basename,source,'application/octet-stream');
    file.append(label,location,download,content);parent.append(file);
   }
    const comparison=compareSource(row,files);
    if(comparison)output.append(comparison);
    output.append(sourceFiles);
    if(canManage){
     if(row.validation_status==='static_passed'&&!row.active_preview)output.append(activatePreviewButton(row));
     output.append(staticValidationButton(row),restoreButton(row),revisionForm(row));
    }
   }catch(e){if(active())output.textContent='Bundle unavailable: '+e.message;}
   finally{review.disabled=false;openPreview.disabled=false;}
  }
  review.onclick=()=>inspect();
  openPreview.onclick=()=>{
   selectedBundle=row.id;
   showSpotlight();
   void inspect(true);
  };
  item.append(name,plan);
  if(row.active_preview){
   const activeLabel=document.createElement('p');activeLabel.textContent='Active static preview';
   item.append(activeLabel);
  }
  item.append(review);
  if(row.active_preview&&row.validation_status==='static_passed')item.append(openPreview);
  item.append(output);
  return item;
 }
 function generateButton(planId){
  const button=document.createElement('button');button.type='button';button.textContent='Generate application source';
  const feedback=document.createElement('p');feedback.setAttribute('role','status');
  const control=document.createElement('div');
  button.onclick=async()=>{
   if(!active())return;
   button.disabled=true;feedback.textContent='Generating application source…';
   pendingGenerations++;
   showSpotlight();
   try{
    const result=await api(base+'/plans/'+encodeURIComponent(planId)+'/artifacts','POST');
    if(active()){
     feedback.textContent='Source bundle generated: '+result.id;
      void updateOverview();await load();
     if(!active())return;
     navigate('/applications');
     if(!inspectBundle(result.id))message.textContent='Source saved. Refresh applications to locate bundle '+result.id+'.';
    }
   }catch(e){if(active())feedback.textContent='Source generation failed: '+e.message;}
   finally{
    pendingGenerations--;
    if(active())showSpotlight();
    button.disabled=false;
   }
  };
  control.append(button,feedback);
  return control;
 }
 refresh.onclick=load;
 panel.append(title,intro,refresh,message,list);$('application-content').append(panel);
 void load();
 return {generateButton};
}

async function monitorPanel(tenant,g,updateOverview,canManage){
 const base='tenants/'+encodeURIComponent(tenant);
 const panel=document.createElement('section');panel.className='agent run-panel';
 const title=document.createElement('h3');title.textContent='Execution monitoring';
 const controls=document.createElement('div');controls.className='run-controls';
 const queryLabel=document.createElement('label');queryLabel.className='run-search';queryLabel.textContent='Find a run';
 const query=document.createElement('input');query.type='search';query.maxLength=120;
 query.placeholder='Enter a run or plan ID';queryLabel.append(query);
 let loadedRows=null;
 const filterLabel=document.createElement('label');filterLabel.textContent='Run status';
 const filter=document.createElement('select');filter.className='run-status';
 for(const [value,label] of [['','All statuses'],['queued','Queued'],['running','Running'],['succeeded','Succeeded'],['failed','Failed'],['cancelled','Cancelled']]){
  const option=document.createElement('option');option.value=value;option.textContent=label;filter.append(option);
 }
 filterLabel.append(filter);
 const results=document.createElement('div');results.className='run-results';
 const runMessage=document.createElement('p');runMessage.className='run-message';runMessage.setAttribute('role','status');
 let request=0;
 function button(label,action){
  const control=document.createElement('button');
  control.type='button';control.textContent=label;
  control.onclick=async()=>{
   if(g!==generation)return;
   control.disabled=true;
   try{await action();}catch(e){if(g===generation)status.textContent=e.message;}
   finally{control.disabled=false;}
  };
  return control;
 }
 async function runs(){
  const current=++request;
  const active=()=>g===generation&&current===request;
  loadedRows=null;
  runMessage.textContent='Loading runs…';
  results.setAttribute('aria-busy','true');
  try{
   const rows=await api(base+'/runs'+(filter.value?'?status='+encodeURIComponent(filter.value):''));
   if(!active())return;
   loadedRows=rows;
   renderRuns();
  }catch(e){
   if(active()){results.replaceChildren();runMessage.textContent='Runs unavailable: '+e.message;}
  }finally{if(active())results.removeAttribute('aria-busy');}
 }
 function renderRuns(){
  if(g!==generation||!loadedRows)return;
  const term=query.value.trim().toLowerCase();
  const rows=term?loadedRows.filter(run=>[run.id,run.plan_id].some(id=>id.toLowerCase().includes(term))):loadedRows;
  results.replaceChildren();
  runMessage.textContent=rows.length?'Showing '+rows.length+(rows.length===1?' run':' runs'):
   term?'No loaded runs match this search.':filter.value?'No '+filter.value+' runs.':'No execution runs yet.';
  for(const row of rows){
    const item=document.createElement('article');item.className='run-card';
    const header=document.createElement('div');header.className='run-card-header';
    const id=document.createElement('h4');id.textContent=row.id;
    const badge=document.createElement('span');badge.className='run-state';badge.dataset.status=row.status;badge.textContent=row.status;
    const progress=document.createElement('p');progress.textContent='Completed steps: '+row.step;
    const summary=document.createElement('div');summary.className='run-card-identity';
    const plan=document.createElement('p');plan.className='run-plan-id';plan.textContent='Plan '+row.plan_id;
    summary.append(id,plan);header.append(summary,badge);
    progress.className='run-progress';
    item.append(header,progress);
    if(row.error){
     const error=document.createElement('p');error.textContent=row.error;item.append(error);
    }
    if(row.step>0){
     const output=document.createElement('details');output.className='run-output';
     const label=document.createElement('summary');label.textContent='View step results';
     output.append(label);
     output.addEventListener('toggle',()=>{
      if(!output.open||output.childElementCount>1)return;
      try{
       const steps=JSON.parse(row.results);
       if(!Array.isArray(steps)||!steps.length)throw Error('Missing results');
       const evidence=button('Download run evidence',()=>{
        const payload={run_id:row.id,plan_id:row.plan_id,status:row.status,completed_steps:row.step,results:steps};
        downloadFile('run-'+row.id+'.json',JSON.stringify(payload,null,2),'application/json');
       });
       output.append(evidence);
       for(const [index,step] of steps.entries()){
        const heading=document.createElement('h4');heading.textContent='Step '+(index+1);
        const content=document.createElement('pre');content.textContent=JSON.stringify(step,null,2);
        output.append(heading,content);
       }
      }catch{
       const notice=document.createElement('p');notice.textContent='Stored results are unavailable.';
       output.append(notice);
      }
     });
     item.append(output);
    }
    if(canManage&&['queued','running'].includes(row.status)){
     item.append(button('Cancel run',()=>change(base+'/runs/'+encodeURIComponent(row.id)+'/cancel')));
    }
    results.append(item);
  }
 }
 async function change(path){
  await api(path,'POST');
  void updateOverview();
  await runs();
 }
 filter.onchange=runs;
 query.oninput=renderRuns;
 controls.append(queryLabel,filterLabel,button('Refresh runs',runs));
 if(canManage)controls.append(
  button('Emergency stop',async()=>{
   if(confirm('Cancel active runs and stop new execution for this organization?')){
    await change(base+'/control/stop');
   }
  }),
  button('Resume automation',()=>change(base+'/control/resume'))
 );
 panel.append(title,controls,runMessage,results);$('run-content').append(panel);
 refreshMonitor=()=>{if(g===generation)return runs();};
 await runs();
}

function controlPanel(tenant,g){
 const panel=document.createElement('section');panel.className='agent control-panel';
 const heading=document.createElement('h3');heading.textContent='Customer Control Tower';
 const masthead=document.createElement('div');masthead.className='tower-header';
 const intro=document.createElement('div');
 const description=document.createElement('p');description.textContent='Monitor organization runs, approvals, schedules and AI usage.';
 intro.append(heading,description);
 const output=document.createElement('div');output.className='tower-overview';
 const live=document.createElement('p');live.className='tower-live';live.setAttribute('role','status');
 const refreshButton=document.createElement('button');refreshButton.type='button';refreshButton.className='control-refresh';refreshButton.textContent='Refresh overview';
 let request=0;
 async function load(){
  if(g!==generation)return;
  const current=++request;
  const active=()=>g===generation&&current===request;
  refreshButton.disabled=true;
  try{
   const data=await api('tenants/'+encodeURIComponent(tenant)+'/control-summary');
   if(!active())return;
   const metrics=$('workspace-summary-metrics');
   metrics.replaceChildren();
   for(const [label,count,kind] of [
    ['Running executions',data.runs.running??0,'running'],
    ['Completed runs',data.runs.succeeded??0,'completed'],
    ['AI requests today',data.assistant_usage.used,'usage'],
    ['Generated applications',data.counts.artifacts,'applications'],
   ]){
    const card=document.createElement('article');card.dataset.kind=kind;
    const value=document.createElement('strong');value.textContent=count;
    const caption=document.createElement('p');caption.textContent=label;
    card.append(value,caption);metrics.append(card);
   }
   $('workspace-review-count').textContent=data.pending_approval_count;
   $('workspace-failed-count').textContent=data.runs.failed??0;
   const nextSchedule=data.upcoming_schedules[0];
   $('workspace-next-schedule').textContent=nextSchedule
    ?new Intl.DateTimeFormat(undefined,{dateStyle:'medium',timeStyle:'short'}).format(nextSchedule.next_at*1000)
    :'None scheduled';
   $('workspace-priorities').hidden=false;
   $('workspace-summary-status').textContent='';
   output.replaceChildren();
   const state=document.createElement('p');state.className='tower-state';state.dataset.stopped=String(data.automation_stopped);
   state.textContent=data.automation_stopped?'Automation stopped':'Automation enabled';output.append(state);
   function openRuns(runStatus,runId=''){
    if(g!==generation)return;
    navigate('/runs');
    const filter=$('run-content').querySelector('.run-status');
    if(!filter)return;
    const query=$('run-content').querySelector('.run-search input');
    if(query)query.value=runId;
    filter.value=runStatus;filter.dispatchEvent(new Event('change'));filter.focus();
   }
   const runGrid=document.createElement('div');runGrid.className='tower-runs';
   const statuses=[
    ['succeeded','Succeeded','var(--run-succeeded)'],['running','Running','var(--run-running)'],
    ['queued','Queued','var(--run-queued)'],['failed','Failed','var(--run-failed)'],
    ['cancelled','Cancelled','var(--run-cancelled)']
   ];
   const total=statuses.reduce((sum,[key])=>sum+(data.runs[key]||0),0);
   $('workspace-execution-total').textContent=String(total);
   $('automation-succeeded').textContent=String(data.runs.succeeded??0);
   $('automation-failed').textContent=String(data.runs.failed??0);
   $('automation-total').textContent=String(total);
   const workspaceBreakdown=$('workspace-execution-breakdown');
   workspaceBreakdown.replaceChildren();
   function renderRecentRuns(recent){
    recent.replaceChildren();
    for(const entry of data.recent_runs){
     const row=document.createElement('li');
     const label=document.createElement('strong');label.textContent=entry.description.length>120?entry.description.slice(0,117)+'…':entry.description;
     const link=document.createElement('button');link.type='button';link.className='run-state';
     link.dataset.status=entry.status;link.textContent=entry.status;
     link.setAttribute('aria-label','Inspect run '+entry.id);
     link.onclick=()=>openRuns(entry.status,entry.id);
     row.append(label,link);recent.append(row);
    }
    if(!recent.childElementCount){
     const item=document.createElement('li');item.textContent='No activity yet.';recent.append(item);
    }
   }
   renderRecentRuns($('workspace-recent-runs'));
   $('workspace-usage-count').textContent=data.assistant_usage.used+' of '+data.assistant_usage.limit+' requests used';
   $('workspace-usage-meter').max=data.assistant_usage.limit;
   $('workspace-usage-meter').value=Math.min(data.assistant_usage.used,data.assistant_usage.limit);
   $('workspace-usage-reset').textContent=data.assistant_usage.remaining+' remaining today';
   $('workspace-dashboard-panels').hidden=false;
   let start=0;
   const segments=[];
   for(const [key,label,color] of statuses){
    const count=data.runs[key]||0;
    if(count){
     segments.push(color+' '+start+'% '+((start+=count*100/total))+'%');
    }
    const link=document.createElement('button');link.type='button';link.dataset.runStatus=key;
    const value=document.createElement('strong');value.textContent=String(data.runs[key]||0);
    const name=document.createElement('span');name.textContent=label;
    link.setAttribute('aria-label','View '+key+' runs');
    const dot=document.createElement('span');dot.className='tower-run-dot';dot.style.backgroundColor=color;dot.setAttribute('aria-hidden','true');
    link.append(dot,name,value);
    link.onclick=()=>openRuns(key);
    runGrid.append(link);
    const dashboardLink=link.cloneNode(true);
    dashboardLink.onclick=()=>openRuns(key);
    workspaceBreakdown.append(dashboardLink);
   }
   $('workspace-execution-chart').style.background=segments.length?'conic-gradient('+segments.join(',')+')':'var(--line)';
   const performance=document.createElement('section');performance.className='tower-performance';
   const performanceTitle=document.createElement('h4');performanceTitle.textContent='Execution success rate';
   const rate=document.createElement('strong');
   const outcomes=data.execution_outcomes;
   rate.textContent=outcomes.decided?new Intl.NumberFormat(undefined,{style:'percent',maximumFractionDigits:1}).format(outcomes.succeeded/outcomes.decided):'No outcomes yet';
   const caption=document.createElement('p');caption.textContent=outcomes.decided
    ?outcomes.succeeded+' succeeded out of '+outcomes.decided+' succeeded or failed runs.'
    :'The rate appears after a run succeeds or fails.';
   performance.append(performanceTitle,rate,caption);
   const distribution=document.createElement('section');distribution.className='tower-distribution';
   const distributionTitle=document.createElement('h4');distributionTitle.textContent='Agent execution status';
   const chart=document.createElement('div');chart.className='tower-chart';
   if(segments.length)chart.style.backgroundImage='conic-gradient('+segments.join(',')+')';
   const center=document.createElement('div');center.className='tower-chart-center';
   const totalValue=document.createElement('strong');totalValue.textContent=new Intl.NumberFormat().format(total);
   const totalLabel=document.createElement('span');totalLabel.textContent='Recorded runs';
   center.append(totalValue,totalLabel);chart.append(center);
   const breakdown=document.createElement('div');breakdown.className='tower-breakdown';breakdown.append(chart,runGrid);
   distribution.append(distributionTitle,breakdown);
   const grid=document.createElement('div');grid.className='control-metrics';
   for(const [key,label] of Object.entries({jobs:'Requests',plans:'Plans',schedules:'Schedules',artifacts:'Applications',browser_sessions:'Browser sessions (all)'})){
    const metric=document.createElement('article');const number=document.createElement('strong');number.textContent=String(data.counts[key]);const caption=document.createElement('p');caption.textContent=label;metric.append(number,caption);grid.append(metric);
   }
   const execution=document.createElement('div');execution.className='tower-execution';execution.append(distribution,performance);
   output.append(grid);
   const usage=data.assistant_usage;
   const usagePanel=document.createElement('section');usagePanel.className='assistant-usage';
   const usageTitle=document.createElement('h4');usageTitle.textContent='AI assistant daily usage';
   const usageText=document.createElement('p');usageText.textContent=usage.used+' of '+usage.limit+' requests used · '+usage.remaining+' remaining';
   const meter=document.createElement('progress');meter.max=usage.limit;meter.value=Math.min(usage.used,usage.limit);meter.setAttribute('aria-label','AI assistant daily allowance consumed');
   const reset=document.createElement('p');reset.textContent='Resets: '+new Date(usage.reset_at*1000).toISOString().replace('T',' ').slice(0,16)+' UTC';
   usagePanel.append(usageTitle,usageText,meter,reset);
   const schedulePanel=document.createElement('section');schedulePanel.className='tower-schedules';
   const scheduleTitle=document.createElement('h4');scheduleTitle.textContent='Upcoming schedules';
   schedulePanel.append(scheduleTitle);
   const schedules=data.upcoming_schedules||[];
   if(schedules.length){
    const list=document.createElement('ul');
    for(const schedule of schedules){
     const item=document.createElement('li');
     item.textContent=new Date(schedule.next_at*1000).toLocaleString();
     list.append(item);
    }
    schedulePanel.append(list);
   }else{
    const empty=document.createElement('p');empty.textContent='No upcoming schedules.';
    schedulePanel.append(empty);
   }
   const details=document.createElement('div');details.className='tower-details';
   const approvals=document.createElement('section');approvals.className='tower-approvals';
   const approvalTitle=document.createElement('h4');approvalTitle.textContent='Plans awaiting review';approvals.append(approvalTitle);
   if(data.pending_approval_count>data.pending_approvals.length){
    const summary=document.createElement('p');
    summary.textContent='Showing '+data.pending_approvals.length+' of '+data.pending_approval_count+' plans awaiting review.';
    approvals.append(summary);
   }
   for(const plan of data.pending_approvals){
    const action=document.createElement('button');action.type='button';action.className='approval-link';
    action.textContent=plan.description;action.onclick=()=>{
     navigate('/tasks');
     const card=$('jobs').querySelector('[data-job-id="'+CSS.escape(plan.job_id)+'"]');
     const view=card?.querySelector('[data-view-plans]');
     if(view){view.focus();view.click();}
     else status.textContent='Find the draft in Tasks & schedules and select View plans.';
    };
    approvals.append(action);
   }
   if(!data.pending_approvals.length){
    const empty=document.createElement('p');empty.textContent='No plans awaiting review.';approvals.append(empty);
   }
   const trades=data.pending_trade_approvals||[];
   if(trades.length){
    const tradeTitle=document.createElement('h4');tradeTitle.textContent='Trades awaiting approval';approvals.append(tradeTitle);
    for(const trade of trades){
     const action=document.createElement('button');action.type='button';action.className='approval-link';
     action.textContent=trade.side.toUpperCase()+' '+trade.symbol+' · '+trade.reason.replace(/_/g,' ');
     action.onclick=()=>navigate('/trading');approvals.append(action);
    }
   }
   const activity=document.createElement('section');activity.className='tower-activity';
   const activityTitle=document.createElement('h4');activityTitle.textContent='Execution alerts';
   activity.append(activityTitle);
   if(!data.attention_runs.length){
    const empty=document.createElement('p');empty.textContent='No failed, running, or queued executions.';activity.append(empty);
   }
   for(const row of data.attention_runs){
    const item=document.createElement('button');item.type='button';item.className='tower-activity-row';
    const information=document.createElement('span');
    const id=document.createElement('strong');id.textContent=row.id;
    const steps=document.createElement('small');steps.textContent=row.step+' completed steps';
    information.append(id,steps);
    const state=document.createElement('span');state.className='run-state';state.dataset.status=row.status;state.textContent=row.status;
    item.append(information,state);item.onclick=()=>openRuns(row.status,row.id);
    activity.append(item);
   }
   const recentPanel=document.createElement('section');recentPanel.className='tower-recent';
   const recentTitle=document.createElement('h4');recentTitle.textContent='Recent executions';
   const recentList=document.createElement('ul');
   renderRecentRuns(recentList);
   recentPanel.append(recentTitle,recentList);
   details.append(activity,approvals,recentPanel);output.append(details,execution);
   const operations=document.createElement('div');operations.className='tower-details tower-operations';
   operations.append(schedulePanel,usagePanel);output.append(operations);
   live.textContent='Last updated '+new Intl.DateTimeFormat(undefined,{timeStyle:'short'}).format(new Date());
  }catch(e){if(active()){live.textContent='Overview unavailable: '+e.message;$('workspace-summary-status').textContent=live.textContent;}}
  finally{if(active())refreshButton.disabled=false;}
 }
 live.textContent='Loading overview…';
 refreshButton.onclick=load;masthead.append(intro,refreshButton);panel.append(masthead,live,output);$('tower-content').append(panel);
 void load();
 return load;
}

function schedulePanel(tenant,g,canManage,updateOverview){
 const base='tenants/'+encodeURIComponent(tenant);
 const panel=document.createElement('section');panel.className='agent schedule-panel';
 const title=document.createElement('h3');title.textContent='Recurring schedules';
 const refreshButton=document.createElement('button');refreshButton.type='button';refreshButton.textContent='Refresh schedules';
 const message=document.createElement('p');message.setAttribute('role','status');
 const list=document.createElement('ul');list.className='schedule-list';
 const active=()=>g===generation;
 let request=0;
 async function load(){
  const current=++request;
  refreshButton.disabled=true;
  message.textContent='Loading schedules…';
  try{
   const rows=await api(base+'/schedules');
   if(!active()||current!==request)return;
   list.replaceChildren();
   message.textContent=rows.length?'':'No recurring schedules yet.';
   for(const row of rows){
    const item=document.createElement('li');
    const details=document.createElement('div');
    const interval=document.createElement('strong');
    interval.textContent='Every '+(row.interval_seconds%60===0?row.interval_seconds/60+' min':row.interval_seconds+' sec');
    const state=document.createElement('span');state.className='schedule-state';state.dataset.paused=String(Boolean(row.paused));
    state.textContent=row.paused?'Paused':'Active';
    const next=document.createElement('p');
    next.textContent=row.paused?'Future runs are paused.':'Scheduled for '+new Date(row.next_at*1000).toLocaleString();
    const plan=document.createElement('small');plan.textContent='Plan '+row.plan_id;
    details.append(interval,state,next,plan);item.append(details);
    if(canManage){
     const actions=document.createElement('div');actions.className='schedule-actions';
     const toggle=document.createElement('button');toggle.type='button';
     toggle.textContent=row.paused?'Resume schedule':'Pause schedule';
     toggle.onclick=async()=>{
      if(!active())return;
      toggle.disabled=true;remove.disabled=true;
      try{
       await api(base+'/schedules/'+encodeURIComponent(row.id),'PATCH',{paused:!row.paused});
       if(active()){void updateOverview();await load();}
      }catch(error){if(active())message.textContent=error.message;}
      finally{toggle.disabled=false;remove.disabled=false;}
     };
     const remove=document.createElement('button');remove.type='button';remove.textContent='Remove schedule';
     remove.onclick=async()=>{
      if(!active()||!confirm('Remove this recurring schedule?'))return;
      remove.disabled=true;toggle.disabled=true;
      try{
       await api(base+'/schedules/'+encodeURIComponent(row.id),'DELETE');
       if(active()){void updateOverview();await load();}
      }catch(e){if(active())message.textContent=e.message;}
      finally{remove.disabled=false;toggle.disabled=false;}
     };
     actions.append(toggle,remove);item.append(actions);
    }
    list.append(item);
   }
  }catch(e){if(active()&&current===request)message.textContent='Schedules unavailable: '+e.message;}
  finally{if(active()&&current===request)refreshButton.disabled=false;}
 }
 function form(planId){
  const form=document.createElement('form');form.className='schedule-form';
  const label=document.createElement('label');label.textContent='Repeat every (minutes)';
  const interval=document.createElement('input');
  interval.type='number';interval.min='5';interval.max='43200';interval.step='1';interval.value='60';interval.required=true;
  label.append(interval);
  const submit=document.createElement('button');submit.type='submit';submit.textContent='Create schedule';
  const feedback=document.createElement('p');feedback.setAttribute('role','status');
  form.append(label,submit,feedback);
  form.onsubmit=async e=>{
   e.preventDefault();
   if(!active()||submit.disabled)return;
   submit.disabled=true;feedback.textContent='';
   try{
    await api(base+'/plans/'+encodeURIComponent(planId)+'/schedule','POST',{interval_seconds:interval.valueAsNumber*60});
    if(active()){feedback.textContent='Schedule created.';void updateOverview();await load();}
   }catch(e){if(active())feedback.textContent=e.message;}
   finally{submit.disabled=false;}
  };
  return form;
 }
 refreshButton.onclick=load;
 panel.append(title,refreshButton,message,list);$('schedule-content').append(panel);
 void load();
 return {form};
}

async function browserPanel(tenant,g,updateOverview){
 const panel=document.createElement('section');panel.className='agent browser-panel';
 const heading=document.createElement('h3');heading.textContent='AI Browser — offline preview';
 const note=document.createElement('p');note.textContent='Reserve and manage browser sessions. Live navigation and customer-triggered execution are not enabled.';
 const shell=document.createElement('div');shell.className='browser-shell';
 const viewport=document.createElement('div');viewport.className='browser-viewport';
 const toolbar=document.createElement('div');toolbar.className='browser-toolbar';
 const address=document.createElement('input');address.type='text';address.disabled=true;address.value='Offline preview — navigation disabled';address.setAttribute('aria-label','Browser address');
 toolbar.append(address);
 const welcome=document.createElement('div');welcome.className='browser-welcome';
 const headline=document.createElement('h2');headline.textContent='Your AI browsing workspace';
 const detail=document.createElement('p');detail.textContent='Manage isolated sessions below. External navigation will be available after network security validation.';
 welcome.append(headline,detail);viewport.append(toolbar,welcome);
 const assistant=document.createElement('dialog');assistant.className='assistant-dialog';assistant.setAttribute('aria-labelledby','assistant-title');
 const assistantTitle=document.createElement('h3');assistantTitle.textContent='AI assistant';assistantTitle.id='assistant-title';
 const assistantNote=document.createElement('p');assistantNote.textContent='Contextual assistance and model selection are not available in this offline preview.';
 assistant.append(assistantTitle,assistantNote);
 const assistantForm=document.createElement('form');assistantForm.hidden=true;
 const promptLabel=document.createElement('label');promptLabel.textContent='Ask AADHI';
 const prompt=document.createElement('textarea');prompt.required=true;prompt.maxLength=4000;prompt.rows=4;promptLabel.append(prompt);
 const send=document.createElement('button');send.textContent='Send';send.type='submit';
 const answer=document.createElement('p');answer.className='assistant-answer';answer.setAttribute('role','status');
 const assistantPath='tenants/'+encodeURIComponent(tenant)+'/assistant';
 const modelLabel=document.createElement('label');modelLabel.textContent='AI model';
 const modelSelect=document.createElement('select');modelLabel.append(modelSelect);
 assistantForm.append(modelLabel,promptLabel,send);assistant.append(assistantForm,answer);
 assistantForm.addEventListener('submit',async e=>{
  e.preventDefault();if(g!==generation||send.disabled)return;
  send.disabled=true;answer.textContent='Waiting for model response…';
  try{const result=await api(assistantPath,'POST',{prompt:prompt.value,model:modelSelect.value});if(g===generation)answer.textContent=result.answer;}
  catch(e){if(g===generation)answer.textContent=e.message;}
  finally{send.disabled=false;void updateOverview();}
 });
 const hubStatus=$('hub-model-status');
 const hubModels=$('hub-model-list');
 const hubOpen=$('hub-open-assistant');
 hubModels.replaceChildren();
 hubOpen.hidden=true;
 hubStatus.textContent='Loading models…';
 api(assistantPath).then(config=>{
  if(g!==generation)return;
  const models=config.models||[];
  for(const model of models){
   const option=document.createElement('option');
   option.value=model;option.textContent=model;modelSelect.append(option);
   const card=document.createElement('li');card.className='agent';card.textContent=model;hubModels.append(card);
  }
  assistantForm.hidden=!config.enabled;
  assistantNote.textContent=config.enabled?'Text assistance only. No access to browser pages or execution tools.':'AI assistant is disabled by the administrator.';
  hubOpen.hidden=!config.enabled;
  hubStatus.textContent=config.enabled
   ?(models.length?'Select a model in the assistant to start a text conversation.':'No models are currently available.')
   :'AI assistant is disabled by the administrator.';
 }).catch(()=>{
  if(g!==generation)return;
  assistantNote.textContent='AI assistant unavailable.';
  hubStatus.textContent='Model availability could not be loaded.';
 });
 hubOpen.onclick=()=>assistant.showModal();
 const launcher=document.createElement('button');launcher.type='button';launcher.className='assistant-launcher';launcher.textContent='AI assistant';
 const close=document.createElement('button');close.type='button';close.textContent='Close assistant';
 launcher.onclick=()=>assistant.showModal();
 close.onclick=()=>assistant.close();
 assistant.append(close);
 $('assistant-tools').append(launcher,assistant);
 if(new URLSearchParams(location.search).get('open-assistant')==='1')assistant.showModal();
 shell.append(viewport);
 const controls=document.createElement('div');controls.className='browser-controls';
 const output=document.createElement('div');output.setAttribute('aria-live','polite');
 const base='tenants/'+encodeURIComponent(tenant)+'/browser/sessions';
 const active=()=>g===generation;
 function button(label,action){
  const b=document.createElement('button');b.type='button';b.textContent=label;
  b.onclick=async()=>{if(!active())return;b.disabled=true;try{await action();}catch(e){if(active())status.textContent=e.message;}finally{b.disabled=false;}};
  return b;
 }
 async function load(){
  const rows=await api(base);if(!active())return;
  output.replaceChildren();
  if(!rows.length)output.textContent='No browser sessions yet.';
  for(const row of rows){
   const item=document.createElement('article');item.className='browser-session';
   const label=document.createElement('p');label.textContent=row.status+' · Expires '+new Date(row.expires_at*1000).toLocaleString();
   const id=document.createElement('small');id.textContent=row.id;
   const history=document.createElement('div');
   item.append(label,id,button('Execution history',async()=>{
    const reports=await api(base+'/'+encodeURIComponent(row.id)+'/reports');if(!active())return;
    history.replaceChildren();
    if(!reports.length)history.textContent='No execution reports.';
    for(const report of reports){const p=document.createElement('p');p.textContent=report.status+' · '+new Date(report.created_at*1000).toLocaleString();history.append(p);}
   }));
   if(row.status==='reserved')item.append(button('Close session',async()=>{await api(base+'/'+encodeURIComponent(row.id),'DELETE');void updateOverview();await load();}));
   item.append(history);output.append(item);
  }
 }
 controls.append(button('Reserve session',async()=>{await api(base,'POST');void updateOverview();await load();}),button('Refresh sessions',load));
 panel.append(heading,note,shell,controls,output);$('browser-workspace').append(panel);
 output.textContent='Loading sessions…';
 try{await load();}catch(e){if(active())output.textContent='Sessions unavailable: '+e.message;}
}

function form(id,action){
 $(id).addEventListener('submit',async e=>{
 e.preventDefault();const f=e.currentTarget,b=f.querySelector('button');
 if(b.disabled)return;
 b.disabled=true;f.setAttribute('aria-busy','true');
 try{await action(Object.fromEntries(new FormData(f)));f.reset();}catch(err){status.textContent=err.message;}finally{b.disabled=false;f.removeAttribute('aria-busy');}
 });
}
document.addEventListener('aadhi-agent-draft',event=>{
 const description=$('description');
 if(!token){
  status.textContent='Sign in or create an account to try this agent.';
  $('login').elements.email.focus();
 }
 selectedAgent=event.detail.id;
 $('draft-agent').textContent='Selected agent: '+event.detail.name;
 description.placeholder=event.detail.example;
 if(event.detail.sample)description.value=event.detail.sample;

 if(token)description.focus();
});
form('register',async body=>{
 await api('register','POST',body);
 const login=$('login');
 login.elements.email.value=body.email;
 login.elements.password.focus();
 status.textContent='Account created. Sign in to continue.';
});
async function loadOrganizations(selected){
 const me=await api('me');
 const select=$('tenant');
 select.replaceChildren();
 for(const tenant of me.tenants){
  const option=document.createElement('option');
  option.value=tenant.id;option.dataset.role=tenant.role;
  option.textContent=tenant.name+' ('+tenant.role+')';select.append(option);
 }
 if(selected)select.value=selected;
}
form('join-team',async body=>{
 const result=await api('invitations/redeem','POST',{code:body.code.trim()});
 await loadOrganizations(result.tenant_id);
 $('join-team').parentElement.open=false;
 status.textContent='Organization joined.';
 $('tenant').focus();
 await refresh();
});
form('login',async body=>{
 const result=await api('login','POST',body);token=result.access_token;
 try{await loadOrganizations();
 $('auth-forms').hidden=true;$('tenant-workspace').hidden=false;setSession(true);status.textContent='Signed in. Tasks are saved as drafts.';$('tenant').focus();await refresh();}catch(err){reset();throw err;}
});
form('draft',async body=>{const tenant=$('tenant').value;if(!tenant)throw Error('Select an organization');const draft=await api('tenants/'+encodeURIComponent(tenant)+'/jobs','POST',body);
 if(selectedAgent)draftAgents.set(draft.id,selectedAgent);
 selectedAgent='';$('draft-agent').textContent='';$('description').placeholder='Describe the work you want to do';await refresh();});
$('tenant').addEventListener('change',()=>refresh().catch(e=>status.textContent=e.message));
$('logout').addEventListener('click',async()=>{try{await api('logout','POST');reset();}catch(e){reset();status.textContent='Signed out locally; server session revocation could not be confirmed.';}});

const factoryPage=document.querySelector('#application-page');
const factorySections=factoryPage.querySelectorAll('.factory-navigation [data-factory-section]');
const factoryTemplates={
 CRM:'Plan a CRM application for accounts, contacts, leads, opportunities, and pipeline reporting. Define roles and acceptance criteria.',
 ERP:'Plan an ERP application for purchasing, inventory, orders, and financial reporting. Define roles, approvals, and acceptance criteria.',
 Helpdesk:'Plan a helpdesk application for service requests, ticket assignment, SLA tracking, and knowledge articles. Define roles and acceptance criteria.',
 Analytics:'Plan an analytics application for data imports, dashboards, and scheduled reporting. Define data sources, roles, and acceptance criteria.',
};
factoryPage.addEventListener('click',event=>{
 const section=event.target.closest('[data-factory-section]');
 if(section){
  const target=document.getElementById(section.dataset.factorySection);
  for(const control of factorySections){
   if(control.dataset.factorySection===target.id)control.setAttribute('aria-current','true');
   else control.removeAttribute('aria-current');
  }
  target.scrollIntoView({block:'nearest'});
  if(target.hasAttribute('tabindex'))target.focus({preventScroll:true});
  return;
 }
 const template=event.target.closest('[data-factory-template]');
 if(!template)return;
 const description=document.getElementById('description');
 if(description.value.trim()&&!window.confirm('Replace the current task description with this template?'))return;
 selectedAgent='';
 document.getElementById('draft-agent').textContent='';
 navigate('/tasks');
 description.value=factoryTemplates[template.dataset.factoryTemplate];
 description.focus();
});

const workflowTemplates={
 invoices:{id:'29',name:'Finance & Accounting Agent',sample:'[{"order":"FIN-100","line":"10","ordered":12,"received":9,"invoiced":9,"po_unit_minor":250,"invoice_unit_minor":250,"po_currency":"EUR","invoice_currency":"EUR"},{"order":"FIN-100","line":"20","ordered":12,"received":9,"invoiced":10,"po_unit_minor":250,"invoice_unit_minor":275,"po_currency":"EUR","invoice_currency":"EUR"}]',example:'Supply cumulative invoice, receipt and purchase-order quantities in the same unit. Enter unit prices in minor currency units.'},
 receipts:{id:'31',name:'Procurement Management Agent',sample:'[{"order":"PO-100","line":"10","ordered":12,"received":9},{"order":"PO-100","line":"20","ordered":4,"received":5}]',example:'Enter purchase-order lines with order, line, ordered and cumulative received quantities in the same unit.'},
 inventory:{id:'30',name:'Inventory Management Agent',sample:'[{"sku":"SKU-001","expected":12,"counted":9},{"sku":"SKU-002","expected":4,"counted":4}]',example:'Enter records with sku, expected and counted quantities.'},
 statistics:{id:'56',name:'Data Analytics Agent',sample:'[1,2,3]',example:'Enter an array of numbers.'},
 forecast:{id:'57',name:"Predictive Analytics Agent",sample:'{"history":[4,6,8],"periods":2}',example:'Enter numeric history and a forecast horizon.'},
};
$('workflow-templates').addEventListener('click',event=>{
 const button=event.target.closest('[data-workflow-template]');
 if(!button||!token)return;
 if($('description').value.trim()&&!confirm('Replace the current draft text with this sample?'))return;
 document.dispatchEvent(new CustomEvent('aadhi-agent-draft',{detail:workflowTemplates[button.dataset.workflowTemplate]}));
});
})();
