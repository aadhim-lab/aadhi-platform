(()=> {
const $=id=>document.getElementById(id);
let token=null, generation=0, selectedAgent='', refreshOverview=null, refreshMonitor=null;
document.addEventListener('aadhi-route',({detail})=>{
 if(detail.signedIn&&['/workspace','/app'].includes(detail.path))void refreshOverview?.();
 if(detail.signedIn&&detail.path==='/runs')void refreshMonitor?.();
});
const draftAgents=new Map();
function setSession(signedIn){delete document.body.dataset.opening;document.body.dataset.signedIn=String(signedIn);document.dispatchEvent(new Event('aadhi-session'));}
const status=$('account-status');
// The status line is only visible on the sign-in page, so signed-in people get a short pop-up message.
let toastTimer;
function announce(text){
 status.textContent=text;
 if(document.body.dataset.signedIn!=='true')return;
 let toast=$('toast');
 if(!toast){toast=document.createElement('div');toast.id='toast';toast.className='toast';toast.setAttribute('role','status');document.body.append(toast);}
 toast.textContent=text;toast.hidden=false;
 clearTimeout(toastTimer);toastTimer=setTimeout(()=>{toast.hidden=true;},8000);
}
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
 const file=body instanceof Blob;
 if(body!==undefined)headers['Content-Type']=file?body.type||'application/octet-stream':'application/json';
 const r=await fetch('/api/'+path,{method,headers,body:body===undefined||file?body:JSON.stringify(body),cache:'no-store'})
  .catch(()=>{throw Error('Aadhi could not be reached. Check your internet connection and try again.');});
 if([400,402,403,404,409,422,429,502].includes(r.status)){
  const error=await r.json().catch(()=>null);
  if(typeof error?.detail==='string')throw Object.assign(Error(error.detail),{status:r.status});
 }
 if(!r.ok){
  if(r.status===401&&requestToken&&token===requestToken){reset();status.textContent='You were signed out. Sign in again to continue.';}
  const text=r.status===403?'You do not have permission to do this. Ask an owner or admin of your organization.'
   :r.status===401?(path==='login'?'That email and password do not match. Check them, or select “Forgot password?”.':'You were signed out. Sign in again to continue.')
   :r.status===409?'This changed or is already in use. Reload the page and try again.'
   :r.status===422?'Something in the form is missing or not valid. Check it and try again.'
   :r.status===429?'Too many tries. Wait a minute, then try again.'
   :r.status===503?'Aadhi is busy right now. Try again in a minute.'
   :'Something went wrong on our side. Try again in a minute.';
  throw Object.assign(Error(text),{status:r.status,generic:true});
 }
 return r;
}
async function api(path,method='GET',body){
 const response=await apiResponse(path,method,body);
 return response.status===204?null:response.json();
}
window.aadhiSession={api:(path,method,body)=>api(path,method,body),tenant:()=>$('tenant').value,role:()=>$('tenant').selectedOptions[0]?.dataset.role||'',signedIn:()=>Boolean(token),response:(path,method,body)=>apiResponse(path,method,body)};
function reset(){forgetToken();document.dispatchEvent(new CustomEvent('aadhi-tenant',{detail:null}));generation++;refreshOverview=null;refreshMonitor=null;token=null;selectedAgent='';draftAgents.clear();setSession(false);$('auth-forms').hidden=false;$('tenant-workspace').hidden=true;$('tenant').replaceChildren();for(const id of ['jobs','tower-content','schedule-content','run-content','application-content','team-content'])$(id).replaceChildren();$('browser-workspace').replaceChildren();$('assistant-tools').replaceChildren();$('browser-signin').hidden=Boolean(token);$('draft').reset();$('join-team').reset();$('join-team').parentElement.open=false;status.textContent='';}
async function refresh(){
 const g=++generation, tenant=$('tenant').value;
 document.dispatchEvent(new Event('aadhi-tenant'));
 for(const id of ['jobs','tower-content','schedule-content','run-content','application-content','team-content'])$(id).replaceChildren();$('browser-workspace').replaceChildren();$('assistant-tools').replaceChildren();$('browser-signin').hidden=Boolean(token);
 if(!tenant)return;
 $('workspace-summary-metrics').replaceChildren();
 $('workspace-priorities').hidden=true;
 $('workspace-dashboard-panels').hidden=true;
 for(const metric of ['succeeded','failed','total'])$('automation-'+metric).textContent='—';
 $('workspace-summary-status').textContent='Loading workspace overview…';
 const updateOverview=refreshOverview=controlPanel(tenant,g);
 const role=$('tenant').selectedOptions[0]?.dataset.role;
 const canManage=['owner','admin'].includes(role);
 document.dispatchEvent(new CustomEvent('aadhi-tenant',{detail:{tenant,role,api,current:()=>g===generation}}));
 if(canManage)teamPanel(tenant,g,role);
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

function teamPanel(tenant,g,actorRole){
 const canEdit=actorRole==='owner',canInvite=['owner','admin'].includes(actorRole);
 const invitable=actorRole==='owner'?['member','admin','billing','viewer']:['member','viewer'];
 const path='tenants/'+encodeURIComponent(tenant)+'/members';
 const panel=document.createElement('section');panel.className='agent team-panel';
 const title=document.createElement('h3');title.textContent='People';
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
     const change=document.createElement('select');
     change.setAttribute('aria-label','Role for '+member.email);
     for(const value of ['admin','member','billing','viewer']){const o=document.createElement('option');o.value=value;o.textContent=value[0].toUpperCase()+value.slice(1);change.append(o);}
     change.value=member.role;
     change.onchange=async()=>{
      if(g!==generation)return;
      if(!confirm('Change '+member.email+' to '+change.value+'?')){change.value=member.role;return;}
      change.disabled=true;
      try{await api(path,'PATCH',{email:member.email,role:change.value});await load();}
      catch(e){if(g===generation){message.textContent='Role change failed: '+e.message;change.value=member.role;}}
      finally{change.disabled=false;}
     };
     item.append(change);
    }
    if(member.role!=='owner'&&invitable.includes(member.role)){
     const remove=document.createElement('button');remove.type='button';remove.textContent='Remove';
     remove.setAttribute('aria-label','Remove '+member.email+' from the organization');
     remove.onclick=async()=>{
      if(g!==generation||remove.disabled||!confirm('Remove '+member.email+' from this organization? They lose access straight away.'))return;
      remove.disabled=true;
      try{await api(path+'/remove','POST',{email:member.email});await load();}
      catch(e){if(g===generation)message.textContent='Removal failed: '+e.message;}
      finally{remove.disabled=false;}
     };
     item.append(remove);
    }
    list.append(item);
   }
   message.textContent=members.length===1?'1 member':members.length+' members';
  }catch(e){if(latest())message.textContent='Team unavailable: '+e.message;}
  finally{if(latest())refresh.disabled=false;}
 }
 refresh.onclick=load;
 roster.append(title,refresh,message,list);layout.append(roster);panel.append(layout);
 if(canInvite){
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
     details.textContent=row.email+' · '+(row.role||'member')+' · Expires '+new Date(row.expires_at*1000).toLocaleString();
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
  const help=document.createElement('p');help.className='field-hint';
  help.textContent=actorRole==='owner'?'They get an email with a link to join. Choose Member for most people.':'As an admin you can invite members and viewers. Ask the owner for admin or billing invitations.';
  const label=document.createElement('label');label.textContent='Teammate email';
  const input=document.createElement('input');input.type='email';input.required=true;input.maxLength=254;
  const roleLabel=document.createElement('label');roleLabel.textContent='Role';
  const roleSelect=document.createElement('select');
  for(const value of invitable){const o=document.createElement('option');o.value=value;o.textContent={member:'Member: create and run work',admin:'Admin: approve, manage team',billing:'Billing: plan and invoices',viewer:'Viewer: read-only'}[value];roleSelect.append(o);}
  roleLabel.append(roleSelect);
  const submit=document.createElement('button');submit.textContent='Send invitation';
  const feedback=document.createElement('p');feedback.setAttribute('role','status');
  const result=document.createElement('label');result.textContent='Invitation link (also works as a code)';
  const code=document.createElement('input');code.readOnly=true;result.append(code);result.hidden=true;
  const copy=document.createElement('button');copy.type='button';copy.textContent='Copy link';copy.hidden=true;
  copy.onclick=async()=>{try{await navigator.clipboard.writeText(code.value);copy.textContent='Copied';setTimeout(()=>copy.textContent='Copy link',1500);}catch{code.select();}};
  label.append(input);invite.append(help,label,roleLabel,submit,feedback,result,copy);
  invite.onsubmit=async e=>{
   e.preventDefault();
   if(g!==generation||submit.disabled)return;
   submit.disabled=true;result.hidden=true;code.value='';feedback.textContent='';
   try{
    const email=input.value.trim().toLowerCase();
    const invitation=await api(path,'POST',{email,role:roleSelect.value});
    if(g===generation){
     issuedEmail=email;
     code.value=invitation.link||invitation.code;result.hidden=false;copy.hidden=false;
     void loadInvitations();
     const days=Math.round((invitation.expires_at*1000-Date.now())/86400000);
     feedback.textContent=(invitation.email_sent?'Invitation emailed to '+email+'. ':'Email delivery is not set up yet, so share this link with '+email+' yourself. ')+'It works once, for '+days+' days, and only for that email address. They sign in or create an account with it and join as '+invitation.role+'.';
    }
   }catch(e){if(g===generation)feedback.textContent=e.message;}
   finally{submit.disabled=false;}
  };
  invitations.append(invitationTitle,invite,heading,refreshInvites,pendingStatus,pending);layout.append(invitations);
  void loadInvitations();
 }
 if(canEdit){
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
    const labels={invitation_issued:'Invitation issued',invitation_accepted:'Invitation accepted',invitation_revoked:'Invitation revoked',role_changed:'Role changed',member_removed:'Member removed',ownership_transferred:'Ownership transferred'};
    for(const event of events){
     const item=document.createElement('li');
     const roles=event.action==='role_changed'||event.action==='ownership_transferred'?' ('+event.previous_role+' → '+event.new_role+')':event.new_role?' ('+event.new_role+')':'';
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
    const stored=document.createElement('p');stored.textContent='Saved in this organization’s apps.';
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

// Work started from pasted data (JSON) has no sentence to show.
function readable(text){
 const value=String(text||'').trim();
 return /^[[{]/.test(value)?'Task with pasted data':value.length>120?value.slice(0,117)+'…':value;
}

function controlPanel(tenant,g){
 const panel=document.createElement('details');panel.className='agent control-panel';
 const heading=document.createElement('summary');heading.textContent='Numbers for all agents, schedules and AI use';panel.append(heading);
 const masthead=document.createElement('div');masthead.className='tower-header';
 const intro=document.createElement('div');
 const description=document.createElement('p');description.textContent='How your agents, schedules and AI use are doing.';
 intro.append(description);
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
   state.textContent=data.automation_stopped?'All agents are stopped':'Agents are on';output.append(state);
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
     const label=document.createElement('strong');label.textContent=readable(entry.description);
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
   const performanceTitle=document.createElement('h4');performanceTitle.textContent='Success rate';
   const rate=document.createElement('strong');
   const outcomes=data.execution_outcomes;
   rate.textContent=outcomes.decided?new Intl.NumberFormat(undefined,{style:'percent',maximumFractionDigits:1}).format(outcomes.succeeded/outcomes.decided):'Nothing finished yet';
   const caption=document.createElement('p');caption.textContent=outcomes.decided
    ?outcomes.succeeded+' of '+outcomes.decided+' finished runs succeeded.'
    :'This appears after an agent finishes its first task.';
   performance.append(performanceTitle,rate,caption);
   const distribution=document.createElement('section');distribution.className='tower-distribution';
   const distributionTitle=document.createElement('h4');distributionTitle.textContent='All runs';
   const chart=document.createElement('div');chart.className='tower-chart';
   if(segments.length)chart.style.backgroundImage='conic-gradient('+segments.join(',')+')';
   const center=document.createElement('div');center.className='tower-chart-center';
   const totalValue=document.createElement('strong');totalValue.textContent=new Intl.NumberFormat().format(total);
   const totalLabel=document.createElement('span');totalLabel.textContent='Runs';
   center.append(totalValue,totalLabel);chart.append(center);
   const breakdown=document.createElement('div');breakdown.className='tower-breakdown';breakdown.append(chart,runGrid);
   distribution.append(distributionTitle,breakdown);
   const grid=document.createElement('div');grid.className='control-metrics';
   for(const [key,label] of Object.entries({jobs:'Tasks',plans:'Plans',schedules:'Schedules',artifacts:'App versions'})){
    const metric=document.createElement('article');const number=document.createElement('strong');number.textContent=String(data.counts[key]);const caption=document.createElement('p');caption.textContent=label;metric.append(number,caption);grid.append(metric);
   }
   const execution=document.createElement('div');execution.className='tower-execution';execution.append(distribution,performance);
   output.append(grid);
   const usage=data.assistant_usage;
   const usagePanel=document.createElement('section');usagePanel.className='assistant-usage';
   const usageTitle=document.createElement('h4');usageTitle.textContent='AI assistant daily usage';
   const usageText=document.createElement('p');usageText.textContent=usage.used+' of '+usage.limit+' requests used · '+usage.remaining+' remaining';
   const meter=document.createElement('progress');meter.max=usage.limit;meter.value=Math.min(usage.used,usage.limit);meter.setAttribute('aria-label','AI assistant daily allowance consumed');
   const reset=document.createElement('p');reset.textContent='Starts again '+new Intl.DateTimeFormat(undefined,{dateStyle:'medium',timeStyle:'short'}).format(usage.reset_at*1000);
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
   const activity=document.createElement('section');activity.className='tower-activity';
   const activityTitle=document.createElement('h4');activityTitle.textContent='Needs a look';
   activity.append(activityTitle);
   if(!data.attention_runs.length){
    const empty=document.createElement('p');empty.textContent='Nothing is running, waiting or failed.';activity.append(empty);
   }
   for(const row of data.attention_runs){
    const item=document.createElement('button');item.type='button';item.className='tower-activity-row';
    const information=document.createElement('span');
    const id=document.createElement('strong');id.textContent=readable(row.description);
    const steps=document.createElement('small');steps.textContent=row.step+(row.step===1?' step done':' steps done');
    information.append(id,steps);
    const state=document.createElement('span');state.className='run-state';state.dataset.status=row.status;state.textContent=row.status;
    item.append(information,state);item.onclick=()=>openRuns(row.status,row.id);
    activity.append(item);
   }
   const recentPanel=document.createElement('section');recentPanel.className='tower-recent';
   const recentTitle=document.createElement('h4');recentTitle.textContent='Recent work';
   const recentList=document.createElement('ul');
   renderRecentRuns(recentList);
   recentPanel.append(recentTitle,recentList);
   const built=data.built_agents||{total:0,active:0,paused:0,pending_approvals:0};
   const builtPanel=document.createElement('section');builtPanel.className='tower-recent tower-built-agents';
   const builtTitle=document.createElement('h4');builtTitle.textContent='Agents you built';
   const builtText=document.createElement('p');
   builtText.textContent=built.total?built.total+' agents ('+built.active+' active, '+built.paused+' paused). '+built.pending_approvals+' runs awaiting approval.':'No agents built yet.';
   const builtLink=document.createElement('a');builtLink.href='/agent-builder';builtLink.dataset.page='';builtLink.textContent=built.total?'Open your agents':'Build an agent';
   builtPanel.append(builtTitle,builtText,builtLink);
   details.append(activity,recentPanel,builtPanel);output.append(details,execution);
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
 const assistantPath='tenants/'+encodeURIComponent(tenant)+'/assistant';
 const hubStatus=$('hub-model-status');
 const hubModels=$('hub-model-list');
 const hubOpen=$('hub-open-assistant');
 hubModels.replaceChildren();
 hubOpen.hidden=true;
 hubStatus.textContent='Loading models…';
 api(assistantPath).then(config=>{
  if(g!==generation)return;
  const models=config.models||[];
  hubOpen.hidden=!config.enabled;
  hubStatus.textContent=config.enabled
   ?(models.length?'Ask a question in plain words and see how it answers.':'The assistant is not available right now. Try again later.')
   :'The assistant is turned off for this workspace.';
 }).catch(()=>{
  if(g!==generation)return;
  hubStatus.textContent='The assistant could not be reached. Try again later.';
 });
 hubOpen.onclick=()=>document.dispatchEvent(new Event('aadhi-open-assistant'));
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

const busyText={login:'Signing in…',register:'Creating your account…',forgot:'Sending…','reset-password':'Saving…'};
function form(id,action){
 $(id).addEventListener('submit',async e=>{
 e.preventDefault();const f=e.currentTarget,b=f.querySelector('button');
 if(b.disabled)return;
 // Show problems inside the form, next to the button that was pressed.
 let problem=f.querySelector('.form-error');
 if(!problem){problem=document.createElement('p');problem.className='form-error';problem.setAttribute('role','alert');b.before(problem);}
 problem.textContent='';
 const label=b.textContent;b.textContent=busyText[id]||label;
 b.disabled=true;f.setAttribute('aria-busy','true');
 try{await action(Object.fromEntries(new FormData(f)));f.reset();}catch(err){problem.textContent=err.message;}finally{b.textContent=label;b.disabled=false;f.removeAttribute('aria-busy');}
 });
}
document.addEventListener('aadhi-agent-draft',event=>{
 const description=$('description');
 if(!token){
  status.textContent='Sign in or create a free account to use this agent.';
  showAuthCard('login');
 }
 selectedAgent=event.detail.id;
 $('draft-agent').textContent='Selected agent: '+event.detail.name;
 description.placeholder=event.detail.example;
 if(event.detail.sample)description.value=event.detail.sample;

 if(token)description.focus();
});
form('register',async body=>{
 const invite=pendingInvite();
 const payload={email:body.email,password:body.password,accept_terms:body.accept_terms==='on'};
 if(!payload.accept_terms)throw Error('Please accept the terms of service and privacy policy.');
 if(invite)payload.invite_code=invite;else payload.tenant_name=body.tenant_name||null;
 rememberChoice=true;
 await api('register','POST',payload);
 if(invite)clearInvite();
 // Sign the new owner straight in instead of asking for the password again.
 try{
  const result=await api('login','POST',{email:body.email,password:body.password});token=result.access_token;
  storeToken(token);
  await openSession(false);
  if(location.pathname==='/workspace'&&!location.search.includes('install'))window.aadhiNavigate?.('/app');
 }catch{
  const login=$('login');
  showAuthCard('login');
  login.elements.email.value=body.email;
  login.elements.password.focus();
  status.textContent='Account created. Sign in to continue.';
 }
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
 // Accept the emailed link as well as the bare code.
 const raw=body.code.trim();const code=(raw.match(/[?&]invite=([A-Za-z0-9_-]+)/)||[])[1]||raw;
 const result=await api('invitations/redeem','POST',{code});
 await loadOrganizations(result.tenant_id);
 $('join-team').parentElement.open=false;
 announce('You joined the organization.');
 $('tenant').focus();
 await refresh();
});
const sessionKey='aadhi-session-token';
async function openSession(focus){
 await loadOrganizations();
 $('auth-forms').hidden=true;$('tenant-workspace').hidden=false;setSession(true);status.textContent='';if(focus)$('tenant').focus();await refresh();
}
// Opens the saved session. Only a refused session signs a person out (apiResponse does that); when Aadhi
// cannot be reached, for example during an update, it tries again and nobody has to sign in anew.
async function reopenSession(){
 const mine=token;
 document.body.dataset.opening='true';
 for(let wait=2;token===mine;wait=Math.min(wait*2,30)){
  try{await openSession(false);return;}
  catch(err){
   if(token!==mine||document.body.dataset.signedIn==='true')return;
   if(err.status&&err.status<500&&err.status!==429){reset();return;}
   $('session-opening').lastChild.textContent=' Aadhi cannot be reached just now. Trying again…';
   await new Promise(done=>setTimeout(done,wait*1000));
  }
 }
}
form('login',async body=>{
 rememberChoice=body.remember!==undefined||!$('login').elements.remember;
 const result=await api('login','POST',{email:body.email,password:body.password});token=result.access_token;
 storeToken(token);
 try{await openSession(true);}catch(err){reset();throw err;}
 const invite=pendingInvite();
 if(invite){
  try{const joined=await api('invitations/redeem','POST',{code:invite});clearInvite();await loadOrganizations(joined.tenant_id);await refresh();announce('You joined the organization.');}
  catch(e){announce('You are signed in, but the invitation could not be used: '+e.message);}
 }
 if(location.pathname==='/workspace'&&!location.search.includes('install'))window.aadhiNavigate?.('/app');
});
// Sign-in persistence. "Keep me signed in" keeps the session in this browser (all tabs, across restarts);
// otherwise it lasts for this tab. The server ends a session after 12 idle hours or 30 days, and
// every request renews it, so active people are never signed out mid-work.
let rememberChoice=true;
function storeToken(value){
 try{(rememberChoice?localStorage:sessionStorage).setItem(sessionKey,value);(rememberChoice?sessionStorage:localStorage).removeItem(sessionKey);}catch{}
}
function forgetToken(){try{sessionStorage.removeItem(sessionKey);localStorage.removeItem(sessionKey);}catch{}}
function savedToken(){try{return localStorage.getItem(sessionKey)||sessionStorage.getItem(sessionKey);}catch{return null;}}
let lastRenewal=Date.now();
async function renewSession(){
 if(!token||document.visibilityState==='hidden'||Date.now()-lastRenewal<5*60*1000)return;
 lastRenewal=Date.now();
 try{await api('session/refresh','POST');}catch{/* a 401 signs out through reset() */}
}
setInterval(renewSession,10*60*1000);
document.addEventListener('visibilitychange',()=>{if(document.visibilityState==='visible')void renewSession();});
addEventListener('storage',event=>{
 if(event.key!==sessionKey)return;
 if(!event.newValue&&token){token=null;reset();status.textContent='Signed out in another tab.';}
 else if(event.newValue&&!token){token=event.newValue;void reopenSession();}
});

// Links from email: ?verify=<token> confirms the address, ?invite=<code> joins a team.
const params=new URLSearchParams(location.search);
const inviteKey='aadhi-invite-code';
function pendingInvite(){try{return sessionStorage.getItem(inviteKey)||'';}catch{return '';}}
function clearInvite(){try{sessionStorage.removeItem(inviteKey);}catch{}const box=$('invite-info');if(box)box.hidden=true;$('register').classList.remove('joining');}
function cleanUrl(...keys){const url=new URL(location.href);for(const k of keys)url.searchParams.delete(k);history.replaceState(null,'',url.pathname+(url.search||'')+url.hash);}
if(params.get('invite')){
 try{sessionStorage.setItem(inviteKey,params.get('invite'));}catch{}
 cleanUrl('invite');
}
async function showInvite(){
 const code=pendingInvite();if(!code)return;
 try{
  const info=await api('invitations/peek','POST',{code});
  const box=$('invite-info');
  box.querySelector('p').textContent='You are invited to join '+info.organization+' as '+info.role+'. '+(info.has_account?'Sign in with '+info.email+' to accept.':'Create your account with '+info.email+' to accept; you will not need to set up a new organization.');
  box.hidden=false;
  if(token){
   const joined=await api('invitations/redeem','POST',{code});clearInvite();await loadOrganizations(joined.tenant_id);await refresh();announce('You joined '+info.organization+'.');return;
  }
  const form=info.has_account?$('login'):$('register');
  showAuthCard(info.has_account?'login':'register');
  form.elements.email.value=info.email;
  if(!info.has_account)$('register').classList.add('joining');
  form.elements.password.focus();
 }catch(e){clearInvite();announce('Invitation: '+e.message);}
}
// One form at a time. "Sign in" and "Create account" buttons anywhere on the site open the right one.
document.addEventListener('click',event=>{
 const open=event.target.closest('[data-auth-open]');if(!open)return;
 if(document.body.dataset.page!=='/workspace')window.aadhiNavigate?.('/workspace');
 const from=$('login').hidden?$('register'):$('login');
 const typed=from.elements.email.value;
 showAuthCard(open.dataset.authOpen);
 if(typed&&!$(open.dataset.authOpen).elements.email.value)$(open.dataset.authOpen).elements.email.value=typed;
});
// Says how many characters are still missing while the new password is typed.
{
 const field=$('register').elements.password,hint=$('registration-password-hint'),text=hint.textContent;
 const count=()=>{const left=12-field.value.length;hint.textContent=!field.value?text:left>0?left+(left===1?' more character':' more characters'):'Good, that is long enough.';hint.dataset.ok=String(Boolean(field.value)&&left<=0);};
 field.addEventListener('input',count);$('register').addEventListener('reset',()=>setTimeout(count));
}
// Let people check what they typed: one "Show password" box for each form that has a password.
for(const id of ['login','register','reset-password']){
 const card=$(id),fields=[...card.querySelectorAll('input[type=password]')];
 const row=document.createElement('label');row.className='auth-check';
 const box=document.createElement('input');box.type='checkbox';
 const show=on=>{for(const field of fields)field.type=on?'text':'password';};
 box.addEventListener('change',()=>show(box.checked));
 card.addEventListener('submit',()=>show(false));card.addEventListener('reset',()=>show(false));
 row.append(box,' Show password');fields.at(-1).closest('label').after(row);
}
// Forgot password: request a link by email, then set a new password from ?reset=<token>.
function showAuthCard(id){
 for(const card of ['login','register','forgot','reset-password'])$(card).hidden=card!==id;
 for(const tab of document.querySelectorAll('.auth-switch [data-auth-open]'))tab.setAttribute('aria-pressed',String(tab.dataset.authOpen===id));
 const first=$(id).querySelector('input:not([type=hidden])');if(first)first.focus();
}
$('forgot-open').addEventListener('click',()=>{$('forgot').elements.email.value=$('login').elements.email.value;$('forgot').querySelector('.auth-note').textContent='';showAuthCard('forgot');});
for(const back of document.querySelectorAll('[data-auth-back]'))back.addEventListener('click',()=>showAuthCard('login'));
form('forgot',async body=>{
 const email=body.email.trim();
 await api('password/forgot','POST',{email});
 $('forgot').querySelector('.auth-note').textContent='If '+email+' has an Aadhi account, a reset link is on its way. Check your inbox and spam folder.';
});
form('reset-password',async body=>{
 if(body.password!==body.confirm)throw Error('The two passwords do not match.');
 const result=await api('password/reset','POST',{token:body.token,password:body.password});
 showAuthCard('login');$('login').elements.email.value=result.email;$('login').elements.password.focus();
 status.textContent='Password updated. Sign in with your new password.';
});
if(params.get('reset')){
 const code=params.get('reset');cleanUrl('reset');
 forgetToken();
 api('password/reset/peek','POST',{token:code}).then(info=>{
  $('reset-password').elements.token.value=code;
  $('reset-password').querySelector('.reset-for').textContent='Choose a new password for '+info.email+'.';
  showAuthCard('reset-password');
 }).catch(e=>{status.textContent=e.message;showAuthCard('forgot');});
}
if(params.get('signup')){cleanUrl('signup');showAuthCard('register');}
if(params.get('forgot')){cleanUrl('forgot');showAuthCard('forgot');}
if(params.get('verify')){
 const code=params.get('verify');cleanUrl('verify');
 api('verify-email','POST',{token:code}).then(()=>{
  announce('Email confirmed. Thank you.');
  document.dispatchEvent(new Event('aadhi-account-changed'));
  }).catch(e=>announce(e.message));
}
(async()=>{
 // Opened from the workspace on an agent address: redeem the one-time sign-in code from the URL fragment.
 const handoff=location.hash.match(/aadhi-handoff=([A-Za-z0-9_-]{20,100})/);
 if(handoff&&!token){
  history.replaceState(null,'',location.pathname+location.search);
  try{const result=await api('session/handoff/redeem','POST',{code:handoff[1]});token=result.access_token;rememberChoice=false;storeToken(token);await openSession(false);return;}
  catch(err){token=null;status.textContent=err.message||'Sign in to continue.';}
 }
 const saved=savedToken();
 if(saved&&!token){
  rememberChoice=(()=>{try{return Boolean(localStorage.getItem(sessionKey));}catch{return false;}})();
  token=saved;
  await reopenSession();
 }
 await showInvite();
})();
form('draft',async body=>{const tenant=$('tenant').value;if(!tenant)throw Error('Select an organization');const draft=await api('tenants/'+encodeURIComponent(tenant)+'/jobs','POST',body);
 if(selectedAgent)draftAgents.set(draft.id,selectedAgent);
 selectedAgent='';$('draft-agent').textContent='';$('description').placeholder='Describe the work you want to do';await refresh();});
$('tenant').addEventListener('change',()=>refresh().catch(e=>status.textContent=e.message));
$('logout').addEventListener('click',async()=>{try{await api('logout','POST');reset();}catch(e){reset();status.textContent='You are signed out on this device.';}});

const factoryPage=document.querySelector('#application-page');
const factorySections=factoryPage.querySelectorAll('.factory-navigation [data-factory-section]');
const factoryTemplates={
 CRM:['SalesDesk CRM','A sales CRM: companies with industry and city, contacts linked to companies, leads with source and status, opportunities with value, stage (lead, qualified, proposal, negotiation, won, lost) and expected close date on a kanban board, activities (calls, meetings, emails) with due dates, and a dashboard of pipeline value, win rate and deals closing this month.'],
 ERP:['OpsCore ERP','An ERP for a small manufacturer: suppliers, items with SKU, category, unit cost and reorder level, purchase orders with supplier, amount, status (draft, approved, received, closed) and due date, sales orders with customer, amount and status, invoices with due date and payment status, and a dashboard of stock value, open purchase orders, receivables and orders by month.'],
 Helpdesk:['ServiceHub','A helpdesk: customers, tickets with subject, priority (low, medium, high, urgent), status (new, open, waiting, resolved), assigned agent, SLA due date and channel on a kanban board, agents with team, knowledge articles with category, and a dashboard of open tickets, SLA breaches and tickets by priority.'],
 Analytics:['InsightBoard','A business analytics app: data sources with type and refresh schedule, KPIs with target, actual and owner, monthly results per KPI with month and value, reports with audience and frequency, and a dashboard of KPIs on target, results by month and KPIs by owner.'],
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
 const [name,requirement]=factoryTemplates[template.dataset.factoryTemplate];
 navigate('/builder');
 document.dispatchEvent(new CustomEvent('aadhi-builder-idea',{detail:{name,requirement}}));
 window.scrollTo(0,0);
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
