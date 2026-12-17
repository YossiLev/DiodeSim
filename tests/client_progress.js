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
const first = {step:0, fractional_roundtrip:0, time_ns:0};
const last = {step:100, fractional_roundtrip:1, time_ns:4.65};
const responses = [
  {status:"running", snapshot_revision:"a", snapshot:first, progress:first, target_roundtrip:1},
  {status:"running", snapshot_revision:"a", progress:{step:64, fractional_roundtrip:.64, time_ns:3}, target_roundtrip:1},
  {status:"paused", snapshot_revision:"b", snapshot:last, progress:last, target_roundtrip:1, roundtrip_timing:{seconds:12.5,start_roundtrip:0,end_roundtrip:20}}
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
vm.runInContext("let state, studyState; let busy=false;"+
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
  assert.equal(vm.runInContext("state.progress.step", context), 64);
  assert.match(elements.get("run-position").textContent, /RT 0.64.*3 ns/);
  await vm.runInContext("refreshState()", context);
  assert.equal(draws, 2, "Final snapshot must redraw graphs");
  assert.equal(elements.get("sidebar-roundtrip").textContent, "1");
  assert.equal(elements.get("sidebar-timing").textContent, "12.5 s · 0.625 s / RT average");
  assert.match(elements.get("sidebar-timing-range").textContent, /RT 0–20/);
  assert.equal(rootAttributes.has("data-calculating"), false);
  assert.deepEqual(iconChanges, ["/favicon-calculating.svg", "/favicon.svg"]);
  assert.equal(vm.runInContext("state.snapshot.step", context), 100);
  for (const [status, active] of [["running", true], ["pausing", true], ["paused", false], ["complete", false]]) {
    vm.runInContext(`studyState = {status: ${JSON.stringify(status)}}; renderCalculationStatus()`, context);
    assert.equal(rootAttributes.has("data-calculating"), active, `Sweep status: ${status}`);
    assert.equal(iconPath, active ? "/favicon-calculating.svg" : "/favicon.svg", `Sweep tab icon: ${status}`);
  }
  assert.deepEqual(paths, ["/api/state", "/api/state?since_snapshot=a", "/api/state?since_snapshot=a"]);
  console.log("Client numeric progress / graphical revision checks passed");
})().catch(error => {console.error(error);process.exitCode=1;});
