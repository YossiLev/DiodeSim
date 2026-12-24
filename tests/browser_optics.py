"""Independent optics UI checks; needs app server and Chrome with a CDP port."""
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
    request = urllib.request.Request(debugger+"/json/new?"+address+"/#optics", method="PUT")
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
    call("Page.navigate", {"url":address+"/#optics"})
    call("Emulation.setDeviceMetricsOverride", {"width":1700,"height":1200,"deviceScaleFactor":1,"mobile":False})
    wait('typeof DiodeOpticsUI!=="undefined" && !!DiodeOpticsUI.getResult() && typeof state!=="undefined" && !!state?.snapshot && !document.getElementById("optics").hidden')
    evaluate('document.getElementById("optics-reset").click()')
    initial = evaluate('JSON.stringify({step:state.snapshot.step,config:state.snapshot.config})')
    assert evaluate('getComputedStyle(document.getElementById("simulation-actions")).display') == "grid"
    assert evaluate('document.querySelectorAll("#optics-slow-drawing path").length') >= 4
    assert not evaluate('document.getElementById("optics-fast-drawing").innerHTML.includes("NaN")')
    assert evaluate('document.querySelectorAll("#optics-timing-readings tr").length') == 2
    assert evaluate('document.querySelectorAll("#optics-arm-matrices tr").length') == 4
    assert evaluate('document.querySelectorAll("#optics-arm-matrices .optics-matrix span").length') == 32
    assert result("timing.meetings[0].region") == "inside diode"
    edit("opt-left-mirrorMm", 400)
    assert result("timing.left.returnDelayPs") > result("timing.right.returnDelayPs")
    assert result("timing.meetings[0].region") == "left arm"
    assert evaluate('document.getElementById("optics-meetings").textContent.includes("left arm")')
    edit("opt-left-mirrorMm", 350)
    edit("opt-pulseSeparationFraction", .25)
    assert evaluate('DiodeOpticsUI.getResult().timing.meetings.length') == 2
    assert evaluate('document.querySelectorAll("#optics-meetings p").length') == 2
    assert evaluate('document.getElementById("optics-meeting-convention").textContent.includes("25%")')
    edit("opt-pulseSeparationFraction", .5)
    before_timing=result("timing.left.returnDelayPs")
    before_matrices=result("left.fast.oneWayMatrix")
    old_transit=result("timing.diodeTransitPs")
    edit("opt-diodeGroupIndex", 7)
    assert result("timing.diodeTransitPs") == 2*old_transit
    assert result("left.fast.oneWayMatrix") == before_matrices
    edit("opt-diodeGroupIndex", 3.5)
    original_fast = result("left.fast.mirrorRadius")
    right = result("right.fast.mirrorRadius")
    edit("opt-left-lenses-0-focalMm", 9)
    assert result("left.fast.mirrorRadius") != original_fast
    assert result("timing.left.returnDelayPs") == before_timing
    assert result("left.fast.oneWayMatrix") != before_matrices
    assert result("right.fast.mirrorRadius") == right
    fast = result("left.fast.returnRadius")
    slow = result("left.slow.returnRadius")
    edit("opt-left-lenses-1-focalMm", 80)
    assert abs(result("left.fast.returnRadius")-fast) < 1e-10
    assert result("left.slow.returnRadius") != slow
    previous = evaluate('document.getElementById("optics-slow-drawing").innerHTML')
    edit("opt-left-lenses-0-positionMm", 999)
    assert evaluate('!document.getElementById("optics-error").hidden')
    assert evaluate('document.getElementById("optics-slow-drawing").innerHTML') == previous
    edit("opt-left-lenses-0-positionMm", 8)
    assert evaluate('document.getElementById("optics-error").hidden')
    waist = result("left.fast.source.w0")
    edit("opt-angleConvention", "half", "change")
    assert abs(result("left.fast.source.w0")-waist/2) < 1e-12
    edit("opt-angleConvention", "full", "change")
    edit("optics-viewport", "near", "change")
    assert evaluate('!document.getElementById("optics-near").disabled')
    edit("optics-near", 20)
    edit("optics-aspect", "true", "change")
    assert evaluate('document.getElementById("optics-fast-scale").textContent.includes("Equal longitudinal")')
    edit("optics-aspect", "fit", "change")
    edit("optics-viewport", "whole", "change")
    evaluate('document.getElementById("optics-copy-left").click()')
    assert result("left.slow.mirrorRadius") == result("right.slow.mirrorRadius")
    assert evaluate('JSON.parse(localStorage.getItem("diodesim.optics.v1")).left.lenses[0].focalMm') == 9
    assert evaluate('JSON.stringify({step:state.snapshot.step,config:state.snapshot.config})') == initial
    for width in [1700,1100,390]:
        call("Emulation.setDeviceMetricsOverride", {"width":width,"height":1200,"deviceScaleFactor":1,"mobile":False})
        evaluate('DiodeOpticsUI.redraw(true)')
        assert not evaluate('document.documentElement.scrollWidth>innerWidth+2'), width
    call("Emulation.setDeviceMetricsOverride", {"width":1700,"height":1200,"deviceScaleFactor":1,"mobile":False})
    evaluate('document.getElementById("large-text-toggle").click();DiodeOpticsUI.redraw(true)')
    assert not evaluate('document.documentElement.scrollWidth>innerWidth+2')
    assert evaluate('parseFloat(document.querySelector("#optics-fast-drawing text").getAttribute("font-size"))') >= 15
    evaluate('document.getElementById("optics").scrollIntoView()')
    screenshot = call("Page.captureScreenshot", {"format":"png"})
    Path("/tmp/diodesim-optics-browser.png").write_bytes(base64.b64decode(screenshot["data"]))
    call("Page.reload", {"ignoreCache":True})
    wait('typeof DiodeOpticsUI!=="undefined" && DiodeOpticsUI.getConfig().left.lenses[0].focalMm===9')
    # Valid edits update the draft automatically; new run applies it.
    wait('typeof state!=="undefined" && !!state?.snapshot && !!draft')
    initial = evaluate('JSON.stringify({step:state.snapshot.step,config:state.snapshot.config})')
    evaluate('document.getElementById("optics-keep-temporal").checked=false;document.getElementById("optics-keep-temporal").dispatchEvent(new Event("change"))')
    wait('!!draft?.optics_geometry && draft.temporal_filter_enabled===false')
    assert evaluate('location.hash')=='#optics'
    assert not evaluate('!!document.getElementById("optics-apply")')
    assert evaluate('JSON.stringify({step:state.snapshot.step,config:state.snapshot.config})') == initial
    assert evaluate('draft.optics_geometry.left.mirror_mm') == 350
    assert evaluate('draft.optics_geometry.left.lenses[0].focal_mm') == 9
    assert evaluate('draft.temporal_filter_enabled') is False
    assert evaluate('document.getElementById("config-fundamental_mhz").disabled')
    assert evaluate('document.getElementById("config-left_b_m").disabled')
    # Combined download round-trips all optics; partial config and legacy optics
    # uploads preserve unrelated fields and synchronize without a staging action.
    evaluate('globalThis.originalDownload=download;download=(name,value)=>{globalThis.setupDownload={name,value};};document.getElementById("save-config").click()')
    wait('!!globalThis.setupDownload && !busy')
    assert evaluate('setupDownload.name')=='diodesim-setup.json'
    assert evaluate('setupDownload.value.format')=='diodesim-setup'
    assert evaluate('setupDownload.value.optics.left.lenses[0].focalMm')==9

    def upload_json(ident, expression):
        evaluate(f'(()=>{{const e=document.getElementById({json.dumps(ident)}),dt=new DataTransfer();dt.items.add(new File([JSON.stringify({expression})],"test.json",{{type:"application/json"}}));e.files=dt.files;e.dispatchEvent(new Event("change",{{bubbles:true}}));}})()')

    edit('opt-left-mirrorMm',380)
    assert evaluate('draft.optics_geometry.left.mirror_mm')==380
    upload_json('import-config','{gain_current_a:7}')
    wait('draft.gain_current_a===7 && !busy')
    assert evaluate('draft.optics_geometry.left.mirror_mm')==380
    upload_json('import-config','setupDownload.value')
    wait('draft.optics_geometry.left.mirror_mm===350 && !busy')
    assert evaluate('JSON.stringify(DiodeOpticsUI.getConfig())===JSON.stringify(setupDownload.value.optics)')
    upload_json('optics-load','({...setupDownload.value.optics,left:{...setupDownload.value.optics.left,mirrorMm:365}})')
    wait('draft.optics_geometry.left.mirror_mm===365')
    assert evaluate('DiodeOpticsUI.getConfig().left.mirrorMm')==365
    upload_json('import-config','setupDownload.value')
    wait('draft.optics_geometry.left.mirror_mm===350 && !busy')
    edit('config-wavelength_nm',1065)
    assert evaluate('DiodeOpticsUI.getConfig().wavelengthNm')==1065
    assert evaluate('document.activeElement?.id')!='opt-wavelengthNm'
    upload_json('import-config','setupDownload.value')
    wait('draft.wavelength_nm===1064 && !busy')
    assert evaluate('JSON.stringify({step:state.snapshot.step,config:state.snapshot.config})') == initial
    evaluate('download=originalDownload')
    evaluate('draft.nx=16;draft.nz=20;buildForm();document.getElementById("increment").value="1";document.getElementById("new-run").click()')
    wait('state?.status==="paused" && state?.snapshot?.roundtrip===1 && !!state.snapshot.config.optics_geometry && !busy')
    assert evaluate('state.snapshot.derived.arm_source') == "optics"
    assert evaluate('state.snapshot.optical_arm_maps_si.left.one_way.length') == 2
    assert evaluate('Math.max(...state.snapshot.channels.left_mirror.x)>Math.max(...state.snapshot.channels.left_out.x)')
    assert evaluate('state.snapshot.config.temporal_filter_enabled') is False
    evaluate('location.hash="optics"')
    wait('!document.getElementById("optics").hidden')
    # Geometry works even if the simulation API is unavailable.
    call("Network.enable")
    call("Network.setBlockedURLs", {"urls":["*/api/*"]})
    call("Page.reload", {"ignoreCache":True})
    wait('typeof DiodeOpticsUI!=="undefined" && !document.getElementById("optics").hidden')
    edit("opt-left-lenses-0-focalMm", 10)
    assert result("left.fast.mirrorRadius") > 0
    assert not errors, errors
    ws.close()
    print("Optics browser PASS: timing, one-way/round-trip matrices, inside/outside/two meetings, independent edits, powered axes, errors, conventions, return trace, scale, persistence, mobile/large text, API offline; no JS exceptions")


if __name__ == "__main__":
    main()
