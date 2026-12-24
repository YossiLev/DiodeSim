// Optional: node tests/client_progress.js
// Exercise the client's real polling/render code with a mocked HTTP response.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const source = fs.readFileSync("diodesim/web/app.js", "utf8");
const elements = new Map();
const rootAttributes = new Set();
const iconChanges = [];
let iconPath = "/favicon.svg";
elements.set("tab-icon", {
  getAttribute: () => iconPath,
  setAttribute: (_, path) => {iconPath = path; iconChanges.push(path);},
});
const paths = [];
let draws = 0;
const first = {step:0, roundtrip:0, fractional_roundtrip:0, time_ns:0};
const last = {step:200, roundtrip:2, fractional_roundtrip:2, time_ns:9.3};
const responses = [
  {status:"running", snapshot_revision:"a", snapshot:first, progress:first, target_roundtrip:2},
  {status:"running", snapshot_revision:"a", progress:{step:164, roundtrip:1, fractional_roundtrip:1.64, time_ns:7.65}, target_roundtrip:2},
  {status:"paused", snapshot_revision:"b", snapshot:last, progress:last, target_roundtrip:2, roundtrip_timing:{seconds:12.5,start_roundtrip:0,end_roundtrip:20}}
];
const context = vm.createContext({
  api:async path => {paths.push(path);return responses.shift();},
  $:id => {if(!elements.has(id))elements.set(id, {});return elements.get(id);},
  fmt:value => String(value), message:() => {}, showContinueChanges:()=>{},
  render:() => {draws++;vm.runInContext("renderProgress()", context);}, encodeURIComponent,
  document: {documentElement: {toggleAttribute(name, on) {
    if (on) rootAttributes.add(name);
    else rootAttributes.delete(name);
  }}},
});
vm.runInContext("let state, studyState, pendingStudyAction=null; let busy=false,polling=false;"+
  source.slice(source.indexOf("function renderProgress()"), source.indexOf("function render(){"))+
  source.slice(source.indexOf("async function refreshState()"), source.indexOf("async function refreshRuns()")), context);
(async () => {
  await vm.runInContext("refreshState()", context);
  assert.equal(draws, 1);
  assert.match(elements.get("sidebar-roundtrip").textContent, /0/);
  assert.match(elements.get("sidebar-timing").textContent, /Waiting/);
  assert.equal(rootAttributes.has("data-calculating"), true);
  assert.equal(iconPath, "/favicon-calculating.svg");
  await vm.runInContext("refreshState()", context);
  assert.equal(draws, 1, "Numeric update must not redraw graphs");
  assert.equal(rootAttributes.has("data-calculating"), true);
  assert.equal(vm.runInContext("state.snapshot.step", context), 0);
  assert.equal(vm.runInContext("state.progress.step", context), 164);
  assert.equal(elements.get("metric-rt").textContent, 1);
  assert.match(elements.get("run-position").textContent, /RT 1.64.*7.65 ns/);
  await vm.runInContext("refreshState()", context);
  assert.equal(draws, 2, "Final snapshot must redraw graphs");
  assert.equal(elements.get("sidebar-roundtrip").textContent, "2");
  assert.equal(elements.get("sidebar-timing").textContent, "12.5 s · 0.625 s / RT average");
  assert.match(elements.get("sidebar-timing-range").textContent, /RT 0–20/);
  assert.equal(rootAttributes.has("data-calculating"), false);
  assert.deepEqual(iconChanges, ["/favicon-calculating.svg", "/favicon.svg"]);
  assert.equal(vm.runInContext("state.snapshot.step", context), 200);
  for (const [status, active] of [["running", true], ["pausing", true], ["paused", false], ["complete", false]]) {
    vm.runInContext(`studyState = {status: ${JSON.stringify(status)}}; renderCalculationStatus()`, context);
    assert.equal(rootAttributes.has("data-calculating"), active, `Sweep status: ${status}`);
    assert.equal(iconPath, active ? "/favicon-calculating.svg" : "/favicon.svg", `Sweep tab icon: ${status}`);
  }
  assert.deepEqual(paths, ["/api/state", "/api/state?since_snapshot=a", "/api/state?since_snapshot=a"]);
  vm.runInContext(source.slice(source.indexOf('async function poll(){'),source.indexOf('\nview();',source.indexOf('async function poll(){'))),context);
  await vm.runInContext('poll()',context);
  assert.equal(paths.length,3,'Idle main run and sweep must not poll');
  vm.runInContext(`let mainPolls=0,studyPolls=0;
    refreshState=async()=>{mainPolls++;state={status:"paused"};};
    refreshStudy=async()=>{studyPolls++;studyState={status:"complete"};pendingStudyAction=null;};
    state={status:"running"};`,context);
  await vm.runInContext('poll();',context);
  await vm.runInContext('poll();',context);
  assert.equal(vm.runInContext('mainPolls',context),1,'Stop main polling after the final state');
  assert.equal(vm.runInContext('studyPolls',context),0,'Idle sweep must not be requested during a main run');
  vm.runInContext('studyState={status:"starting"}',context);
  await vm.runInContext('poll();',context);
  assert.equal(vm.runInContext('studyPolls',context),1,'Starting sweeps must continue polling');
  vm.runInContext('studyState={status:"paused"};pendingStudyAction="resume";',context);
  await vm.runInContext('poll();',context);
  assert.equal(vm.runInContext('studyPolls',context),2,'Resume must poll until the asynchronous command is observed');
  console.log("Client numeric progress / graphical revision checks passed");
})().catch(error => {console.error(error);process.exitCode=1;});
