const apiBase=()=>{try{for(const w of [window,window.parent,window.top]){try{if(w&&w.TMP_API_BASE)return String(w.TMP_API_BASE).replace(/\/+$/,'')}catch(e){}}const m=document.querySelector('meta[name="tmp-api"]');if(m&&m.content)return m.content.replace(/\/+$/,'');const u=new URL(document.baseURI);if(/^https?:$/.test(u.protocol))return u.origin;if(u.protocol==='file:')return 'http://localhost:8787'}catch(e){}return ''};
async function fromApi(){const b=apiBase();if(!b)throw new Error('no api');const j=await get(b+'/api/threats?days=90',8000);if(!j||!Array.isArray(j.items)||!j.status)throw new Error('bad api');return j}
async function loadDirect(k){let it=[],live=false;try{it=(await SRC[k].fetch()).filter(x=>x.d);live=it.length>0}catch(e){}if(!live)it=SRC[k].sample();return{it,live}}
async function loadAll(){const out={items:[],status:{},backend:false};let api=null;try{api=await fromApi();out.backend=true}catch(e){}
await Promise.all(Object.keys(SRC).map(async k=>{const st=api&&api.status[k];let it=[],live=false;
if(st&&st.count>0){it=api.items.filter(x=>x.type===k).map(x=>Object.assign({},x,{d:pd(x.d)})).filter(x=>x.d);live=!!st.live&&it.length>0}
if(!it.length){const r=api?{it:SRC[k].sample(),live:false}:await loadDirect(k);it=r.it;live=r.live}
out.status[k]={live,count:it.length,name:SRC[k].name,href:SRC[k].href,lastSuccess:st?st.lastSuccess:null};out.items.push(...it)}));
out.items.sort((a,b)=>b.d-a.d);return out}
