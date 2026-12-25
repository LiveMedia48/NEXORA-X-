"use strict";
const $ = id => document.getElementById(id);
const escapeHTML = value => String(value ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
async function api(path) {
  const token = $("token").value.trim();
  if (!token) throw new Error("Enter an authorized API token.");
  const response = await fetch(path,{headers:{Authorization:"Bearer "+token},cache:"no-store"});
  const raw = await response.text(); let data;
  try { data = raw ? JSON.parse(raw) : {}; } catch { data = {detail:raw}; }
  if (!response.ok) throw new Error(data.detail || ("HTTP "+response.status));
  return data;
}
async function refresh() {
  $("message").textContent = "Refreshing…";
  try {
    const eventPath="/api/v1/security/events?limit=200"+
      ($("severity").value ? "&severity="+encodeURIComponent($("severity").value) : "")+
      ($("nodeId").value.trim() ? "&node_id="+encodeURIComponent($("nodeId").value.trim()) : "");
    const results=await Promise.all([api("/api/v1/distributed/nodes"),api(eventPath),api("/api/v1/security/integrity")]);
    const nodes=results[0].items||[], events=results[1].items||[], integrity=results[2];
    $("nodes").textContent=nodes.length;
    $("online").textContent=nodes.filter(n=>n.status==="online").length;
    $("events").textContent=results[1].count??events.length;
    $("integrity").textContent=integrity.integrity||"unknown";
    $("integrity").className="status "+(integrity.integrity==="ok"?"ok":"bad");
    $("pending").textContent=integrity.archive?.pending??0;
    $("nodeRows").innerHTML=nodes.length?nodes.map(n=>'<tr><td>'+escapeHTML(n.node_name)+'<br><small>'+escapeHTML(n.node_id)+'</small></td><td>'+escapeHTML(n.platform)+' / '+escapeHTML(n.architecture)+'</td><td class="'+(n.status==="online"?"ok":n.status==="revoked"?"bad":"muted")+'">'+escapeHTML(n.status)+'</td><td>'+escapeHTML(n.last_seen_at||"Never")+'</td><td>'+escapeHTML((n.capabilities||[]).join(", "))+'</td></tr>').join(""):'<tr><td colspan="5">No registered computers.</td></tr>';
    $("eventRows").innerHTML=events.length?events.map(e=>'<tr><td>'+escapeHTML(e.received_at)+'</td><td>'+escapeHTML(e.node_id)+'</td><td class="'+(["critical","high"].includes(e.severity)?"bad":"muted")+'">'+escapeHTML(e.severity)+'</td><td>'+escapeHTML(e.category)+'<br>'+escapeHTML(e.event_type)+'</td><td><pre>'+escapeHTML(JSON.stringify(e.payload?.details||{},null,2))+'</pre></td><td>'+escapeHTML((e.event_hash||"").slice(0,16))+'…'+(e.out_of_order?'<br><span class="bad">Out of order</span>':"")+'</td></tr>').join(""):'<tr><td colspan="6">No security events received.</td></tr>';
    $("message").textContent="Updated "+new Date().toISOString();
  } catch(error) { $("message").textContent=error.message; }
}
$("refresh").addEventListener("click",refresh);
$("severity").addEventListener("change",refresh);
$("nodeId").addEventListener("change",refresh);