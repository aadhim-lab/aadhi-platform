// Aadhi Marketplace (aadhi.shop): catalogue, search, details, install hand-off and early-access requests.
(function(){
 const $=id=>document.getElementById(id);
 const icons={};
 document.getElementById('icons').content.querySelectorAll('i').forEach(i=>icons[i.dataset.icon]=i.innerHTML);
 const catIcon={'ERP':'erp','Website':'code','Productivity':'flow','CRM':'crm','E-commerce':'cart','Education':'edu','Healthcare':'health','IoT/Industrial':'iot','Drone/Geospatial':'drone','Developer Tools':'code','App templates':'code','Integrations':'flow','Trading':'crm'};
 let data={categories:[],packages:[]};
 let state={cat:'',q:'',status:''};
 const el=(tag,attrs={},...kids)=>{const n=document.createElement(tag);for(const[k,v]of Object.entries(attrs)){if(k==='class')n.className=v;else if(k==='html')n.innerHTML=v;else n.setAttribute(k,v);}kids.flat().forEach(k=>n.append(k));return n;};
 const installUrl=p=>(window.aadhiWorkspace||'')+'/marketplace?install='+encodeURIComponent(p.id);

 function readHash(){const m=location.hash.match(/cat=([^&]+)/);state.cat=m?decodeURIComponent(m[1]):'';}
 function renderCats(){
  const nav=$('cats');nav.replaceChildren();
  const all=[['','All solutions',data.packages.length],...data.categories.map(c=>[c,c,data.packages.filter(p=>p.category===c).length])];
  all.forEach(([value,label,n])=>{
   const b=el('button',{type:'button','aria-pressed':String(state.cat===value)},el('span',{},label),el('small',{},String(n)));
   b.addEventListener('click',()=>{state.cat=value;history.replaceState(null,'',value?'#cat='+encodeURIComponent(value):location.pathname);render();});
   nav.append(b);
  });
 }
 function card(p){
  const live=p.status==='available';
  const head=el('header',{},el('span',{class:'icon',html:icons[p.id==='ai-browser'?'browser':(catIcon[p.category]||'shop')]}),el('span',{class:'tag '+(live?'live':'preview')},live?'Live':'Preview'));
  const details=el('button',{class:'btn btn-sm',type:'button'},'Details');
  details.addEventListener('click',()=>openDetail(p));
  const actions=el('div',{class:'actions'},details,live?el('a',{class:'btn btn-gold btn-sm',href:installUrl(p)},'Install'):el('button',{class:'btn btn-sm',type:'button'},'Request access'));
  if(!live)actions.lastChild.addEventListener('click',()=>openDetail(p,true));
  return el('article',{class:'card pkg'},head,el('h3',{},p.name),el('p',{class:'meta'},`${p.kind} · ${p.category} · v${p.version} · Aadhi`),el('p',{},p.summary),actions);
 }
 function render(){
  renderCats();
  const q=state.q.trim().toLowerCase();
  const list=data.packages.filter(p=>(!state.cat||p.category===state.cat)&&(!state.status||p.status===state.status)&&(!q||[p.name,p.summary,p.category,p.kind,...p.features].join(' ').toLowerCase().includes(q)));
  list.sort((a,b)=>(a.status==='available'?0:1)-(b.status==='available'?0:1));
  $('count').textContent=`${list.length} ${list.length===1?'package':'packages'}${state.cat?' in '+state.cat:''}`;
  const box=$('pkgs');box.replaceChildren();
  if(!list.length){box.append(el('p',{class:'empty'},'Nothing matches yet. Try another search or category.'));return;}
  list.forEach(p=>box.append(card(p)));
 }
 function openDetail(p,access){
  const live=p.status==='available';
  $('d-title').textContent=p.name;
  const tag=$('d-tag');tag.className='tag '+(live?'live':'preview');tag.textContent=live?'Live':'Preview';
  $('d-summary').textContent=p.summary;
  $('d-features').replaceChildren(...p.features.map(f=>el('li',{},el('span',{html:icons.check}),el('span',{},f))));
  $('d-kind').textContent=p.kind;$('d-cat').textContent=p.category;$('d-ver').textContent=p.version;$('d-req').textContent=p.requirements;$('d-sup').textContent=p.support;
  const acts=$('d-actions');acts.replaceChildren();
  const form=$('access-form');form.hidden=live;form.dataset.pkg=p.id;form.querySelector('.form-msg').textContent='';
  if(live){acts.append(el('a',{class:'btn btn-gold',href:installUrl(p)},'Install to my workspace'),el('a',{class:'btn',href:(window.aadhiWorkspace||'')+p.route},'Open in workspace'));}
  const dlg=$('detail');dlg.showModal();
  if(access)form.querySelector('input').focus();
 }
 $('detail').addEventListener('click',e=>{if(e.target.matches('[data-close]')||e.target===e.currentTarget)e.currentTarget.close();});
 $('access-form').addEventListener('submit',e=>{e.preventDefault();window.aadhiSubmitRequest(e.currentTarget,'early_access',{interest:e.currentTarget.dataset.pkg});});
 $('q').addEventListener('input',e=>{state.q=e.target.value;render();});
 $('status').addEventListener('change',e=>{state.status=e.target.value;render();});
 window.addEventListener('hashchange',()=>{readHash();render();});
 readHash();
 fetch('/api/marketplace/packages').then(r=>{if(!r.ok)throw 0;return r.json();}).then(d=>{data=d;render();})
  .catch(()=>{$('pkgs').replaceChildren(el('p',{class:'empty'},'The catalogue could not be loaded. Please refresh the page.'));});
})();
