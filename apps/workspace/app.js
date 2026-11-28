const root=document.documentElement;
const theme=document.querySelector('#theme');
theme.addEventListener('click',()=>{root.dataset.theme=root.dataset.theme==='dark'?'light':'dark';});
const search=document.querySelector('#search'), status=document.querySelector('#status'), grid=document.querySelector('#agents');
let agents=[];
function render(){
 const q=search.value.toLowerCase();
 const matches=agents.filter(a=>JSON.stringify(a).toLowerCase().includes(q));
 status.textContent=matches.length+' of '+agents.length+' registered roles';
 grid.replaceChildren();
 for(const a of matches){
  const card=document.createElement('article');card.className='agent';
  for(const [tag,value] of [['small',a.category||'Agent'],['h3',a.name||a.id],['p','Status: '+(a.status||'planned')]]){
   const el=document.createElement(tag);el.textContent=value;card.append(el);
  }grid.append(card);
 }
}
search.addEventListener('input',render);
fetch('/api/agents').then(r=>{if(!r.ok)throw Error('Request failed');return r.json()}).then(data=>{agents=Array.isArray(data)?data:data.agents;if(!Array.isArray(agents))throw Error('Invalid catalogue');render()}).catch(()=>{status.textContent='Catalogue unavailable. Reload to retry.'});
