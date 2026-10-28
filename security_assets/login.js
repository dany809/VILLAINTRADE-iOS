'use strict';
const form=document.getElementById('loginForm');
const feedback=document.getElementById('feedback');
form.addEventListener('submit',async e=>{
 e.preventDefault();feedback.textContent='Authenticating…';
 const button=form.querySelector('button');button.disabled=true;
 try {
  const response=await fetch('/secure/login',{method:'POST',cache:'no-store',headers:{'Content-Type':'application/json'},body:JSON.stringify({password:document.getElementById('password').value,totp:document.getElementById('totp').value})});
  if(!response.ok){feedback.textContent=response.status===429?'Too many attempts. Try again later.':response.status===503?'Setup required: run setup_security.py on the PC.':'Incorrect password or code.';return;}
  document.getElementById('password').value='';document.getElementById('totp').value='';location.replace('/ui/index.html');
 }catch(_){feedback.textContent='Local secure server is unavailable.';}finally{button.disabled=false;}
});
