// Renders every dashboard view for every release, experiment and selection without a browser (used by
// test_submission_bundle.py and test_static_site.py). Usage: node dashboard_render.js <dashboard.html>
// Prints one JSON line: {kind, views, releases, graphs, cases, fails: [...], probes: {...}}.
"use strict";
const fs = require("fs");
const vm = require("vm");

const page = fs.readFileSync(process.argv[2], "utf8");
const grab = (id) => {
  const open = '<script id="' + id + '" type="application/json">';
  const start = page.indexOf(open);
  if (start < 0) throw new Error("missing " + id);
  const body = page.slice(start + open.length, page.indexOf("</script>", start));
  return JSON.parse(body.split("<\\!--").join("<!--").split("<\\/").join("</"));
};
const open = "<script>\n";
const at = page.lastIndexOf(open);
const app = page.slice(at + open.length, page.indexOf("</script>", at));
const ctx = { console };
vm.createContext(ctx);
vm.runInContext(app, ctx);
const A = ctx.AAHDashboard;
const data = grab("aah-data");
const info = A.init(data, grab("aah-figures"));
// Word boundaries: a real test name such as test_undefined_value is data, not a rendering bug.
const bad = /\bundefined\b|\bNaN\b|\[object Object\]|화면을 그리는 중 오류/;
const fails = [];
const probes = {};
const graphs = new Set();
const cases = new Set();
const repos = new Set();
let views = 0;
const enc = encodeURIComponent;
const check = (label, html) => {
  views += 1;
  const m = html.match(bad);
  if (m) fails.push(label + " :: " + html.slice(Math.max(0, m.index - 100), m.index + 40));
  return html;
};

probes.overview = check("overview default", A.view(A.parseHash("#overview")));
for (const rid of info.releases) {
  const scope = A.options({ tab: "overview", release: rid });
  probes["release:" + rid] = check("overview " + rid, A.view(A.parseHash("#overview?release=" + enc(rid))));
  for (const e of scope.exps) {
    const base = "release=" + enc(rid) + "&exp=" + enc(e);
    for (const tab of ["overview", "benchmark", "replay", "compare"]) {
      probes[tab + ":" + rid + ":" + e] = check(tab + " " + rid + " " + e, A.view(A.parseHash("#" + tab + "?" + base)));
    }
    for (const task of Object.keys((data.experiments[e] || {}).tasks || {})) {
      for (const c of A.COND) {
        // Old "#trace" and "#context" links open the same run in the Trajectory view.
        check("trace " + base + " " + task + " " + c, A.view(A.parseHash("#trace?" + base + "&task=" + task + "&cond=" + c)));
        check("context " + base + " " + task + " " + c, A.view(A.parseHash("#context?" + base + "&task=" + task + "&cond=" + c)));
      }
    }
    const o = A.options({ tab: "replay", release: rid, exp: e });
    for (const g of o.graphKeys) {
      graphs.add(g);
      const [x, run, iv] = g.split("|");
      probes["graph:" + g] = check("graph " + g, A.view(A.parseHash("#replay?" + base + "&case=" + enc(x + "|" + run) + "&sub=graph&giv=" + enc(iv))));
      // An old "#graph?graph=<exp>|<run>|<intervention>" link opens the same diagnosis record.
      check("old graph link " + g, A.view(A.parseHash("#graph?" + base + "&graph=" + enc(g))));
    }
    for (const k of o.caseKeys) {
      cases.add(k);
      for (let s = 0; s < info.steps; s += 1) {
        check("replay " + k + " " + s, A.view(A.parseHash("#replay?" + base + "&case=" + enc(k) + "&step=" + s)));
      }
      for (const sub of ["graph", "context"]) probes["sub:" + sub + ":" + k] = check(sub + " " + k, A.view(A.parseHash("#replay?" + base + "&case=" + enc(k) + "&sub=" + sub)));
      // every run on the left with its default partner, and against every run of the same task on the right
      check("compare " + k, A.view(A.parseHash("#compare?" + base + "&left=" + enc(k))));
    }
    for (const k of o.caseKeys) {
      const task = (data.experiments[e].runs[k.split("|")[1]] || {}).task_id;
      for (const k2 of o.caseKeys.filter((x) => (data.experiments[e].runs[x.split("|")[1]] || {}).task_id === task)) check("compare " + k + " " + k2, A.view(A.parseHash("#compare?" + base + "&left=" + enc(k) + "&right=" + enc(k2))));
    }
  }
}
probes.badHash = check("bad hash", A.view(A.parseHash("#nope?release=zzz&exp=zzz&task=Q&cond=Z&step=99&graph=x&case=y")));
if (A.picks) {
  probes.picks = JSON.stringify(A.picks({}), (k, v) => (k === "run" || k === "iv" || k === "exp" && typeof v === "object" ? undefined : v));
  probes.badGraph = check("bad graph", A.view(A.parseHash("#graph?graph=nope")));
  probes.badIv = check("bad intervention", A.view(A.parseHash("#replay?sub=graph&giv=nope")));
  probes.badCase = check("bad case", A.view(A.parseHash("#replay?case=nope")));
  probes.badCompare = check("bad compare", A.view(A.parseHash("#compare?left=nope&right=nope")));
}
if (A.wfSteps) {
  // Workflow Graph step assignment over every public run: sequence order never moves backwards, the first Codex turn is
  // step 0, the recovery hand-off (RECOVERY_CONTEXT → RUN) is step 6 and finalisation is the last step.
  const runs = Object.values(data.experiments || {}).flatMap((e) => Object.values(e.runs || {}))
    .concat((data.synthetic || []).flatMap((s) => Object.values(s.runs || {})));
  const bad = [];
  let loops = 0;
  for (const r of runs) {
    const tr = r.transitions || [];
    const st = A.wfSteps(tr);
    st.forEach((s, i) => {
      const t = tr[i];
      if (s < 0 || s > info.steps - 1 || (i && s < st[i - 1])) bad.push(r.run_id + " #" + t.seq + " step " + s);
      if (t.from === "RECOVERY_CONTEXT" && t.to === "RUN") { loops += 1; if (s !== 6) bad.push(r.run_id + " recovery hand-off at step " + s); }
      if ((t.to === "FINALIZE" || t.to === "REPORT") && s !== info.steps - 1) bad.push(r.run_id + " " + t.to + " at step " + s);
    });
    const firstRun = tr.findIndex((t) => t.to === "RUN");
    if (firstRun >= 0 && st[firstRun] !== 0) bad.push(r.run_id + " first RUN at step " + st[firstRun]);
  }
  probes.wfCheck = { runs: runs.length, loops, bad };
  const pk = A.picks({});
  if (pk && pk.ok) {
    const key = "#replay?case=" + enc(pk.exp + "|" + pk.ok.run_id) + "&step=";
    probes.wfStart = check("wf start", A.view(A.parseHash(key + "0")));
    probes.wfLoop = check("wf loop", A.view(A.parseHash(key + "6")));
    probes.wfEnd = check("wf end", A.view(A.parseHash(key + String(info.steps - 1))));
  }
  if (pk && pk.fail) probes.wfFail = check("wf fail", A.view(A.parseHash("#replay?case=" + enc(pk.exp + "|" + pk.fail.run_id) + "&step=" + String(info.steps - 1))));
}
if (A.stamp) probes.stamps = [A.stamp("2026-11-27T21:30:00Z"), A.stamp("2026-12-31T15:05:00Z"), A.stamp("2026-11-27T12:12:33Z")];
const summary = { kind: info.kind, releases: info.releases.length, graphs: graphs.size, cases: cases.size, repos: repos.size, steps: info.steps };
A.init(null, {});
probes.empty = A.view(A.parseHash("#overview"));
A.init({ experiments: {}, synthetic: { runs: {} } }, {});
for (const tab of ["overview", "benchmark", "trace", "graph", "context", "replay", "compare", "audit"]) {
  check("no experiments " + tab, A.view(A.parseHash("#" + tab)));
}
A.init({ schema_version: "1.0", catalog: { releases: [], experiments: [] }, experiments: {}, synthetic: [], releases: {} }, {});
for (const tab of ["overview", "benchmark", "trace", "graph", "context", "replay", "compare", "audit"]) {
  check("empty site " + tab, A.view(A.parseHash("#" + tab)));
}
process.stdout.write(JSON.stringify({ views, ...summary, fails, probes }) + "\n");
