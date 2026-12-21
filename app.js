"use strict";
const $ = id => document.getElementById(id);
const money = cents => (cents / 100).toFixed(2);
const num = n => n.toLocaleString("en-US");
const clock = t => new Date(t * 1000).toTimeString().slice(0, 8);
const tone = value => value < 0 ? "sell" : "buy";
const sign = value => value > 0 ? "+" : "";
const canvas = $("plot");
let symbol="TCX", socket, reconnect;
let state, side = "buy", type = "limit", step = 10, view = "tape";
let hover, noticeTimer, pending = false, online = false;

function notify(message, error = false) {
  clearTimeout(noticeTimer);
  $("notice").textContent = message;
  $("notice").className = error ? "sell" : "";
  $("notice").hidden = false;
  noticeTimer = setTimeout(() => $("notice").hidden = true, 4200);
}

function chart() {
  if (!state || !state.tape.length) return;
  const scale = window.devicePixelRatio || 1;
  const w = canvas.clientWidth, h = canvas.clientHeight;
  canvas.width = w * scale;
  canvas.height = h * scale;
  const ctx = canvas.getContext("2d");
  ctx.scale(scale, scale);
  const candles = [];
  for (const {time, price, quantity} of state.tape) {
    const t = Math.floor(time / step) * step;
    if (candles.at(-1)?.t !== t) candles.push({t, o:price, h:price, l:price, c:price, v:0});
    const bar = candles.at(-1);
    bar.h = Math.max(bar.h, price);
    bar.l = Math.min(bar.l, price);
    bar.c = price;
    bar.v += quantity;
  }
  const bars = candles.slice(-Math.max(18, Math.floor((w-85)/9)));
  const right = w-70, dx = (right-12)/bars.length;
  const bottom = h-28, height = bottom*.77;
  const hi = Math.max(...bars.map(b => b.h))+5, lo = Math.min(...bars.map(b => b.l))-5;
  const vol = Math.max(...bars.map(b => b.v));
  const y = price => 12 + (hi-price)/(hi-lo)*(height-12);
  const x = i => 12 + (i+.5)*dx;
  const line = (x1,y1,x2,y2,color,width=1) => {
    ctx.beginPath(); ctx.moveTo(x1,y1); ctx.lineTo(x2,y2);
    ctx.strokeStyle = color; ctx.lineWidth = width; ctx.stroke();
  };
  ctx.font = "11px Consolas, monospace";
  ctx.fillStyle = "#95a1b4";
  for (let i=0;i<=5;i++) {
    const p = hi - (hi-lo)*i/5;
    line(10,y(p),right,y(p),"#222b36");
    ctx.fillText(money(p),right+8,y(p)+4);
  }
  const every = Math.ceil(85/dx);
  bars.forEach((b,i) => {
    if (i%every === 0) {
      line(x(i),10,x(i),bottom,"#1c242e");
      ctx.fillStyle="#95a1b4";
      ctx.fillText(clock(b.t),Math.max(6,x(i)-23),h-8);
    }
    const color = b.c>=b.o ? "#54ddbc" : "#ff798a";
    const width = Math.min(16, dx*.68);
    line(x(i),y(b.h),x(i),y(b.l),color,1.2);
    ctx.fillStyle = color;
    ctx.fillRect(x(i)-width/2,y(Math.max(b.c,b.o)),width,Math.max(1.5,Math.abs(y(b.c)-y(b.o))));
    ctx.fillStyle = color+"68";
    ctx.fillRect(x(i)-width/2,bottom,width,-b.v/vol*bottom*.17);
  });
  const last = bars.at(-1);
  const color = last.c>=last.o ? "#54ddbc" : "#ff798a";
  ctx.setLineDash([3,4]);
  line(10,y(last.c),right,y(last.c),color);
  ctx.fillStyle=color;
  ctx.fillRect(right,y(last.c)-10,64,20);
  ctx.fillStyle="#08151c";
  ctx.fillText(money(last.c),right+8,y(last.c)+4);
  const index = hover == null ? bars.length-1 : Math.max(0,Math.min(bars.length-1,Math.floor((hover-12)/dx)));
  if (hover != null) line(x(index),6,x(index),bottom,"#c4cfdd");
  const b = bars[index];
  $("ohlc").innerHTML = ["o","h","l","c"].map(k => k.toUpperCase()+' <b>'+money(b[k])+'</b>').join(" &nbsp; ")+" &nbsp; V "+num(b.v);
}

function depth(levels, side) {
  let total = 0;
  const rows = levels.slice(0,7).map(([price,size]) => ({price,size,total:total+=size}));
  if (side === "sell") rows.reverse();
  const color = side === "sell" ? "#ff798a19" : "#54ddbc19";
  $(side==="sell"?"asks":"bids").innerHTML = rows.map(r =>
    '<div class="depth level" data-price="'+r.price+'" style="background-image:linear-gradient(to left,'+
    color+' '+(100*r.total/total)+'%, transparent 0)"><span class="'+side+'">'+money(r.price)+
    '</span><span>'+num(r.size)+'</span><span>'+num(r.total)+'</span></div>').join("");
}

function history() {
  if (!state) return;
  if (view === "portfolio") {
    $("head").innerHTML="<tr><th>Symbol</th><th>Position</th><th>Open orders</th><th>Exposure</th><th>P&L</th></tr>";
    $("rows").innerHTML=state.portfolio.map(v =>
      '<tr><td>'+v.symbol+'</td><td>'+v.position+'</td><td>'+v.orders+'</td><td>$'+money(v.exposure)+
      '</td><td class="'+tone(v.pnl)+'">'+dollars(v.pnl)+'</td></tr>').join("");
    return;
  }
  const orders = view === "orders";
  const data = (orders ? state.orders.slice() : state[view].slice(-100)).reverse();
  const titles = orders ? ["Time","Side","Price","Remaining","Action"] : ["Time",view==="tape"?"Taker":"Side","Price","Size","Value (USD)"];
  $("head").innerHTML = "<tr>"+titles.map(t=>"<th>"+t+"</th>").join("")+"</tr>";
  $("rows").innerHTML = data.map(r => {
    const s = view==="personal" ? r.mine : r.side;
    return '<tr><td>'+clock(r.time)+'</td><td class="'+s+'">'+s.toUpperCase()+'</td><td>'+
      money(r.price)+'</td><td>'+num(orders?r.size:r.quantity)+'</td><td>'+
      (orders?'<button data-cancel="'+r.id+'">Cancel</button>':money(r.price*r.quantity))+'</td></tr>';
  }).join("") || '<tr><td colspan="5">'+(orders?"No resting orders":"No fills yet")+'</td></tr>';
}

function ticket() {
  if (!state) return;
  const market = type==="market";
  $("price").disabled = market;
  const best = (side==="buy"?state.asks:state.bids)[0]?.[0];
  if (market) $("price").value = best ? money(best) : "";
  $("priceHint").textContent = market ? (best ? "(best available)" : "(no liquidity)") : "";
  const value = Math.round(Number($("price").value)*100)*Number($("qty").value);
  $("value").textContent = "$"+money(value);
  $("submit").disabled = state.halted || pending || !online || (market && !best);
  $("submit").textContent = state.halted?"Trading halted":(side==="buy"?"Buy":"Sell")+" "+symbol;
  $("submit").style.background = side==="buy"?"var(--green)":"var(--red)";
}

const dollars = cents => (cents<0?"-":"")+"$"+Math.abs(cents/100).toLocaleString("en-US",{minimumFractionDigits:2,maximumFractionDigits:2});
function render() {
  const s = state, last = s.tape.at(-1);
  const total = s.portfolio.reduce((a,v)=>a+v.pnl,0);
  $("total").textContent = dollars(total);
  $("total").className = tone(total);
  $("gross").textContent = dollars(s.portfolio.reduce((a,v)=>a+v.exposure,0));
  $("trades").textContent = num(s.portfolio.reduce((a,v)=>a+v.trades,0));
  $("seq").textContent = num(s.seq);
  $("latency").textContent = s.metrics.samples ? s.metrics.p95ms.toFixed(2)+" ms" : "—";
  $("rejected").textContent = num(s.metrics.rejected);
  for (const btn of $("symbols").children) {
    const v = s.portfolio.find(v=>v.symbol===btn.dataset.symbol);
    btn.querySelector("span").textContent = money(v.last);
    btn.classList.toggle("selected",v.symbol===symbol);
    btn.setAttribute("aria-pressed",String(v.symbol===symbol));
  }
  document.title="TradeCore · "+symbol+"/USD";
  document.querySelectorAll(".symbol").forEach(el=>el.textContent=symbol);
  document.querySelector(".coin").textContent=symbol[0];
  canvas.setAttribute("aria-label",symbol+" candlestick chart with trade volume");
  const recent = s.tape.filter(t=>t.time>=last.time-300).map(t=>t.price);
  const pct = 100*(last.price/recent[0]-1);
  $("last").textContent = "$"+money(last.price);
  $("last").className = last.side;
  $("change").textContent = sign(pct)+pct.toFixed(2)+"%";
  $("change").className = tone(pct);
  $("low").textContent = money(Math.min(...recent));
  $("high").textContent = money(Math.max(...recent));
  $("volume").textContent = num(s.volume);
  $("mark").textContent = "$"+money(s.reference);
  $("mark").title="Reference price used for P&L";
  $("spread").textContent = s.asks.length && s.bids.length ? "Spread "+money(s.asks[0][0]-s.bids[0][0]) : "No spread";
  $("open").textContent = "Open orders ("+s.orders.length+")";
  $("position").textContent = sign(s.position)+s.position+" "+symbol;
  $("pnl").textContent = (s.pnl<0?"-":"")+"$"+money(Math.abs(s.pnl));
  $("pnl").className = tone(s.pnl);
  const pendingSize = dir=>s.orders.filter(o=>o.side===dir).reduce((a,b)=>a+b.size,0);
  const reserved = Math.max(s.position+pendingSize("buy"),-s.position+pendingSize("sell"));
  $("reserved").textContent = num(reserved)+" / "+num(s.maxPosition);
  $("fill").style.width = 100*reserved/s.maxPosition+"%";
  $("riskStatus").textContent = s.halted?"Halted":"Active";
  $("riskStatus").className = s.halted?"sell":"buy";
  $("halt").textContent = s.halted?"Resume trading":"Halt trading";
  displayServices(s);
  updatePricing(s);
  depth(s.asks,"sell"); depth(s.bids,"buy");
  chart(); history(); ticket();
}

function connect() {
  clearTimeout(reconnect);
  online = false;
  $("submit").disabled = true;
  $("halt").disabled = true;
  $("live").className = "";
  $("live").textContent = "Connecting";
  $("transport").textContent = "Connecting";
  if (socket) socket.close();
  const ws = socket = new WebSocket("ws://"+location.host+"/stream?symbol="+symbol);
  ws.onmessage = event => {
    if (socket !== ws) return;
    const next = JSON.parse(event.data);
    if (next.delta) {
      if (!state || state.cursor + next.tape.length !== next.cursor) return connect();
      next.tape = state.tape.concat(next.tape).slice(-2400);
    }
    if (state?.symbol !== next.symbol) {
      $("price").value = money(next.bids[0]?.[0] ?? next.reference);
    }
    state = next;
    online = true;
    $("halt").disabled = false;
    $("live").textContent = "Live";
    $("live").className = "buy";
    $("transport").textContent = "WebSocket connected";
    render();
  };
  ws.onclose = () => {
    if (socket !== ws) return;
    online = false;
    $("live").textContent = "Offline";
    $("transport").textContent = "Reconnecting…";
    $("live").className = "sell";
    $("submit").disabled = $("halt").disabled = true;
    reconnect = setTimeout(connect,1500);
  };
}
$("symbols").onclick = e=>{
  const next = e.target.closest("button")?.dataset.symbol;
  if (!next || next === symbol || pending) return;
  symbol = next;
  hover = null;
  connect();
};
async function send(cmd) {
  if (pending || !online) return;
  pending = true; ticket();
  try {
    const options = {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({...cmd,symbol})};
    const post = () => fetch("/command",{...options,signal:AbortSignal.timeout(5000)});
    let res;
    try { res = await post(); }
    catch (error) {
      if (!cmd.requestId) throw error;
      try { res = await post(); }
      catch { throw Error("Order status unknown. Check open orders and fills before resubmitting."); }
    }
    const result = await res.json();
    if (!res.ok) throw Error(result.error || "Request failed");
    notify(result.id ? result.id+" · "+result.filled+" filled · "+result.resting+" open · "+result.expired+" expired" :
      {halt:"Trading halted. Open orders cancelled.",resume:"Trading resumed.",cancel:"Order cancelled."}[cmd.action]);

    if (result.resting) $("open").click();
    else if (result.filled) $("views").querySelector('[data-view="personal"]').click();
  } catch (e) { notify(e.message,true); }
  finally { pending=false; ticket(); }
}

function switcher(id,key,fn) {
  $(id).onclick = e=>{
    if (!e.target.dataset[key]) return;
    for (const b of $(id).children) b.classList.toggle("on",b===e.target);
    fn(e.target.dataset[key]);
  };
}
switcher("pages","page",name=>{
  for (const page of ["trade","pricing","nodes"]) $(page).hidden=page!==name;
  if (state) updatePricing(state);
});
switcher("frames","step",s=>{step=Number(s);chart();});
switcher("sides","side",s=>{side=s;ticket();});
switcher("types","type",s=>{type=s;ticket();});
switcher("views","view",s=>{view=s;history();});
$("ticket").oninput=ticket;
$("ticket").onsubmit=e=>{
  e.preventDefault();
  send({action:"order",requestId:crypto.randomUUID(),side,size:Number($("qty").value),price:type==="market"?null:Math.round(Number($("price").value)*100)});
};
$("rows").onclick=e=>{if(e.target.dataset.cancel)send({action:"cancel",id:e.target.dataset.cancel});};
$("halt").onclick=()=>{
  if (!state) return;
  if (state.halted || confirm("Cancel open orders across all instruments and pause order entry? Existing positions will remain open."))
    send({action:state.halted?"resume":"halt"});
};
document.querySelector(".book").onclick=e=>{
  const row=e.target.closest("[data-price]");
  if(row){$("types").firstElementChild.click();$("price").value=money(+row.dataset.price);ticket();}
};
canvas.onmousemove=e=>{hover=e.offsetX;chart();};
canvas.onmouseleave=()=>{hover=null;chart();};
new ResizeObserver(chart).observe(canvas);
connect();
