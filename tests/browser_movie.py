"""On-demand recording and movie controls in a real browser."""
import argparse
import base64
import json
from pathlib import Path
import time
import urllib.request

import websocket


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--cdp-port", type=int, default=9222)
    args = parser.parse_args()
    address = f"http://127.0.0.1:{args.port}"
    debugger = f"http://127.0.0.1:{args.cdp_port}"
    request = urllib.request.Request(debugger+"/json/new?"+address+"/#diode", method="PUT")
    page = json.load(urllib.request.urlopen(request))
    ws = websocket.create_connection(page["webSocketDebuggerUrl"], origin=f"http://localhost:{args.cdp_port}", timeout=20)
    serial, errors = 0, []

    def call(method, params=None):
        nonlocal serial
        serial += 1
        ident = serial
        ws.send(json.dumps({"id": ident, "method": method, "params": params or {}}))
        while True:
            response = json.loads(ws.recv())
            if response.get("method") == "Runtime.exceptionThrown":
                errors.append(response["params"]["exceptionDetails"])
            if response.get("id") == ident:
                if "error" in response:
                    raise AssertionError(response["error"])
                return response.get("result", {})

    def evaluate(expression):
        result = call("Runtime.evaluate", {"expression": expression, "awaitPromise": True, "returnByValue": True})
        if "exceptionDetails" in result:
            raise AssertionError(result["exceptionDetails"])
        return result.get("result", {}).get("value")

    def wait(expression):
        end = time.monotonic()+20
        while time.monotonic() < end:
            if evaluate(expression):
                return
            time.sleep(.1)
        raise AssertionError("Timed out: "+expression)

    def edit(ident, value, event="input"):
        evaluate(f'(()=>{{const e=document.getElementById({json.dumps(ident)});e.value={json.dumps(str(value))};e.dispatchEvent(new Event({json.dumps(event)},{{bubbles:true}}));}})()')

    def result(path):
        return evaluate("DiodeOpticsUI.getResult()."+path)

    call("Runtime.enable")
    call("Page.enable")
    call("Page.navigate", {"url":address+"/#diode"})
    call("Emulation.setDeviceMetricsOverride", {"width":1700,"height":1200,"deviceScaleFactor":1,"mobile":False})
    wait('typeof DiodeMovie!=="undefined" && !!state?.snapshot && !busy')
    evaluate('(async()=>{await api("/api/reset",{config:{...defaults,nx:16,nz:20,temporal_substeps:2,arm_mode:"delay_only"}});await refreshState();})()')
    assert evaluate('document.getElementById("movie-player").hidden')
    evaluate('document.getElementById("record-next").click()')
    wait('state?.recording_status==="ready" && state.status==="paused" && !busy')
    assert evaluate('state.snapshot.roundtrip') == 1
    assert not evaluate('document.getElementById("movie-player").hidden')
    assert evaluate('document.querySelectorAll("#movie-clip option").length') >= 2
    # View controls act on both directions and preserve the simulation state.
    original_step=evaluate('state.snapshot.step')
    evaluate('document.querySelector("input[name=beam-view][value=phase]").click()')
    assert evaluate('document.getElementById("plus-intensity-card").hidden && document.getElementById("minus-intensity-card").hidden')
    assert evaluate('!document.getElementById("plus-phase-card").hidden && !document.getElementById("minus-phase-card").hidden')
    assert not evaluate('document.getElementById("phase-key").hidden')
    evaluate('document.querySelector("input[name=beam-view][value=both]").click()')
    assert evaluate('["plus","minus"].every(side=>!document.getElementById(side+"-phase-card").hidden&&!document.getElementById(side+"-intensity-card").hidden)')
    edit("phase-fade",5)
    assert evaluate('DiodePhase.threshold') == .05
    assert evaluate('state.snapshot.step') == original_step
    peak=evaluate('state.recording.clips[0].peak_frame')
    edit("movie-time",peak)
    wait('!!DiodeMovie.frame && document.getElementById("movie-time-label").textContent.includes("+0 ps")')
    assert evaluate('selectedDiodeFrame().animation')
    assert evaluate('selectedDiodeFrame().phases.plus.length') == 20
    assert evaluate('selectedDiodeFrame().near.phases.minus.length') == 40
    assert evaluate('selectedDiodeFrame().phases.plus.every((row,z)=>row.every((v,x)=>Math.abs(Math.sin(v)-Math.sin(state.snapshot.diode_captures.events[0].phases.plus[z][x]))<2e-6))')
    assert evaluate('selectedDiodeFrame().maps.plus.length') == 20
    assert evaluate('selectedDiodeFrame().maps.minus[0].length') == 16
    assert evaluate('selectedDiodeFrame().near.z_mm[0]<0 && selectedDiodeFrame().near.z_mm.at(-1)>5')
    assert evaluate('selectedDiodeFrame().near.plus.length') == 40
    for z in (-2.5,7.5):
        evaluate(f'document.getElementById("slice-z").value="{z}";document.getElementById("slice-z").dispatchEvent(new Event("input"))')
        assert evaluate(f'opticalSlice(selectedDiodeFrame(),{z}).every(row=>row.length===16)')
    assert evaluate('document.getElementById("map-status").textContent.includes("Recorded RT 1")')
    assert evaluate('DiodeMovie.frame.maps.plus.every((row,z)=>row.every((v,x)=>Math.abs(v-state.snapshot.diode_captures.events[0].maps.plus[z][x])<=Math.abs(v)*1e-6+1e-20))')
    last=evaluate('Number(document.getElementById("movie-time").max)')
    edit("movie-time",last)
    edit("movie-time",0)
    wait('document.getElementById("movie-time-label").textContent.includes("frame 1/")')
    evaluate('document.getElementById("movie-next").click()')
    wait('document.getElementById("movie-time-label").textContent.includes("frame 2/")')
    evaluate('document.getElementById("movie-back").click()')
    wait('document.getElementById("movie-time-label").textContent.includes("frame 1/")')
    evaluate('document.getElementById("movie-play").click()')
    wait('Number(document.getElementById("movie-time").value)>=3')
    evaluate('document.getElementById("movie-play").click()')
    assert evaluate('document.getElementById("movie-play").textContent') == "Play beam intensity"
    assert evaluate('state.snapshot.roundtrip') == 1
    edit("movie-clip",1,"change")
    wait('document.getElementById("map-status").textContent.includes("moment 2")')
    for width in [1700,1100,390]:
        call("Emulation.setDeviceMetricsOverride", {"width":width,"height":1200,"deviceScaleFactor":1,"mobile":False})
        assert not evaluate('document.documentElement.scrollWidth>innerWidth+2'), width
    call("Emulation.setDeviceMetricsOverride", {"width":1700,"height":1400,"deviceScaleFactor":1,"mobile":False})
    evaluate('document.getElementById("large-text-toggle").click();document.getElementById("movie-controls").scrollIntoView()')
    assert not evaluate('document.documentElement.scrollWidth>innerWidth+2')
    screenshot=call("Page.captureScreenshot", {"format":"png"})
    Path("/tmp/diodesim-movie-browser.png").write_bytes(base64.b64decode(screenshot["data"]))
    evaluate('document.getElementById("movie-exit").click()')
    assert evaluate('DiodeMovie.frame===null && !selectedDiodeFrame().animation')
    assert evaluate('document.getElementById("map-status").textContent.includes("Captured moment")')
    evaluate('document.getElementById("continue").click()')
    wait('state.status==="paused" && state.snapshot.roundtrip===2 && !busy')
    assert evaluate('state.recording.roundtrip') == 1
    call("Page.reload", {"ignoreCache":True})
    wait('typeof DiodePhase!=="undefined" && typeof state!=="undefined" && !!state?.snapshot && DiodePhase.mode==="both"')
    assert evaluate('DiodePhase.threshold') == .05
    evaluate('document.querySelector("input[name=beam-view][value=intensity]").click()')
    assert evaluate('document.getElementById("plus-phase-card").hidden && !document.getElementById("plus-intensity-card").hidden')
    # Local full-RT diode diagnostics: editable x probes and shared time axes.
    evaluate('location.hash="diagnostics"')
    wait('!document.getElementById("diagnostics").hidden')
    assert evaluate('document.querySelectorAll("#diode-probes-card canvas").length') == 3
    assert evaluate('state.snapshot.diode_probes.complete')
    assert evaluate('document.getElementById("probe-title-1").textContent.includes("80")')
    edit("probe-x-1",65)
    evaluate('drawAll()')
    assert evaluate('document.getElementById("probe-x-1").value') == "65"
    evaluate('document.getElementById("apply-probes").click()')
    wait('!busy && state.snapshot.diode_probes.samples===0')
    assert evaluate('state.snapshot.step') == evaluate('state.snapshot.derived.roundtrip_steps*2')
    evaluate('document.getElementById("continue").click()')
    wait('state.status==="paused" && state.snapshot.roundtrip===3 && !busy')
    assert evaluate('state.snapshot.diode_probes.complete')
    assert evaluate('document.getElementById("probe-title-1").textContent.includes("65")')
    for width in [1700,1100,390]:
        call("Emulation.setDeviceMetricsOverride", {"width":width,"height":1200,"deviceScaleFactor":1,"mobile":False})
        assert not evaluate('document.documentElement.scrollWidth>innerWidth+2'), width
    call("Emulation.setDeviceMetricsOverride", {"width":1700,"height":1700,"deviceScaleFactor":1,"mobile":False})
    evaluate('document.getElementById("diode-probes-card").scrollIntoView()')
    screenshot=call("Page.captureScreenshot", {"format":"png"})
    Path("/tmp/diodesim-probes-browser.png").write_bytes(base64.b64decode(screenshot["data"]))
    # End-mirror selection overlays a phase-sensitive external Fourier screen.
    for side in ("left", "right"):
        edit("observation",side+"_mirror","change")
        assert not evaluate('document.getElementById("mirror-screen-legend").hidden')
        assert evaluate('document.getElementById("mirror-screen-legend").textContent.includes("10 cm")')
        overlay=evaluate('(()=>{const original=chart;let curves;chart=(id,series,...args)=>{if(id==="spatial-chart")curves=series;original(id,series,...args);};try{drawAll();}finally{chart=original;}return curves;})()')
        assert len(overlay) == 2 and overlay[1]['dashed']
        assert max(overlay[1]['y']) == 1
        assert overlay[1]['unit'] == "μm"
    evaluate('document.getElementById("mirror-description").scrollIntoView()')
    screenshot=call("Page.captureScreenshot", {"format":"png"})
    Path("/tmp/diodesim-mirror-screen-browser.png").write_bytes(base64.b64decode(screenshot["data"]))
    edit("observation","left_in","change")
    assert evaluate('document.getElementById("mirror-screen-legend").hidden')
    # Independent deterministic single-pulse bench; main state is untouched.
    main_step=evaluate('state.snapshot.step')
    evaluate('location.hash="beamtest"')
    wait('!document.getElementById("beamtest").hidden && typeof DiodeBeamTest!=="undefined"')
    edit("test-duration",20)
    edit("test-energy",9)
    edit("test-position",-10)
    edit("test-order",2,"change")
    edit("config-power_density_scale",4,"input")
    assert evaluate('document.getElementById("test-scale")===null')
    evaluate('document.getElementById("test-create").click()')
    wait('!!DiodeBeamTest.getState() && !document.getElementById("test-advance").disabled')
    assert evaluate('DiodeBeamTest.getState().initial_energy_pj') > 8.999999
    assert evaluate('DiodeBeamTest.getState().config.power_density_scale')==4
    assert evaluate('DiodeBeamTest.getState().step') == 0
    edit("test-steps",17)
    evaluate('document.getElementById("test-advance").click()')
    wait('DiodeBeamTest.getState()?.step===17 && !document.getElementById("test-advance").disabled')
    assert abs(evaluate('DiodeBeamTest.getState().energy_ratio')-1)<1e-10
    edit("test-x",80,"change")
    wait('DiodeBeamTest.getState()?.requested_x_um===80')
    assert evaluate('DiodeBeamTest.getState().step') == 17
    evaluate('document.getElementById("test-align").click()')
    wait('!document.getElementById("test-align").disabled')
    assert evaluate('DiodeBeamTest.getState().step') == 17
    evaluate('document.getElementById("test-advance").click()')
    wait('DiodeBeamTest.getState()?.step===34 && !document.getElementById("test-advance").disabled')
    assert evaluate('state.snapshot.step') == main_step
    edit('test-sweep-from',3)
    edit('test-sweep-through',6)
    edit('test-sweep-increment',1.5)
    edit('test-sweep-steps',17)
    evaluate('document.getElementById("test-sweep-start").click()')
    wait('DiodeBeamTest.getSweep().status==="complete" && DiodeBeamTest.getSweep().completed.length===3')
    assert evaluate('DiodeBeamTest.getSweep().completed.every(p=>p.steps===17 && p.status==="complete")')
    assert evaluate('document.getElementById("test-sweep-results").children.length')==3
    assert evaluate('document.getElementById("test-sweep-profile-legend").children.length')==4
    assert evaluate('DiodeBeamTest.getSweep().completed.every(p=>p.profile && p.profile.x.length===p.profile.y.length && p.profile.x.includes(0))')
    assert evaluate('new Set([...document.getElementById("test-sweep-profile-legend").children].map(e=>e.style.borderLeftColor)).size')==4
    assert evaluate('DiodeBeamTest.getSweep().initial_profile.energy_pj')==3
    edit("test-sweep-profile-alignment","time","change")
    edit("test-sweep-profile-scale","tops","change")
    assert evaluate('document.getElementById("test-sweep-profile-caption").textContent.includes("share the cavity time axis")')
    assert evaluate('document.getElementById("test-sweep-profile-caption").textContent.includes("scaled to 1")')
    assert evaluate('DiodeBeamTest.getSweep().completed.every(p=>p.carrier_history && p.carrier_history.samples===18 && p.carrier_history.absorber.x[0]===0 && p.carrier_history.gain.x[0]===0)')
    assert evaluate('document.getElementById("test-sweep-carrier-caption").textContent.includes("without peak alignment")')
    for window in [20,500,0,100]:
        edit('test-view',window,'change')
        wait(f'DiodeBeamTest.getState()?.view_ps==={window}')
        if window:
            assert evaluate(f'document.getElementById("test-sweep-profile-caption").textContent.includes("Window {window} ps")')
            assert evaluate('document.getElementById("test-sweep-carrier-caption").textContent.includes("strongest departure")')
        else:
            assert evaluate('document.getElementById("test-sweep-carrier-caption").textContent.includes("complete recorded time range")')
        assert evaluate('DiodeBeamTest.getState().step')==34
    assert not evaluate('document.getElementById("test-sweep-export").disabled')
    assert evaluate('DiodeBeamTest.getState().step')==34
    assert evaluate('state.snapshot.step')==main_step
    wait('!busy && !polling && state.status==="paused" && DiodeBeamTest.getSweep().status==="complete"')
    # A visible but finished bench must leave the network quiet, including the
    # independent main-run and main-sweep polling loops.
    time.sleep(.3)
    evaluate('globalThis.idleRequests=[];globalThis.idleObserver=new PerformanceObserver(list=>{for(const e of list.getEntries())if(new URL(e.name).pathname.startsWith("/api/"))idleRequests.push(e.name);});idleObserver.observe({entryTypes:["resource"]})')
    time.sleep(2.2)
    assert evaluate('idleRequests')==[], evaluate('idleRequests')
    evaluate('idleObserver.disconnect()')
    for width in [1700,1100,390]:
        call("Emulation.setDeviceMetricsOverride", {"width":width,"height":1200,"deviceScaleFactor":1,"mobile":False})
        assert not evaluate('document.documentElement.scrollWidth>innerWidth+2'), width
    call("Emulation.setDeviceMetricsOverride", {"width":1700,"height":1500,"deviceScaleFactor":1,"mobile":False})
    evaluate('document.getElementById("beamtest").scrollIntoView()')
    labels=evaluate('(()=>{const ctx=document.getElementById("test-chart").getContext("2d"),original=ctx.fillText;const labels=[];ctx.fillText=function(text,x,y,...rest){if(Math.abs(x-(62*textScale-9))<.1)labels.push(text);return original.call(this,text,x,y,...rest);};try{DiodeBeamTest.redraw();}finally{ctx.fillText=original;}return labels;})()')
    assert len(set(labels))>=4, labels
    screenshot=call("Page.captureScreenshot", {"format":"png"})
    Path("/tmp/diodesim-beam-test-browser.png").write_bytes(base64.b64decode(screenshot["data"]))
    evaluate('document.getElementById("test-sweep-profiles").scrollIntoView({block:"center"})')
    screenshot=call("Page.captureScreenshot", {"format":"png"})
    Path("/tmp/diodesim-sweep-profiles-browser.png").write_bytes(base64.b64decode(screenshot["data"]))
    evaluate('document.getElementById("test-sweep-absorber-history").scrollIntoView({block:"start"})')
    screenshot=call("Page.captureScreenshot", {"format":"png"})
    Path("/tmp/diodesim-sweep-carriers-browser.png").write_bytes(base64.b64decode(screenshot["data"]))
    assert not errors, errors
    ws.close()
    print("Movie browser PASS: requested recording, auto pause, intensity/phase/both controls, phase fade/persistence, synchronized phase and intensity, peak agreement, single-step slider, playback, moment selection, responsive/large text, restore snapshots, continuation; no JS exceptions")


if __name__ == "__main__":
    main()
