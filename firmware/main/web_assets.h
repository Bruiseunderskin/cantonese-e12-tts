#pragma once
static const char WEB_HTML[] = R"HTML(<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Cantonese TTS</title><style>
:root{color-scheme:light dark;--bg:#f5f5f2;--fg:#151515;--card:#fff;--line:#d8d8d0;--accent:#0b6e4f}@media(prefers-color-scheme:dark){:root{--bg:#101211;--fg:#edf1ee;--card:#1b1f1d;--line:#303632;--accent:#45c79a}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.45 system-ui,-apple-system,"Noto Sans TC",sans-serif}main{max-width:720px;margin:0 auto;padding:14px 14px 40px}h1{font-size:1.3rem;margin:.3rem 0 .6rem}h2{font-size:.95rem;margin:0 0 .5rem;letter-spacing:.02em}section{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:12px;margin:10px 0}textarea{width:100%;min-height:96px;font:inherit;padding:10px;border:1px solid var(--line);border-radius:8px;background:transparent;color:inherit}button{font:inherit;padding:11px 14px;border-radius:9px;border:1px solid var(--line);background:var(--card);color:inherit;margin:4px 4px 0 0}button.primary{background:var(--accent);color:#fff;border-color:var(--accent)}button:disabled{opacity:.45}label{display:flex;align-items:center;gap:10px;margin:8px 0}input[type=range]{flex:1}pre{white-space:pre-wrap;word-break:break-all;margin:0;font:13px/1.4 ui-monospace,SFMono-Regular,Menlo,monospace}.grid{display:grid;grid-template-columns:1fr 1fr;gap:6px 12px;font-size:14px}.k{opacity:.65}.muted{opacity:.65;font-size:13px}.msg{min-height:1.4em;color:var(--accent)}
</style></head><body><main>
<h1>廣東話 TTS · ESP32-S3</h1>
<section><h2>文字輸入（raw text）</h2><textarea id="text" placeholder="輸入繁體中文／粵語口語，標點會分段…">你好</textarea>
<div><button class="primary" id="speak">Speak</button><button id="stop">Stop</button><button id="g2p">G2P preview</button><button id="bench">Benchmark</button></div>
<label><span>Volume <span id="volv">30</span>%</span><input id="vol" type="range" min="0" max="100" value="30"></label>
<div class="msg" id="msg"></div></section>
<section><h2>G2P / Tokens</h2><div class="grid"><div><span class="k">Jyutping</span><pre id="jyut"></pre></div><div><span class="k">Tokens</span><pre id="ids"></pre></div></div><div class="muted" id="unk"></div></section>
<section><h2>Status</h2><div class="grid" id="status"></div></section>
<section><h2>Benchmark</h2><pre id="benchlog" class="muted">未執行</pre></section>
</main><script>
const $=id=>document.getElementById(id), msg=$("msg");
async function req(path,opt={}){const r=await fetch(path,opt);let j={};try{j=await r.json()}catch(e){}return {status:r.status,ok:r.ok,json:j}}
function say(t){msg.textContent=t}
async function refresh(){const r=await req("/api/status");if(!r.ok)return;const j=r.json;
const rows=[["狀態",j.state],["Model / Dict",j.model_version+" / "+j.dict_format+" ("+(j.dict_bytes||0)+" B)"],["Heap free / min",j.heap_free+" / "+j.heap_min+" B"],["PSRAM free",j.psram_free+" B"],["Wi-Fi",j.wifi_mode+" "+j.wifi_ip],["Queue / Ring",j.queue+" / "+j.ring],["Underruns",j.underruns],["Last RTF / audio",(j.last_rtf||0).toFixed(3)+" / "+(j.last_audio_s||0).toFixed(2)+"s"],["First audio",(j.last_first_audio_ms||0)+" ms"],["Requests / done / cancel",j.requests+" / "+j.completed+" / "+j.canceled],["Unknown total",j.unknown_total],["Bench",j.bench_running?"running":(j.bench_done?"done":"idle")]];
$("status").innerHTML=rows.map(([k,v])=>"<div><span class='k'>"+k+"</span></div><div>"+v+"</div>").join("");if(typeof j.volume==="number"&&document.activeElement!==$("vol")){$("vol").value=j.volume;$("volv").textContent=j.volume}}
$("speak").onclick=async()=>{const t=$("text").value;if(!t.trim())return say("請輸入文字");say("合成中…");const r=await req("/api/say",{method:"POST",headers:{"Content-Type":"text/plain; charset=utf-8"},body:t});if(r.status===409)return say("Busy（409）— 等播放完或按 Stop");if(!r.ok)return say("錯誤 "+r.status+"："+(r.json.error||""));
say("已送出 request "+r.json.request_id+"（"+r.json.tokens+" tokens／"+r.json.clauses+" clauses）");refresh()};
$("stop").onclick=async()=>{const r=await req("/api/stop",{method:"POST"});say(r.ok?"已停止":"Stop 失敗");refresh()};
$("g2p").onclick=async()=>{const t=$("text").value;if(!t.trim())return;const r=await req("/api/g2p",{method:"POST",headers:{"Content-Type":"text/plain; charset=utf-8"},body:t});if(!r.ok)return say("G2P 錯誤 "+r.status+"："+(r.json.error||""));
$("jyut").textContent=r.json.jyutping||"";$("ids").textContent=(r.json.ids||[]).join(", ");$("unk").textContent="chars="+r.json.chars+" tokens="+r.json.tokens+" unknown="+r.json.unknown.length+(r.json.unknown.length?" ("+r.json.unknown.join(" ")+")":"");say("G2P 完成")};
$("bench").onclick=async()=>{const r=await req("/api/bench",{method:"POST"});say(r.ok?"Benchmark started":"Benchmark 拒絕（"+r.status+" busy）");if(r.ok){$("benchlog").textContent="running…";let n=0;clearInterval(window.bt);window.bt=setInterval(async()=>{const s=await req("/api/status");const j=s.json||{};n++;if(!j.bench_running){clearInterval(window.bt);$("benchlog").textContent=j.bench_done?"Benchmark 完成 — 詳見 serial [BENCH] 及 docs":"Benchmark 未完成／被 cancel";}else if(n%5===0){$("benchlog").textContent="running… "+j.state;}},1000)}};
$("vol").oninput=()=>{$("volv").textContent=$("vol").value};$("vol").onchange=async()=>{const v=$("vol").value;const r=await req("/api/volume",{method:"POST",headers:{"Content-Type":"text/plain"},body:v});say(r.ok?"Volume "+v+"%":"Volume 失敗");};
refresh();setInterval(refresh,1000);</script></body></html>)HTML";
