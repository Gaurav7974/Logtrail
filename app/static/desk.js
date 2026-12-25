"use strict";

const $ = selector => document.querySelector(selector);
let noticeTimer;
function notify(message) {
  const box = $("#notice");
  box.textContent = message;
  box.hidden = false;
  clearTimeout(noticeTimer);
  noticeTimer = setTimeout(() => box.hidden = true, 2800);
}

async function checkHealth() {
  const link = $(".health");
  try {
    const response = await fetch("/health", {cache:"no-store"});
    if (!response.ok || (await response.json()).database !== "ok") throw Error();
    link.className = "health ok";
    link.lastElementChild.textContent = "API & DB online";
  } catch {
    link.className = "health down";
    link.lastElementChild.textContent = "Check system";
  }
}
checkHealth();
setInterval(() => { if (!document.hidden) checkHealth(); }, 60000);
$("#refresh").onclick = () => location.reload();
function menu(open) {
  $("#sidebar").classList.toggle("open",open);
  $("#shade").hidden = !open;
  $("#menu").setAttribute("aria-expanded",String(open));
  if (open) $("#sidebar a").focus();
}
$("#menu").onclick = () => menu(true);
$("#shade").onclick = () => menu(false);
$("#finder").onclick = () => $("#searchbox").showModal();
$("#scope").onchange = e => e.target.form.action = e.target.value;
document.addEventListener("keydown",e => {
  if (e.key === "Escape") menu(false);
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
    e.preventDefault();
    $("#finder").click();
  }
});
document.addEventListener("click",async e => {
  const el = e.target.closest("button");
  if (el?.hasAttribute("data-close")) el.closest("dialog").close();
  if (el?.dataset.copy) {
    try { await navigator.clipboard.writeText(el.dataset.copy); notify("Copied to clipboard"); }
    catch { notify("Clipboard unavailable"); }
  }
  if (el?.dataset.pin) {
    $("#excerpt").textContent = el.dataset.pin;
    $("#savebox").showModal();
  }
  const row = e.target.closest("[data-go]");
  if (row && !e.target.closest("button,a") && !getSelection().toString()) location.href = row.dataset.go;
});

function readDraft(key) {
  return JSON.parse(localStorage.getItem("harbor."+key) || '{"notes":{},"evidence":[]}');
}
function writeDraft(key,draft) {
  localStorage.setItem("harbor."+key,JSON.stringify(draft));
}
$("#savebox form").onsubmit = e => {
  e.preventDefault();
  const key = $("#choice").value;
  try {
    const draft = readDraft(key);
    const text = $("#excerpt").textContent;
    if (!draft.evidence.includes(text)) draft.evidence.push(text);
    writeDraft(key,draft);
    $("#savebox").close();
    notify("Saved to "+key);
  } catch { notify("Browser storage unavailable"); }
};

function worksheet(key) {
  const fields = [...document.querySelectorAll("textarea")];
  const status = $("#saved");
  let draft;
  try { draft = readDraft(key); }
  catch {
    status.textContent = "Browser storage unavailable · export before leaving";
    draft = {notes:{},evidence:[]};
  }
  let original = JSON.stringify(draft);
  let dirty = false;
  window.addEventListener("beforeunload",event => {
    if (dirty) { event.preventDefault(); event.returnValue = true; }
  });
  function save() {
    dirty = true;
    try {
      if (JSON.stringify(readDraft(key)) !== original) {
        status.textContent = "Newer version in another tab · export this copy";
        return;
      }
    } catch { status.textContent = "Storage unavailable · export this copy"; return; }
    try { writeDraft(key,draft); original=JSON.stringify(draft); dirty=false; status.textContent = "Saved in this browser"; }
    catch { status.textContent = "Not saved · export your draft"; }
  }
  function render() {
    const list = $("#evidence");
    list.replaceChildren();
    draft.evidence.forEach((text,index) => {
      const item = document.createElement("div");
      item.className = "entry";
      item.textContent = text;
      const button = document.createElement("button");
      button.className = "text";
      button.textContent = "Remove";
      button.onclick = () => { draft.evidence.splice(index,1); save(); render(); };
      const request = text.match(/^L\d+ · \S+ · ([a-zA-Z0-9._-]+) · /);
      const record = text.match(/^(Payment|Booking) (?:HD-\w+ · )?#(\d+)/);
      if (request || record) {
        const link = document.createElement("a");
        link.href = request ? "/traces?rid="+encodeURIComponent(request[1]) :
          (record[1]==="Booking" ? "/reservations/" : "/payments/")+record[2];
        link.textContent = "Open source";
        item.append(document.createElement("br"),link);
      }
      item.append(button);
      list.append(item);
    });
  }
  render();
  for (const field of fields) {
    field.value = draft.notes[field.name] || "";
    field.oninput = () => { draft.notes[field.name] = field.value; save(); };
  }
  $("#export").onclick = () => {
    const lines = ["# "+key];
    for (const field of fields) lines.push("## "+field.name,field.value);
    lines.push("## Saved evidence",...draft.evidence.map(x => "- "+x));
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([lines.join("\n\n")],{type:"text/markdown"}));
    link.download = key+".md";
    link.click();
    dirty = false;
    setTimeout(() => URL.revokeObjectURL(link.href),1000);
  };
  window.addEventListener("storage",e => {
    if (e.key === "harbor."+key || e.key === null) {
      status.textContent = "Updated elsewhere · reload before editing";
      fields.forEach(field => field.readOnly = true);
      $("#evidence").inert = true;
    }
  });
}
if ($("[data-case]")) {
  try { worksheet($("[data-case]").dataset.case); }
  catch { $("#saved").textContent = "Browser storage unavailable"; }
}

function drawCharts() {
  const data = JSON.parse($("#series").textContent);
  const donut = $(".donut");
  const counts = JSON.parse(donut.dataset.values);
  const total = counts.reduce((a,b) => a+b,0);
  let end = 0;
  const slices = counts.map((n,i) => {
    const start = end;
    end += n / total * 100;
    return "var(--slice"+i+") "+start+"% "+end+"%";
  });
  if (total) donut.style.background = "conic-gradient("+slices.join(",")+")";
  const ns = "http://www.w3.org/2000/svg";
  function node(svg,name,attrs) {
    const element = document.createElementNS(ns,name);
    for (const [k,v] of Object.entries(attrs)) element.setAttribute(k,v);
    svg.append(element);
    return element;
  }
  function line(svg,points,color,id,base) {
    const gradient = node(svg,"linearGradient",{id,x1:0,y1:0,x2:0,y2:1});
    node(gradient,"stop",{offset:"0%","stop-color":color,"stop-opacity":0.2});
    node(gradient,"stop",{offset:"100%","stop-color":color,"stop-opacity":0.01});
    const d = "M"+points.join(" L");
    node(svg,"path",{d:d+" V"+base+" H"+points[0][0]+"Z",fill:"url(#"+id+")"});
    node(svg,"path",{d,fill:"none",stroke:color,"stroke-width":2.3,"stroke-linejoin":"round"});
  }
  document.querySelectorAll(".spark").forEach(svg => {
    const values = data.map(d => d[svg.dataset.series]);
    if (values.includes(null)) {
      svg.remove();
      return;
    }
    const min = Math.min(...values);
    const span = Math.max(...values)-min;
    line(svg,values.map((v,i) => [i*100/(values.length-1),span?34-30*(v-min)/span:20]),
      getComputedStyle(svg).color,svg.dataset.series,38);
  });
  const svg = $("#trend");
  const tip = $("#tooltip");
  function plot() {
    svg.replaceChildren();
    const width = svg.clientWidth;
    const height = svg.clientHeight;
    const top = 14, bottom = height-30;
    const max = Math.max(40,Math.ceil(Math.max(...data.map(d => Math.max(d.occupied,d.departures)))/40)*40);
    const step = (width-62)/(data.length-1);
    const x = i => 36+i*step;
    const y = v => bottom-(bottom-top)*v/max;
    for (let i=0;i<=4;i++) {
      const v = i*max/4;
      node(svg,"line",{x1:36,x2:width-22,y1:y(v),y2:y(v),stroke:"#dce3ec","stroke-dasharray":"4 4"});
      node(svg,"text",{x:26,y:y(v)+4,"text-anchor":"end"}).textContent=v;
    }
    for (const key of ["occupied","departures"]) {
      line(svg,data.map((d,i) => [x(i),y(d[key])]),key==="occupied"?"#335eea":"#0a9e8c","fill"+key,bottom);
    }
    data.forEach((d,i) => {
      if (i%Math.ceil(63/step)===0) node(svg,"text",{x:x(i),y:height-6,"text-anchor":"middle"}).textContent=d.label;
      const marker = node(svg,"line",{x1:x(i),x2:x(i),y1:top,y2:bottom,stroke:"#8795ad",opacity:0});
      const hit = node(svg,"rect",{x:x(i)-step/2,y:0,width:step,height:bottom,fill:"transparent",cursor:"pointer"});
      hit.onpointerenter = () => {
        marker.setAttribute("opacity","1");
        tip.hidden=false;
        tip.style.left=Math.min(width-175,Math.max(0,x(i)-80))+"px";
        tip.textContent=d.label+" · "+d.occupied+" booked · "+d.departures+" departures";
      };
      hit.onpointerleave=()=>{tip.hidden=true;marker.setAttribute("opacity","0");};
      hit.onclick=()=>location.href="/reservations?period=occupied&status=active&start="+d.day+"&end="+d.day;
    });
  }
  new ResizeObserver(plot).observe(svg);
  $("#showdata").onclick = () => $("#daily").showModal();
  $(".net a").onclick = event => {
    event.preventDefault();
    $("#daily").showModal();
  };
}
if ($("#trend")) drawCharts();
for (const table of document.querySelectorAll(".scroll table")) {
  const headers = [...table.querySelectorAll("th")];
  for (const row of table.querySelectorAll("[data-go]")) {
    [...row.cells].forEach((cell,index) => cell.dataset.heading = headers[index].textContent);
  }
}

const booking = $("#booking");
if (booking) {
  const dates = $(".filters input[name=check_in]").form;
  function checkDates() {
    const changed = ["check_in","check_out"].some(name =>
      dates.elements[name].value !== booking.elements[name].value);
    booking.querySelector("button").disabled = changed;
    $("#dates-warning").hidden = !changed;
  }
  dates.addEventListener("input", checkDates);
  window.addEventListener("pageshow", checkDates);
  booking.addEventListener("submit", event => {
    checkDates();
    if (booking.querySelector("button").disabled) event.preventDefault();
  });
}

const confirmation = $("#confirmation");
for (const button of document.querySelectorAll("[data-review]")) {
  button.form.addEventListener("submit", event => {
    event.preventDefault();
    $("#confirmtitle").textContent = button.textContent + "?";
    $("#confirmbody").textContent = button.dataset.review;
    $("#proceed").textContent = "Confirm " + button.textContent.toLowerCase();
    $("#proceed").className = button.className;
    confirmation.returnValue = "";
    confirmation.onclose = () => {
      if (confirmation.returnValue !== "confirm") return;
      button.disabled = true;
      button.form.submit();
    };
    confirmation.showModal();
  });
}
window.addEventListener("pageshow", () => {
  for (const button of document.querySelectorAll("[data-review]")) button.disabled = false;
});
