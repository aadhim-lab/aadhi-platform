// Shared behaviour for the public Aadhi sites (aadhi.online and aadhi.shop).
(function(){
 const host=location.hostname;
 const prod=/(^|\.)aadhi\.(online|shop)$/.test(host);
 // Off the production domains (local, staging), keep links on the current origin.
 if(!prod){
  document.querySelectorAll('a[href^="https://aadhi.online"],a[href^="https://aadhi.shop"]').forEach(a=>{
   const url=new URL(a.href);
   const path=url.hostname==='aadhi.shop'?'/shop'+(url.pathname==='/'?'':url.pathname):url.pathname;
   a.setAttribute('href',path+url.search+url.hash);
  });
 }
 window.aadhiWorkspace=host.endsWith('aadhi.shop')?'https://aadhi.online':'';

 const toggle=document.querySelector('.menu-toggle');
 const menu=document.getElementById('menu');
 if(toggle&&menu){
  toggle.addEventListener('click',()=>{
   const open=menu.classList.toggle('open');
   toggle.setAttribute('aria-expanded',String(open));
  });
  menu.addEventListener('click',e=>{if(e.target.closest('a')){menu.classList.remove('open');toggle.setAttribute('aria-expanded','false');}});
 }

 async function submitRequest(form,kind,extra){
  const msg=form.querySelector('.form-msg');
  const data=Object.fromEntries(new FormData(form).entries());
  const missing=[...form.querySelectorAll('[required]')].find(el=>!el.value.trim());
  if(missing){msg.className='form-msg err';msg.textContent='Please fill in '+(missing.closest('label')?.firstChild?.textContent.trim()||'the required fields')+'.';missing.focus();return;}
  const email=form.querySelector('[name=email]');
  if(email&&!email.checkValidity()){msg.className='form-msg err';msg.textContent='Enter a valid work email.';email.focus();return;}
  const button=form.querySelector('button[type=submit]');
  button.disabled=true;msg.className='form-msg';msg.textContent='Sending…';
  try{
   const r=await fetch('/api/access-requests',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({...data,kind,...(extra||{})})});
   if(r.status===429)throw Error('Too many requests. Please try again in a few minutes.');
   if(!r.ok){const b=await r.json().catch(()=>({}));throw Error(typeof b.detail==='string'?b.detail:'Please check the form and try again.');}
   form.reset();msg.className='form-msg ok';msg.textContent='Thank you. We have your request and will be in touch within one business day.';
  }catch(e){msg.className='form-msg err';msg.textContent=e.message||'Something went wrong. Please try again.';}
  finally{button.disabled=false;}
 }
 window.aadhiSubmitRequest=submitRequest;
 const demo=document.getElementById('demo-form');
 if(demo&&/[?&]interest=quote/.test(location.search))demo.elements.interest.value='Request for quote';
 if(demo)demo.addEventListener('submit',e=>{e.preventDefault();submitRequest(demo,'demo');});
})();

// /privacy, /data-policy, /terms, /refunds and /acceptable-use all serve the policies page: open the right section.
(function(){
  var sections={'/privacy':'privacy','/data-policy':'data','/terms':'terms','/refunds':'refunds','/acceptable-use':'acceptable-use'};
  var id=sections[location.pathname];
  if(id&&!location.hash){var el=document.getElementById(id);if(el)el.scrollIntoView();}
})();
