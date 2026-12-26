const root=document.documentElement;
const theme=document.querySelector('#theme');
const themeKey='aadhi-workspace-theme';
function applyTheme(value){
 root.dataset.theme=value;
 theme.setAttribute('aria-pressed',String(value==='dark'));
}
let savedTheme;
try{savedTheme=localStorage.getItem(themeKey);}catch{}
applyTheme(savedTheme==='light'?'light':'dark');
theme.addEventListener('click',()=>{
 const value=root.dataset.theme==='dark'?'light':'dark';
 applyTheme(value);
 try{localStorage.setItem(themeKey,value);}catch{}
});
const pages={'/guide':'guide-page','/social':'social-page','/videos':'videos-page','/billing':'billing-page','/security':'security-page','/admin':'admin-page','/':'overview','/overview':'overview','/marketplace':'marketplace-page','/agent-tower':'agent-tower-page','/app':'dashboard-page','/actions':'actions-page','/home-legacy':'workspace-home','/tasks-legacy':'task-page','/runs-legacy':'run-page','/ai-hub':'ai-hub','/workspace':'account','/agents':'catalogue','/browser-legacy':'ai-browser','/tasks':'tasks-page','/runs':'monitor-page','/applications':'application-page','/team':'team-page','/erp':'erp-page','/builder':'builder-page','/agent-builder':'agent-builder-page','/my-agents':'my-agents-page','/demo-agents':'demo-agents-page','/orchestration':'orchestration-page','/integrations':'integrations-page'};
const productRoutes={'/browser':'/app','/dashboard':'/app','/connectors':'/integrations','/control-tower':'/workspace','/automation':'/tasks','/factory':'/applications','/settings':'/team'};
const privatePages=new Set(['/guide','/social','/videos','/billing','/security','/admin','/actions','/erp','/builder','/agent-builder','/my-agents','/demo-agents','/orchestration','/marketplace','/agent-tower','/app','/ai-hub','/tasks','/runs','/applications','/team','/integrations']);
const legacy={'#overview':'/','#account':'/workspace','#catalogue':'/agents','#ai-browser':'/browser'};
function showProduct(){
 const requested=legacy[location.hash]||productRoutes[location.pathname]||location.pathname;
 const signedIn=document.body.dataset.signedIn==='true';
 const path=privatePages.has(requested)&&!signedIn?'/workspace':requested;
 document.body.dataset.page=path;
 const visible=/^\/agents\/\d+$/.test(path)?pages['/agents']:(pages[path]||pages['/']);
 for(const id of Object.values(pages))document.getElementById(id).hidden=id!==visible;
 document.dispatchEvent(new CustomEvent('aadhi-route',{detail:{path,signedIn}}));
}
window.aadhiNavigate=path=>navigate(path);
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

// Arriving from the public site with ?signup=1 focuses the create-organization form.
if(new URLSearchParams(location.search).get('signup')==='1'){
 const register=document.getElementById('register');
 if(register&&!register.closest('[hidden]')){register.scrollIntoView({block:'center'});register.querySelector('input')?.focus();}
}
