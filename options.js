"use strict";
// Use only reference prices supplied by the gateway, even when the last trade differs.
let selectedSpot, selectedSymbol, quoteController, inputTimer, previousQuery;
const fields = document.getElementById("inputs");
const el = id => document.getElementById(id);
const usd = v => "$"+Number(v).toFixed(2);
const stat = (name,v) => "<div><small>"+name+"</small><b>"+v+"</b></div>";

function displayServices(s) {
  const m=s.metrics;
  el("engine").textContent = m.engine+" · "+m.workers.length+" workers";
  el("engineName").textContent = m.engine+" / "+(m.workers.length?"TCP":"in process");
  el("workers").innerHTML = m.workers.map(w=>{
    const book=s.portfolio.find(v=>v.symbol===w.symbol);
    return '<article><h2>'+w.symbol+' / USD</h2><small>'+
      (w.pid?"Local process "+w.pid:"Network service")+'</small>'+
      stat("Completed batches",w.batches.toLocaleString())+
      stat("Last round trip",w.roundTripMs.toFixed(3)+" ms")+
      stat("Trades",book.trades.toLocaleString())+stat("Open orders",book.orders)+'</article>';
  }).join("") || "<p>Python reference mode. All books run in this process.</p>";
  el("journal").innerHTML=stat("Sequence",s.seq.toLocaleString())+
    stat("Commit p95",m.p95ms==null?"—":m.p95ms.toFixed(2)+" ms")+
    stat("Latency samples",m.samples)+stat("Worker or write recoveries",m.recoveries);
}

function drawPayoff(d) {
  const pts=d.curve;
  const lo=pts[0][0], hi=pts.at(-1)[0];
  const ys=pts.flatMap(p=>p.slice(1));
  const min=Math.min(0,...ys), max=Math.max(.01,...ys);
  const x=v=>66+634*(v-lo)/(hi-lo), y=v=>210-183*(v-min)/(max-min);
  const path=i=>pts.map((p,j)=>(j?"L":"M")+x(p[0])+" "+y(p[i])).join(" ");
  const label=(a,b,text,align="middle")=>'<text x="'+a+'" y="'+b+'" text-anchor="'+align+'">'+text+'</text>';
  const line=(a,b,c,e,color="#253443")=>'<path d="M'+a+' '+b+' L'+c+' '+e+'" stroke="'+color+'"/>';
  let html="";
  for(let i=0;i<5;i++){
    const v=min+(max-min)*i/4;
    html+=line(66,y(v),700,y(v))+label(57,y(v)+4,v.toFixed(2),"end");
    const u=lo+(hi-lo)*i/4;
    html+=label(x(u),231,u.toFixed(2),i===0?"start":i===4?"end":"middle");
  }
  html+=label(383,253,"Underlying price ($)")+line(66,y(0),700,y(0),"#687387");
  html+='<g stroke-dasharray="4 4">'+line(x(d.spot),24,x(d.spot),210,"#738094")+'</g>';
  html+=label(Math.max(105,Math.min(665,x(d.spot))),15,"Spot "+d.spot.toFixed(2));
  html+='<path d="'+path(2)+'" stroke="#efba72" stroke-width="2" fill="none"/>'+
        '<path d="'+path(1)+'" stroke="#54ddbc" stroke-width="2.6" fill="none"/>'+
        '<circle cx="'+x(d.spot)+'" cy="'+y(0)+'" r="4" fill="#54ddbc"/>';
  el("curve").innerHTML=html;
}

function showQuote(d) {
  el("modelError").hidden=true;
  el("analysis").hidden=false;
  el("contract").textContent=d.symbol+" · "+usd(d.strike)+" "+d.kind;
  el("modelSpot").textContent="Spot "+usd(d.spot);
  el("premium").textContent=usd(d.quote.price);
  el("even").textContent=usd(d.breakeven);
  el("loss").textContent=usd(d.quote.price);
  const labels={delta:"Delta",gamma:"Gamma",theta:"Theta / day",vega:"Vega / 1 pp",rho:"Rho / 1 pp"};
  el("greeks").innerHTML=Object.entries(labels).map(([k,label])=>stat(label,
    d.quote[k]===null?"—":d.quote[k].toFixed(4))).join("");
  el("strikes").innerHTML=d.chain.map(r=>'<tr class="'+(r.strike===d.strike?"chosen":"")+
    '"><td>'+r.call.toFixed(2)+'</td><td><button data-k="'+r.strike+'">'+r.strike.toFixed(2)+
    '</button></td><td>'+r.put.toFixed(2)+'</td></tr>').join("");
  drawPayoff(d);
}

function pricingError(message) {
  el("analysis").hidden=true;
  el("modelError").hidden=false;
  el("modelError").textContent=message;
}

async function updatePricing(s, force=false) {
  if (!s || el("pricing").hidden) return;
  if (s.symbol !== selectedSymbol) {
    selectedSymbol=s.symbol;
    fields.elements.strike.value=(s.reference/100).toFixed(2);
  }
  selectedSpot=s.reference;
  const query=new URLSearchParams(new FormData(fields));
  query.set("symbol",s.symbol);
  const key=query.toString()+"@"+s.reference;
  if(!force && key===previousQuery) return;
  previousQuery=key;
  quoteController?.abort();
  if(!fields.checkValidity()) return pricingError("Check the highlighted fields and enter values within the allowed ranges.");
  const control=quoteController=new AbortController();
  try {
    const response=await fetch("/options?"+query,{signal:control.signal});
    const data=await response.json();
    if(control.signal.aborted) return;
    if(!response.ok) throw Error(data.error || "Model unavailable");
    showQuote(data);
  } catch (e) {
    if (!control.signal.aborted) {previousQuery=null;pricingError(e.message);}
  }
}
fields.oninput=()=>{
  clearTimeout(inputTimer);
  inputTimer=setTimeout(()=>updatePricing(state,true),130);
};
fields.onsubmit=e=>{e.preventDefault();updatePricing(state,true);};
el("atm").onclick=()=>{
  if (!selectedSpot) return;
  fields.elements.strike.value=(selectedSpot/100).toFixed(2);
  updatePricing(state,true);
};
el("strikes").onclick=e=>{
  if(!e.target.dataset.k) return;
  fields.elements.strike.value=e.target.dataset.k;
  updatePricing(state,true);
};
