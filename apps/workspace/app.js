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
   const action=document.createElement('a');action.href='#account';action.textContent='Try in workspace';action.className='agent-action';
   action.setAttribute('aria-label','Try '+(a.name||a.id));
   action.onclick=()=>{
    document.dispatchEvent(new CustomEvent('aadhi-agent-draft',{detail:'Use agent '+a.id+' ('+(a.name||a.id)+').\n\nDescribe the task and include the required inputs: '}));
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

function showProduct(){
 const browser=location.hash==='#ai-browser';
 document.querySelector('#ai-browser').hidden=!browser;
 for(const id of ['overview','account','catalogue']){
  document.getElementById(id).hidden=browser;
 }
 for(const link of document.querySelectorAll('nav a')){
  if(link.hash===(location.hash||'#overview'))link.setAttribute('aria-current','location');
  else link.removeAttribute('aria-current');
 }
}
window.addEventListener('hashchange',showProduct);
showProduct();
