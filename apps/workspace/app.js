const root=document.documentElement;
const theme=document.querySelector('#theme');
const themeKey='aadhi-workspace-theme';
function applyTheme(value){
 root.dataset.theme=value;
 theme.setAttribute('aria-pressed',String(value==='dark'));
}
let savedTheme;
try{savedTheme=localStorage.getItem(themeKey);}catch{}
applyTheme(savedTheme==='dark'||savedTheme==='light'?savedTheme:
 (window.matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light'));
theme.addEventListener('click',()=>{
 const value=root.dataset.theme==='dark'?'light':'dark';
 applyTheme(value);
 try{localStorage.setItem(themeKey,value);}catch{}
});
const search=document.querySelector('#search'), status=document.querySelector('#status'), grid=document.querySelector('#agents');
let agents=[];
let supported=new Set();
function render(){
 const q=search.value.toLowerCase();
 const matches=agents.filter(a=>JSON.stringify(a).toLowerCase().includes(q));
 status.textContent=matches.length+' of '+agents.length+' registered roles';
 grid.replaceChildren();
 for(const a of matches){
  const card=document.createElement('article');card.className='agent';
  const runnable=supported.has(String(a.id));
  card.dataset.available=String(runnable);
  for(const [tag,value] of [['small',a.category||'Agent'],['h3',a.name||a.id],['p',runnable?'Available for approved runs':'Planned capability']]){
   const el=document.createElement(tag);el.textContent=value;card.append(el);
  }
  if(runnable){
   const action=document.createElement('a');action.href=document.body.dataset.signedIn==='true'?'/tasks':'/workspace';action.dataset.page='';action.textContent='Try in workspace';action.className='agent-action';
   action.setAttribute('aria-label','Try '+(a.name||a.id));
   action.onclick=event=>{
    event.preventDefault();
    navigate(document.body.dataset.signedIn==='true'?'/tasks':'/workspace');
    const examples={'55':'{"records":[{"sales":10}],"columns":["sales"]}','56':'[10, 20, 30]','57':'{"history":[10,20,30],"periods":2}'};
    document.dispatchEvent(new CustomEvent('aadhi-agent-draft',{detail:{id:String(a.id),name:a.name||a.id,example:examples[a.id]||'Describe the task and the result you expect'}}));
   };
   card.append(action);
  }
  grid.append(card);
 }
}
search.addEventListener('input',render);
fetch('/api/agents').then(r=>{if(!r.ok)throw Error('Request failed');return r.json()}).then(data=>{agents=Array.isArray(data)?data:data.agents;if(!Array.isArray(agents))throw Error('Invalid catalogue');render()}).catch(()=>{status.textContent='Catalogue unavailable. Reload to retry.'});

fetch('/api/agents/capabilities').then(r=>{if(!r.ok)throw Error();return r.json();})
 .then(data=>{supported=new Set(data.supported);if(agents.length)render();}).catch(()=>{});

const pages={'/':'overview','/workspace':'account','/agents':'catalogue','/browser':'ai-browser','/tasks':'task-page','/runs':'run-page','/applications':'application-page','/team':'team-page'};
const privatePages=new Set(['/tasks','/runs','/applications','/team']);
const legacy={'#overview':'/','#account':'/workspace','#catalogue':'/agents','#ai-browser':'/browser'};
function showProduct(){
 const requested=legacy[location.hash]||location.pathname;
 const signedIn=document.body.dataset.signedIn==='true';
 const path=privatePages.has(requested)&&!signedIn?'/workspace':requested;
 const visible=pages[path]||pages['/'];
 for(const id of Object.values(pages))document.getElementById(id).hidden=id!==visible;
 for(const link of document.querySelectorAll('nav a')){
  if(link.hasAttribute('data-auth'))link.hidden=!signedIn;
  if(link.getAttribute('href')===path)link.setAttribute('aria-current','page');
  else link.removeAttribute('aria-current');
 }
}
function navigate(path){
 if(location.pathname!==path||location.hash)history.pushState(null,'',path);
 showProduct();
 window.scrollTo(0,0);
}
document.addEventListener('click',event=>{
 const link=event.target.closest('a[data-page]');
 if(!link||event.defaultPrevented||event.metaKey||event.ctrlKey||event.shiftKey||event.altKey||event.button!==0)return;
 event.preventDefault();navigate(link.getAttribute('href'));
});
window.addEventListener('popstate',showProduct);
window.addEventListener('hashchange',showProduct);
document.addEventListener('aadhi-session',showProduct);
showProduct();
