"""Build index.html, the advisor's claims desk, from the newest demo run.

    python -m golden.demo && python scripts/build_site.py

One static page, no server: every case's audit, the messages and their status, the letters, case 1's conversation,
and a before-you-schedule calculator that uses the same cost-sharing rules as golden/rules.py.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def latest_run() -> Path:
    runs = sorted(p for p in (ROOT / "runs").iterdir() if p.is_dir() and p.name[:2] == "20")
    if not runs:
        sys.exit("No run yet: python -m golden.demo")
    return runs[-1]


def collect(run: Path) -> dict:
    cases = []
    for d in sorted(p for p in run.iterdir() if p.is_dir()):
        r = json.loads((d / "result.json").read_text())
        c = json.loads((ROOT / "data" / "cases" / d.name / "case.json").read_text())
        thread = json.loads((d / "thread.json").read_text()) if (d / "thread.json").exists() else []
        est = json.loads((d / "estimate_before_surgery.json").read_text()) if (d / "estimate_before_surgery.json").exists() else None
        cases.append({"id": d.name, "city": c["family"]["city"], "language": c["family"]["language"], "result": r,
                      "thread": [{"purpose": t["purpose"], "text": t["text"], "intent": t["intent"], "action": t["action"],
                                  "reply": t["reply"]["text"]} for t in thread],
                      "estimate": est, "inputs": sorted(p.name for p in (ROOT / "data" / "cases" / d.name / "inputs").iterdir())})
    return {"run": run.name, "cases": cases}


PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Golden · California claims desk</title>
<style>
:root{--ink:#1d2733;--muted:#5d6b7a;--line:#e3ddd2;--bg:#faf7f1;--card:#fff;--gold:#c8790a;--gold-soft:#fbefd9;--sea:#1f4e79;--sea-soft:#e6eef6;--bad:#b3261e;--bad-soft:#fbe9e7;--ok:#2e7d4f;--ok-soft:#e5f3ea}
*{box-sizing:border-box}body{margin:0;font:15px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;color:var(--ink);background:var(--bg)}
header{padding:22px 28px 14px;border-bottom:1px solid var(--line);background:linear-gradient(90deg,#fff 0,#fff 60%,var(--gold-soft))}
header h1{margin:0;font-size:22px;letter-spacing:.2px}header h1 span{color:var(--gold)}header p{margin:4px 0 0;color:var(--muted);font-size:14px}
.wrap{display:grid;grid-template-columns:270px 1fr;min-height:calc(100vh - 80px)}
nav{border-right:1px solid var(--line);padding:14px 10px;background:#fffdf9}
nav button{display:block;width:100%;text-align:left;border:0;background:none;padding:10px 12px;border-radius:8px;cursor:pointer;font:inherit;color:inherit;margin-bottom:4px}
nav button:hover{background:var(--sea-soft)}nav button.on{background:var(--sea);color:#fff}
nav button small{display:block;opacity:.75;font-size:12.5px}nav .amt{float:right;font-variant-numeric:tabular-nums;font-weight:600}
nav h3{font-size:12px;text-transform:uppercase;letter-spacing:.08em;color:var(--muted);margin:16px 12px 6px}
main{padding:22px 28px 60px;max-width:1150px}
.kpis{display:flex;gap:12px;flex-wrap:wrap;margin:6px 0 18px}.kpi{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:12px 16px;min-width:180px}
.kpi b{display:block;font-size:22px;font-variant-numeric:tabular-nums}.kpi span{color:var(--muted);font-size:13px}.kpi.hl{border-color:var(--gold);background:var(--gold-soft)}
h2{font-size:19px;margin:0 0 2px}h4{margin:22px 0 8px;font-size:14px;text-transform:uppercase;letter-spacing:.06em;color:var(--muted)}
.sub{color:var(--muted);margin:0 0 10px;font-size:14px}
table{border-collapse:collapse;width:100%;background:var(--card);border:1px solid var(--line);border-radius:10px;overflow:hidden;font-size:13.5px}
th,td{padding:8px 10px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}th{background:#f4efe6;font-weight:600;font-size:12.5px}
td.n,th.n{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}tr.over td{background:var(--bad-soft)}
.pill{display:inline-block;padding:1px 8px;border-radius:99px;font-size:12px;font-weight:600}.pill.overcharged{background:var(--bad);color:#fff}
.pill.correct{background:var(--ok-soft);color:var(--ok)}.pill.undercharged{background:var(--sea-soft);color:var(--sea)}.pill.unverifiable{background:#eee;color:#555}
.why{color:var(--muted);font-size:12.5px;margin-top:3px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 16px;margin-bottom:10px}
.msg .st{font-size:12px;color:var(--muted)}.msg .st b{color:var(--gold)}
.tabs button{border:1px solid var(--line);background:#fff;border-radius:8px;padding:6px 12px;margin:0 6px 8px 0;cursor:pointer;font:inherit;font-size:13.5px}
.tabs button.on{background:var(--ink);color:#fff;border-color:var(--ink)}
pre{white-space:pre-wrap;background:#fff;border:1px solid var(--line);border-radius:10px;padding:14px 16px;font:13px/1.5 ui-monospace,Menlo,monospace;margin:0}
.q{border-left:3px solid var(--gold);padding:6px 12px;background:#fff;margin:6px 0;font-size:14px}
.turn{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-bottom:10px}.turn .card{margin:0}.turn em{color:var(--muted);font-size:12.5px;display:block;margin-bottom:4px}
.calc label{display:block;font-size:13px;color:var(--muted);margin:8px 0 3px}.calc input,.calc select{width:100%;padding:7px 9px;border:1px solid var(--line);border-radius:8px;font:inherit}
.calc .grid{display:grid;grid-template-columns:repeat(4,1fr);gap:10px}.calc .out{font-size:17px;margin-top:12px}.calc .out b{color:var(--gold)}
.note{font-size:13px;color:var(--muted)}footer{color:var(--muted);font-size:12.5px;padding:14px 28px;border-top:1px solid var(--line)}
@media (max-width:820px){.wrap{grid-template-columns:1fr}nav{border-right:0;border-bottom:1px solid var(--line)}.turn,.calc .grid{grid-template-columns:1fr}main{padding:16px}}
</style>
</head>
<body>
<header><h1><span>Golden</span> · California claims desk</h1>
<p>Every line of the plan's Explanation of Benefits checked against the plan's own Evidence of Coverage and California law. Synthetic demo cases; every person, provider, plan and company is fictional. Run __RUN__.</p></header>
<div class="wrap"><nav id="nav"></nav><main id="main"></main></div>
<footer>Golden does the arithmetic in plain Python and drafts the letters; nothing is sent until the family approves it. It is not legal advice.</footer>
<script>
const DATA = __DATA__;
const LANG = {en:"English",es:"Spanish",zh:"Chinese",vi:"Vietnamese",tl:"Tagalog",ko:"Korean"};
const usd = c => c == null ? "–" : (c < 0 ? "-" : "") + "$" + (Math.abs(c) / 100).toLocaleString("en-US", {minimumFractionDigits: 2, maximumFractionDigits: 2});
const esc = s => String(s ?? "").replace(/[&<>"]/g, ch => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[ch]));
const CAUSE = {er_copay_admitted:"ER copay charged although admitted", knock_on:"knock-on from the error above",
  emergency_out_of_network:"emergency care charged as out-of-network", surprise_bill:"surprise bill (AB 72)",
  preventive:"preventive care charged", insulin_cap:"insulin above the $35 cap", oop_max:"charged after the out-of-pocket maximum",
  deductible:"too much deductible", other:"does not follow the plan"};

function nav(active) {
  let h = "<h3>Cases</h3>";
  for (const c of DATA.cases) {
    const a = c.result.audit;
    h += `<button class="${c.id === active ? "on" : ""}" onclick="show('${c.id}')"><span class="amt">${usd(a.overcharged)}</span>
      ${esc(c.result.case.patient)}<small>${esc(c.city)} · ${LANG[c.language] || c.language} · ${esc(c.result.plan.regulator)}</small></button>`;
  }
  h += `<h3>Tools</h3><button class="${active === "calc" ? "on" : ""}" onclick="show('calc')">Before you schedule<small>What will I pay? Should I sign?</small></button>`;
  document.getElementById("nav").innerHTML = h;
}

function show(id) {
  nav(id);
  location.hash = id;
  const m = document.getElementById("main");
  if (id === "calc") { m.innerHTML = calcHtml(); calc(); return; }
  const c = DATA.cases.find(x => x.id === id), r = c.result, a = r.audit;
  let h = `<h2>${esc(r.case.patient)} · ${esc(r.encounter.type)}</h2>
    <p class="sub">${esc(r.facility.name)} · ${esc(r.encounter.diagnosis || "")} · ${esc(r.plan.name)} (${esc(r.plan.regulator)}) · plan rules quoted from its EOC: ${r.plan.quotes_verified_in_eoc ? "verified word for word" : "NOT verified"}</p>
    <div class="kpis"><div class="kpi"><span>The EOB says the family owes</span><b>${usd(a.eob_patient)}</b></div>
    <div class="kpi"><span>Under the plan and the law</span><b>${usd(a.expected_patient)}</b></div>
    <div class="kpi hl"><span>Overcharged: ask the plan for</span><b>${usd(a.overcharged)}</b></div>`;
  const notOwed = a.surprise_bills.reduce((s, x) => s + x.not_owed, 0);
  if (notOwed) h += `<div class="kpi"><span>Surprise bill not owed</span><b>${usd(notOwed)}</b></div>`;
  h += `</div><h4>Every line of the EOB</h4><table><tr><th>Service</th><th class="n">Billed</th><th class="n">Allowed</th><th class="n">EOB: family pays</th><th class="n">Plan's rules</th><th>Verdict</th></tr>`;
  for (const l of a.lines) {
    h += `<tr class="${l.verdict === "overcharged" ? "over" : ""}"><td>${esc(l.description)}<div class="why">${esc(l.code)}${l.provider ? " · " + esc(l.provider) : ""} · ${esc(l.reasons.join(". "))}</div></td>
      <td class="n">${usd(l.billed)}</td><td class="n">${usd(l.allowed)}</td><td class="n">${usd(l.eob_patient)}</td><td class="n">${usd(l.expected_patient)}</td>
      <td><span class="pill ${l.verdict}">${l.verdict}</span>${l.cause ? `<div class="why">${CAUSE[l.cause] || l.cause}</div>` : ""}</td></tr>`;
  }
  h += `</table>`;
  const qs = [...r.questions.for_plan.map(q => "Plan: " + q), ...r.questions.for_hospital.map(q => "Hospital: " + q), ...r.questions.for_family.map(q => "Family: " + q)];
  if (r.fair_pricing) h += `<h4>Hospital Fair Pricing Act</h4><div class="q">${r.fair_pricing.eligible ? "<b>Eligible to apply.</b> " : "Not eligible. "}${esc(r.fair_pricing.why)}</div>`;
  if (qs.length) h += `<h4>Questions</h4>` + qs.map(q => `<div class="q">${esc(q)}</div>`).join("");
  h += `<h4>Messages to the family (waiting for approval)</h4>`;
  for (const msg of r.messages) h += `<div class="card msg"><div class="st">To the family, in ${LANG[msg.language] || msg.language} · <b>${esc(msg.status.replace("_", " "))}</b>${msg.hold_reasons.length ? " · " + esc(msg.hold_reasons.join("; ")) : ""}</div><p>${esc(msg.text)}</p></div>`;
  const letters = [["grievance", "Grievance to the plan"], ["complaint", "Complaint to the state (held)"], ["hospital", "To the hospital"]]
    .filter(([k]) => r.drafts[k]).map(([k, t]) => [t, r.drafts[k]]);
  (r.drafts.provider_letters || []).forEach(p => letters.push(["To " + p.provider.replace(" (fictional)", ""), p.text]));
  if (letters.length) {
    h += `<h4>Letters</h4><div class="tabs">` + letters.map(([t], i) => `<button class="${i ? "" : "on"}" onclick="tab(this,${i})">${esc(t)}</button>`).join("") + `</div>`;
    h += letters.map(([, body], i) => `<pre data-tab="${i}" style="${i ? "display:none" : ""}">${esc(body)}</pre>`).join("");
  }
  if (c.thread.length) {
    h += `<h4>The conversation after the first message</h4>`;
    for (const t of c.thread) h += `<div class="turn"><div class="card"><em>${esc(t.purpose)}</em>${esc(t.text)}</div><div class="card"><em>${esc(t.intent || "no intent fits")} → ${esc(t.action)}</em>${esc(t.reply)}</div></div>`;
  }
  h += `<h4>Documents</h4><p class="note">${c.inputs.map(f => `<a href="data/cases/${c.id}/inputs/${f}">${esc(f)}</a>`).join(" · ")}</p>`;
  m.innerHTML = h;
}

function tab(btn, i) {
  btn.parentNode.querySelectorAll("button").forEach(b => b.classList.remove("on")); btn.classList.add("on");
  document.querySelectorAll("pre[data-tab]").forEach(p => p.style.display = p.dataset.tab == i ? "" : "none");
}

function calcHtml() {
  return `<h2>Before you schedule</h2><p class="sub">What a planned procedure will cost under your plan, and what changes if you sign an out-of-network consent form. Same rules as the audit: deductible, then coinsurance, up to the out-of-pocket maximum. Use the plan's own cost estimator for the allowed amounts.</p>
  <div class="card calc"><div class="grid">
   <div><label>Deductible ($)</label><input id="ded" type="number" value="3500"></div><div><label>Deductible already met ($)</label><input id="dedm" type="number" value="3500"></div>
   <div><label>Coinsurance (%)</label><input id="co" type="number" value="20"></div><div><label>Out-of-pocket maximum ($)</label><input id="oop" type="number" value="7000"></div>
   <div><label>Out-of-pocket already met ($)</label><input id="oopm" type="number" value="4120"></div>
   <div><label>Facility allowed ($)</label><input id="fac" type="number" value="7900"></div><div><label>Surgeon allowed ($)</label><input id="sur" type="number" value="1850"></div>
   <div><label>Other in-network items allowed ($)</label><input id="oth" type="number" value="310"></div>
   <div><label>Anesthesia allowed ($)</label><input id="an" type="number" value="1120"></div>
   <div><label>Anesthesiologist's own charge ($)</label><input id="anb" type="number" value="2800"></div><div><label>Anesthesiologist in network?</label><select id="ann"><option value="out">No</option><option value="in">Yes</option></select></div>
   <div><label>Out-of-network deductible left ($)</label><input id="oonl" type="number" value="7000"></div><div><label>Out-of-network coinsurance (%)</label><input id="ooc" type="number" value="40"></div>
  </div><div class="out" id="out"></div><p class="note">Filled in with case 2 (Kevin, San Jose). California AB 72: at an in-network facility, an out-of-network doctor can charge only your in-network share unless you sign a consent form in advance. You do not have to sign it.</p></div>`;
}

function calc() {
  const v = id => parseFloat(document.getElementById(id).value) || 0;
  document.querySelectorAll(".calc input,.calc select").forEach(e => e.oninput = calc);
  const inShare = (amounts) => { let dl = Math.max(0, v("ded") - v("dedm")), room = Math.max(0, v("oop") - v("oopm")), t = 0;
    for (const a of amounts) { const d = Math.min(a, dl); dl -= d; let s = d + (a - d) * v("co") / 100; s = Math.min(s, room); room -= s; t += s; } return t; };
  const out = document.getElementById("ann").value === "out";
  const protectedTotal = inShare([v("fac"), v("sur"), v("oth"), v("an")]);
  let h = `Without signing anything: about <b>${usd(Math.round(protectedTotal * 100))}</b>.`;
  if (out) {
    const base = inShare([v("fac"), v("sur"), v("oth")]), d = Math.min(v("an"), v("oonl")), plan = v("an") - d - (v("an") - d) * v("ooc") / 100;
    const signed = base + (v("anb") - plan);
    h += ` If you sign the anesthesiologist's out-of-network consent: up to <b>${usd(Math.round(signed * 100))}</b>.`;
  }
  document.getElementById("out").innerHTML = h;
}

show(location.hash.slice(1) && (location.hash.slice(1) === "calc" || DATA.cases.some(c => c.id === location.hash.slice(1))) ? location.hash.slice(1) : DATA.cases[0].id);
</script>
</body>
</html>
"""


def main() -> None:
    run = latest_run()
    data = collect(run)
    html = PAGE.replace("__DATA__", json.dumps(data, ensure_ascii=False).replace("</", "<\\/")).replace("__RUN__", run.name)
    (ROOT / "index.html").write_text(html)
    print(f"wrote index.html from runs/{run.name}")


if __name__ == "__main__":
    main()
