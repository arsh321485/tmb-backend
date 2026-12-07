const DATA=__REGS__;
const M=DATA.modules,ISO=DATA.iso,G=DATA.global,R=DATA.countries,AL=DATA.alias;
const TZB=__TZ__;const TZ={};for(const c in TZB)TZB[c].forEach(z=>TZ[z]=c);
const norm=c=>{c=(c||'').toUpperCase();if(R[c]&&!R[c].region)return c;if(AL[c]&&R[AL[c]])return AL[c];return null};
let rn;try{rn=new Intl.DisplayNames(['en'],{type:'region'})}catch(e){}
const cname=c=>{if(R[c]&&!R[c].region)return R[c].n;try{return rn?rn.of(c):c}catch(e){return c}};
function fromTZ(){try{const z=Intl.DateTimeFormat().resolvedOptions().timeZone||'';const c=TZ[z];if(c)return{c,k:norm(c)}}catch(e){}return null}
const apiBase=()=>{try{for(const w of [window,window.parent,window.top]){try{if(w&&w.TMP_API_BASE)return String(w.TMP_API_BASE).replace(/\/+$/,'')}catch(e){}}const m=document.querySelector('meta[name="tmp-api"]');if(m&&m.content)return m.content.replace(/\/+$/,'');const u=new URL(document.baseURI);if(/^https?:$/.test(u.protocol))return u.origin;if(u.protocol==='file:')return 'http://localhost:8787'}catch(e){}return ''};
async function jget(url,ms){const c=new AbortController();const t=setTimeout(()=>c.abort(),ms);try{const r=await fetch(url,{signal:c.signal});if(!r.ok)throw new Error(r.status);return await r.json()}finally{clearTimeout(t)}}
let detC=null,attr=false;
async function detect(){
const b=apiBase();
if(b){try{const j=await jget(b+'/api/geo',3000);if(j&&j.regulators&&j.key&&R[j.key])R[j.key]=Object.assign({},R[j.key],j.regulators);if(j&&j.source==='ip-database')attr=true;if(j&&j.country){const k=norm(j.country)||j.key;if(k&&R[k]){detC=j.country;return{k,how:'ip'}}}}catch(e){}}
try{const j=await jget('https://ipapi.co/json/',2500);const c=(j.country_code||j.country||'').toUpperCase();const k=norm(c);if(k){detC=c;return{k,how:'ip'}}}catch(e){}
const t=fromTZ();if(t&&t.k){detC=t.c;return{k:t.k,how:'tz'}}return{k:G,how:'none'}}
