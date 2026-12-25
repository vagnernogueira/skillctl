"""Standalone, offline viewer. All collected strings are rendered as text."""
import json


def render(docs):
    return PAGE.replace("__DATA__", json.dumps(docs, ensure_ascii=True).replace("<", "\\u003c"))


PAGE = r"""<!doctype html>
<html lang="pt-BR"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Instruções dos agentes · skillctl</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f4f6fa;color:#192640;font:15px 'Segoe UI',system-ui,sans-serif}
header{background:#14223e;color:white}header div,main{max-width:1280px;margin:auto;padding:0 38px}
header div,.flex,nav,.title{display:flex;align-items:center;gap:14px;flex-wrap:wrap}
header div{height:64px}header b{font:700 21px Consolas,monospace;letter-spacing:-.6px}header small{color:#cad3e7}
.logo{font:bold 17px Consolas,monospace;background:#64ebcf;color:#14223e;border-radius:7px;padding:6px 8px}
.right{margin-left:auto}main{padding-bottom:40px}.title{margin:30px 0 23px}h1{font-size:31px;letter-spacing:-1px;margin:0 0 5px}
p{margin:5px 0;color:#5b6981;line-height:1.5}h2{font-size:18px;letter-spacing:-.3px;margin:0}small{font-size:13px}
.cards{display:grid;grid-template-columns:repeat(4,1fr);gap:16px}
article,section{background:white;border:1px solid #dce2ee;border-radius:13px;box-shadow:0 2px 3px #1a2a5004}
article{padding:17px 21px;position:relative}article strong{font-size:31px;display:block;line-height:1.4;letter-spacing:-1px}
article small,.muted{color:#5b6981}article b{font-size:14px;font-weight:600;color:#435474}
article i{position:absolute;right:17px;top:17px;color:#3858c8;background:#edf1ff;padding:8px;border-radius:10px;display:flex}
svg{width:21px;height:21px;fill:none;stroke:currentColor;stroke-width:1.7;stroke-linecap:round;stroke-linejoin:round}
nav{gap:25px;border-bottom:1px solid #d8dfec;margin:18px 0 20px}
button,select{font:inherit;color:inherit;cursor:pointer;background:white;border:1px solid #d6dfef;border-radius:7px;padding:8px 12px}
button:hover,select:hover{background:#eef3ff}nav button{padding:13px 2px;background:none;border:0;border-bottom:3px solid transparent;border-radius:0;font-weight:600;color:#647089}
nav button.active{color:#304fca;border-color:#405edc}section{padding:22px;margin-bottom:16px}
table{width:100%;border-collapse:collapse;text-align:left;font-size:14px;white-space:nowrap}
th{font-weight:500;color:#60718a;background:#f5f7fb;font-size:13px}td,th{padding:11px 13px}
td{border-bottom:1px solid #e9edf4}tbody tr:hover{background:#f7f9ff}
.scroll{overflow:auto;margin-top:17px}code,pre{font:13px/1.6 Consolas,monospace}
code{color:#42577f}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f6f8fc;padding:15px;border-radius:8px}
.tag{display:inline-flex;align-items:center;gap:7px;color:#087258;background:#def7ef;border-radius:30px;padding:5px 10px;font-weight:600;font-size:13px}
.tag:before{content:'';width:7px;height:7px;background:currentColor;border-radius:50%}
.warn{background:#fff1d8;color:#985307}.link{padding:0;border:0;background:none;color:#314fbf;font-weight:600}
.ext{color:#845016;background:#fff2de;border-radius:6px;padding:3px 8px}
.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px}
details{padding:12px 0;border-bottom:1px solid #e5eaf3}summary{cursor:pointer;font-weight:600}
.add,.del{display:block;white-space:pre-wrap;overflow-wrap:anywhere;background:#e0f7ee;color:#12604d}.del{background:#ffe9e7;color:#9c4039}
footer{font-size:13px;color:#566782;line-height:1.7}label{font-size:13px;display:grid;gap:5px;color:#405171}
@media(max-width:800px){header div,main{padding:0 15px}.cards{grid-template-columns:repeat(2,1fr)}.grid{display:block}
nav{gap:9px}nav button{font-size:13px}article,section{padding:13px}article i{display:none}.right{margin-left:0}h1{font-size:25px}header small{display:none}}
</style>
<header><div><span class="logo">&gt;_</span><b>skillctl</b><small> / &nbsp; AGENTS-HELL</small><small class="right">Relatório local &nbsp; · &nbsp; Somente leitura</small></div></header>
<main>
<div class="title"><div><h1>Instruções dos agentes</h1><p id="subtitle"></p></div><div class="right" id="health"></div></div>
<div class="cards" id="cards"></div>
<nav id="tabs"></nav><div id="view"></div>
<footer id="foot">Estimativa de tokens por quatro caracteres. O painel mostra arquivos de inicialização e personas.
Imports aparecem como referências. Regras de projeto, ferramentas e mensagens internas do provedor ficam fora da coleta.</footer>
</main>
<script>
'use strict';
const docs=__DATA__, rows=docs.flatMap(d=>d.rows), base=rows.filter(r=>!r.agent), pi=rows.filter(r=>r.agent);
const clients={codex:'Codex',claude:'Claude Code',pi:'Pi',opencode:'OpenCode',agy:'Antigravity'};
const names=['Visão geral','Conteúdo','Origens','Diferenças','Auditoria'];
const by=id=>document.getElementById(id);
const el=(parent,type,text='',cls='')=>{let e=document.createElement(type);e.textContent=text;e.className=cls;parent.append(e);return e};
const label=r=>[r.profile,clients[r.client],r.agent].filter(Boolean).join(' / ');
const uniq=a=>Array.from(new Set(a));
const title=r=>r.agent?'Pi · '+r.agent:clients[r.client];
const alertCount=rows.filter(r=>r.issues.length).length;
const outside=base.filter(r=>r.external);
const icons=['M3 4h18v12H3z M8 20h8 M12 16v4','M3 5h18v6H3z M3 14h18v6H3z M6 8h1 M6 17h1','M4 7h16v13H4z M9 7V3h6v4 M8 12h1 M15 12h1 M9 16h6','M5 3h10l4 4v14H5z M14 3v5h5 M9 12h6 M9 16h4'];
function card(name,num,desc,i){
 let a=el(by('cards'),'article');el(a,'b',name);el(a,'strong',num);el(a,'small',desc);
 let svg=document.createElementNS('http://www.w3.org/2000/svg','svg'),p=document.createElementNS(svg.namespaceURI,'path');
 svg.setAttribute('viewBox','0 0 24 24');p.setAttribute('d',icons[i]);svg.append(p);el(a,'i').append(svg)
}
by('subtitle').textContent=docs.map(d=>d.profile).join('   /   ')+'   ·   '+uniq(base.map(r=>r.client)).length+' clientes';
el(by('health'),'span',alertCount?alertCount+' com alertas':'Tudo sincronizado','tag'+(alertCount?' warn':''));
card('Ambientes',docs.length,'Perfis coletados',0);
card('Destinos',base.length,base.filter(r=>r.status==='ok').length+' blocos sincronizados',1);
card('Personas Pi',pi.length,'Configurações individuais',2);
card('Texto externo',outside.length,'Destinos com texto adicional',3);
docs.forEach(d=>el(by('foot'),'div',d.profile+' · '+new Date(d.collected).toLocaleString('pt-BR',{timeZone:'America/Belem'})+' (Belém)'));
let tab=0,current=rows[0],other=rows.find(r=>r.profile!==current.profile&&r.client===current.client)||rows[1]||current;
let filter='',clientFilter='',mode='installed';
const view=by('view');
function select(box,name,entries,value,action){
 let field=el(el(box,'label',name),'select');field.setAttribute('aria-label',name);
 entries.forEach(([k,v])=>{let op=el(field,'option',v);op.value=k;op.selected=k===value});
 field.onchange=()=>{action(field.value);paint()}
}
function choose(box,name,r,action){select(box,name,rows.map(x=>[label(x),label(x)]),label(r),v=>action(rows.find(x=>label(x)===v)))}
function jump(r,n){current=r;tab=n;mode='installed';paint()}
function table(box,list){
 let t=el(el(box,'div','','scroll'),'table'),tr=el(el(t,'thead'),'tr');
 ['Cliente','Ambiente','Bloco','SHA-256 previsto','Texto externo','Tokens ≈',''].forEach(x=>el(tr,'th',x));
 let body=el(t,'tbody');
 list.forEach(r=>{
  let row=el(body,'tr');el(el(row,'td'),'b',title(r));el(row,'td',r.profile);
  el(el(row,'td'),'span',r.status==='ok'?'Sincronizado':r.status,'tag'+(r.status==='ok'?'':' warn'));
  el(el(row,'td'),'code',r.sha256.slice(0,12));
  const ext=[r.external.includes('CodeGraph')?'CodeGraph':'',r.external.includes('@RTK.md')?'RTK':''].filter(Boolean);
  el(el(row,'td'),'span',ext.join(' + ')||(r.external?'Presente':'—'),r.external?'ext':'muted');
  el(row,'td',r.tokens.toLocaleString('pt-BR'));el(el(row,'td'),'button','Detalhes →','link').onclick=()=>jump(r,1)
 })
}
function text(r){return mode==='planned'?r.planned:mode==='external'?r.external:r.installed}
function changes(box,a,b){
 let pre=el(box,'pre'),x=a.split('\n'),y=b.split('\n');
 if(a===b){pre.textContent='Sem diferenças';return}
 // Keep shared lines in order, including repeated headings.
 if(x.length*y.length>2000000){pre.textContent='Conteúdo extenso. Consulte compare no terminal.';return}
 const dp=x.map(()=>new Uint32Array(y.length+1));dp.push(new Uint32Array(y.length+1));
 for(let i=x.length-1;i>=0;i--)for(let j=y.length-1;j>=0;j--)
 dp[i][j]=x[i]===y[j]?1+dp[i+1][j+1]:Math.max(dp[i+1][j],dp[i][j+1]);
 for(let i=0,j=0;i<x.length||j<y.length;){
  if(i<x.length&&j<y.length&&x[i]===y[j]){i++;j++}
  else if(i<x.length&&(j===y.length||dp[i+1][j]>=dp[i][j+1]))el(pre,'span','− '+x[i++],'del');
  else el(pre,'span','+ '+y[j++],'add')
 }
}
function paint(){
 view.replaceChildren();Array.from(by('tabs').children).forEach((b,i)=>b.className=i===tab?'active':'');
 let box=el(view,'section'),bar=el(box,'div','','flex');
 if(tab===0){
  el(bar,'h2','Destinos por ambiente');let f=el(bar,'div','','flex right');
  select(f,'Ambiente',[['','Todos'],...docs.map(d=>[d.profile,d.profile])],filter,v=>filter=v);
  select(f,'Cliente',[['','Todos'],...uniq(base.map(r=>r.client)).map(c=>[c,clients[c]])],clientFilter,v=>clientFilter=v);
  const match=r=>(!filter||r.profile===filter)&&(!clientFilter||r.client===clientFilter);
  for(const doc of docs){
   if(filter&&filter!==doc.profile)continue;
   for(const rule of Array.isArray(doc.temporary)?doc.temporary:[]){
    if(!rule||!Array.isArray(rule.clients)||!doc.rows.some(r=>match(r)&&rule.clients.includes(r.client)))continue;
    let line=el(box,'p');
    el(line,'span',rule.active?'Ativa na coleta':'Vencida na coleta','tag'+(rule.active?'':' warn'));
    el(line,'span','  '+doc.profile+' · '+rule.name+' · término em '+new Date(rule.expires).toLocaleString('pt-BR',{timeZone:'America/Belem'})+' (Belém)');
   }
  }
  table(box,base.filter(match));
  if(pi.some(match)){let panel=el(view,'section');el(panel,'h2','Personas Pi');table(panel,pi.filter(match))}
  return
 }
 if(tab===4){
  el(bar,'h2','Auditoria');el(box,'p','Verifica integridade do bloco, arquivos ausentes, substituições do Codex e parágrafos repetidos com 60 caracteres ou mais. No Codex, coletas da versão 1.7 em diante também verificam repetições em developer_instructions.');
  rows.filter(r=>r.issues.length||r.external).forEach(r=>{
   let d=el(box,'details');el(d,'summary',label(r)+' · '+(r.issues.join(', ')||'Texto externo'));
   el(d,'pre',r.override||r.external||r.installed||'Ausente');el(d,'button','Ver origens').onclick=()=>jump(r,2)
  });
  if(!alertCount&&!outside.length)el(box,'p','Sem achados.');
  return
 }
 choose(bar,'Destino',current,r=>current=r);
 if(tab===3)choose(bar,'Comparar com',other,r=>other=r);
 if(tab!==2)select(bar,'Texto',[['installed','Instalado'],['planned','Previsto'],['external','Externo']],mode,v=>mode=v);
 if(tab===3){el(box,'p','Linhas alteradas na ordem dos destinos selecionados.');changes(box,text(current),text(other));return}
 el(box,'p','~/'+current.path+' · '+current.status+' · ≈ '+current.tokens+' tokens');
 if(tab===1){if(current.override){el(box,'h2','AGENTS.override.md ativo');el(box,'pre',current.override)}
 el(box,'pre',text(current)||'Sem conteúdo nesta seleção');return}
 el(box,'pre','Previsto   '+current.sha256+'\nInstalado  '+(current.installed_sha256||'Ausente'));
 Object.entries(current.parts).forEach(([k,v],i)=>{let d=el(box,'details');el(d,'summary',(i+1)+'   '+k);el(d,'pre',v)});
 if(current.external){el(box,'h2','Fora do bloco');el(box,'pre',current.external)}
}
names.forEach((n,i)=>el(by('tabs'),'button',n).onclick=()=>{tab=i;paint()});paint()
</script></html>"""
