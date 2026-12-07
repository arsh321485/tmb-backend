'use strict';
// Builds the new regulator pop-up script from the original export + src/regulators.json.
const fs = require('fs'), path = require('path');
module.exports = function buildPopup() {
  const d = __dirname;
  const orig = fs.readFileSync(path.join(d, 'popup.orig.js'), 'utf8');
  const regs = fs.readFileSync(path.join(d, '..', 'src', 'regulators.json'), 'utf8');
  const tz = fs.readFileSync(path.join(d, 'tz.json'), 'utf8');
  const a = orig.indexOf('const M='), b = orig.indexOf('const css=');
  const head = fs.readFileSync(path.join(d, 'popup-head.js'), 'utf8').replace('__REGS__', () => regs.replace(/<\//g, '<\\/')).replace('__TZ__', () => tz);
  let tail = orig.slice(b);
  const rep = (from, to) => { if (!tail.includes(from)) throw new Error('pop-up changed upstream, missing: ' + from.slice(0, 60)); tail = tail.split(from).join(to); };
rep("let cur='GL',how='none',all=false;","let cur=G,how='none',all=false;");
rep("const opts=Object.keys(R).map(k=>`<option value=\"${k}\">${R[k].n}</option>`).join('');",
 "const keys=Object.keys(R);const opts=keys.filter(k=>R[k].region).sort((x,y)=>x===G?-1:y===G?1:0).concat(keys.filter(k=>!R[k].region).sort((x,y)=>R[x].n.localeCompare(R[y].n))).map(k=>`<option value=\"${k}\">${R[k].n}</option>`).join('');");
rep("const lede=cur==='GL'?","const lede=cur===G?");
rep("<small>Examples for guidance only, not legal advice. Confirm the requirements that apply to you with your compliance team.</small>","<small>Examples for guidance only, not legal advice. Confirm the requirements that apply to you with your compliance team.${attr&&det?` Location by <a href='https://db-ip.com' target='_blank' rel='noopener' style='color:inherit'>DB-IP</a>.`:''}</small>");
rep("`${det?'We’ve detected your location as':'Showing requirements for'} <b>${c.n}</b>. Below are example regulatory expectations and how TestMyPlan helps you stay compliant.`",
 "`${det?(detC&&detC!==cur?`We’ve detected your location as <b>${cname(detC)}</b>, which follows the rules of`:'We’ve detected your location as'):'Showing requirements for'} <b>${c.n}</b>. Below are example regulatory expectations and how TestMyPlan helps you stay compliant.`");
rep("const label=k=>{pill.classList.toggle('solo',k==='GL');pill.innerHTML=k==='GL'?'Compliance'","const label=k=>{pill.classList.toggle('solo',k===G);pill.innerHTML=k===G?'Compliance'");
  const out = orig.slice(0, a) + head + tail;
  if (/'GL'/.test(out)) throw new Error('GL key left in pop-up');
  new Function(out);   // syntax check
  return out;
};
