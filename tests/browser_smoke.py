"""Optional real-browser check. Requires websocket-client and a Chrome CDP port.

Start the app and Chrome with --remote-debugging-port=9222, then run this file.
This is intentionally separate from the dependency-light pytest suite.
"""
import base64
import argparse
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
    debugger = f"http://127.0.0.1:{args.cdp_port}"
    address = f"http://127.0.0.1:{args.port}"
    tabs = json.load(urllib.request.urlopen(debugger+"/json"))
    page = next((t for t in tabs if t["type"] == "page" and t["url"].startswith(address)), None)
    if page is None:
        request = urllib.request.Request(debugger+"/json/new?"+address, method="PUT")
        page = json.load(urllib.request.urlopen(request))
    ws = websocket.create_connection(page["webSocketDebuggerUrl"], origin=f"http://localhost:{args.cdp_port}", timeout=20)
    serial = 0
    errors = []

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
        result = call("Runtime.evaluate", {"expression": expression, "awaitPromise": True,
                                          "returnByValue": True})
        if "exceptionDetails" in result:
            raise AssertionError(result["exceptionDetails"])
        return result.get("result", {}).get("value")

    def wait(expression, timeout=20):
        end = time.monotonic()+timeout
        while time.monotonic() < end:
            if evaluate(expression):
                return
            time.sleep(.15)
        raise AssertionError("Browser timed out: "+expression)

    def click(ident):
        evaluate(f'document.getElementById({json.dumps(ident)}).click()')

    call("Runtime.enable")
    call("Page.enable")
    call("Page.reload", {"ignoreCache": True})
    wait('typeof draft !== "undefined" && !!draft && !polling && !!state?.snapshot')
    assert evaluate('document.querySelector(".sidebar #simulation-actions").nextElementSibling.matches("nav")')
    assert evaluate('document.querySelector(".nav").nextElementSibling.matches(".sidebar-run")')
    assert evaluate('[...document.querySelectorAll(".nav a")].map(a=>a.hash).slice(4,6)') == ["#optics","#studies"]
    assert evaluate('document.querySelectorAll("#new-run").length') == 1
    evaluate('draft.nx=16;draft.nz=20;draft.power_density_scale=2.5;draft.orientation="absorber_left";buildForm();document.getElementById("increment").value="1"')
    click("new-run")
    wait('state?.status === "paused" && state?.snapshot?.roundtrip===1 && !busy')
    assert evaluate('state.snapshot.config.orientation') == "absorber_left"
    assert evaluate('state.snapshot.metrics.output_energy_au') > 0
    assert evaluate('state.snapshot.metrics.output_energy_pj/state.snapshot.metrics.output_energy_au')==2.5
    assert evaluate('document.getElementById("metric-energy").textContent.endsWith(" pJ")')
    assert evaluate('state.snapshot.units.power')=='W'
    assert evaluate('state.snapshot.diode_captures.events.length') >= 2
    assert evaluate('selectedDiodeFrame().event.step === state.snapshot.diode_captures.events[0].step')
    evaluate('document.getElementById("diode-moment").value="1";document.getElementById("diode-moment").dispatchEvent(new Event("change"))')
    assert evaluate('selectedDiodeFrame().event.step === state.snapshot.diode_captures.events[1].step')
    assert evaluate('document.getElementById("map-status").textContent.includes("Captured moment 2")')
    evaluate('location.hash="diode"')
    wait('document.getElementById("diode").hidden === false')
    assert evaluate('document.getElementById("slice-z").min === "-5" && document.getElementById("slice-z").max === "10"')
    assert evaluate('selectedDiodeFrame().near.z_mm[0] < 0 && selectedDiodeFrame().near.z_mm.at(-1) > 5')
    for z in (-2.5, 7.5):
        evaluate(f'document.getElementById("slice-z").value="{z}";document.getElementById("slice-z").dispatchEvent(new Event("input"))')
        assert evaluate(f'opticalSlice(selectedDiodeFrame(), {z}).every(row => row.length === 16)')
    evaluate('document.getElementById("diode-moment").value="current";document.getElementById("diode-moment").dispatchEvent(new Event("change"))')
    assert evaluate('selectedDiodeFrame().maps === state.snapshot.maps')
    evaluate('document.getElementById("diode-moment").value="0";document.getElementById("diode-moment").dispatchEvent(new Event("change"))')
    evaluate('document.getElementById("checkpoint-label").value="Browser checkpoint A"')
    click("checkpoint")
    wait('saved.length>=1 && !busy')
    first_id = evaluate('document.getElementById("saved-runs").value')
    # Only six operating edits are applied on Continue; structural draft persists.
    original_nz=evaluate('state.snapshot.config.nz')
    evaluate('document.getElementById("config-gain_current_a").value="6.25";document.getElementById("config-gain_current_a").dispatchEvent(new Event("input"))')
    evaluate('document.getElementById("config-nz").value="60";document.getElementById("config-nz").dispatchEvent(new Event("input"))')
    assert evaluate('document.getElementById("continue-changes").textContent.includes("Gain current")')
    click("continue")
    wait('state?.status === "paused" && state?.snapshot?.roundtrip===2 && !busy')
    assert evaluate('state.snapshot.config.gain_current_a') == 6.25
    assert evaluate('state.snapshot.config.nz') == original_nz
    assert evaluate('state.snapshot.parameter_changes.at(-1).changes.gain_current_a.new') == 6.25
    assert not evaluate('document.getElementById("continue-changes").textContent.includes("will change")')
    evaluate('document.getElementById("checkpoint-label").value="Browser checkpoint B"')
    click("checkpoint")
    wait('saved.length>=2 && !busy')
    evaluate(f'document.getElementById("saved-runs").value={json.dumps(first_id)}')
    click("load-checkpoint")
    wait('state?.snapshot?.roundtrip===1 && !busy')
    # Exercise the portable binary import API from the browser's own origin.
    evaluate(f'''(async()=>{{const blob=await (await fetch("/api/checkpoints/{first_id}")).arrayBuffer();await api("/api/import",blob,true);await refreshState();}})()''')
    assert evaluate('state.snapshot.roundtrip') == 1
    evaluate('location.hash="diagnostics"')
    wait('document.getElementById("diagnostics").hidden === false')
    assert evaluate('$("spectrum-axis").value') == "frequency"
    evaluate('$("spectrum-axis").value="wavelength";$("spectrum-axis").dispatchEvent(new Event("change"))')
    assert evaluate('$("spectrum-chart").getAttribute("aria-label")') == "Optical spectrum · Wavelength (nm)"
    assert evaluate('wavelengthSpectrum({x:[0],y:[0]},state.snapshot.config.wavelength_nm).x[0]') == 1064
    evaluate('$("spectrum-axis").value="frequency";$("spectrum-axis").dispatchEvent(new Event("change"))')
    assert evaluate('$("spectrum-chart").getAttribute("aria-label")') == "Optical spectrum · Frequency offset (THz)"
    click("m2")
    wait('state?.snapshot?.metrics?.m2_output !== null && !busy')
    for name in ["overview", "diode", "diagnostics", "setup", "studies", "optics"]:
        evaluate(f'location.hash={json.dumps(name)}')
        wait(f'document.getElementById({json.dumps(name)}).hidden===false')
        overflow = evaluate('document.documentElement.scrollWidth > innerWidth+2')
        assert not overflow, name
    click("compare")
    wait('comparison !== null && !busy')
    assert evaluate('document.getElementById("config-diff").textContent.includes("A: RT")')
    assert evaluate('comparison[0].info.id !== comparison[1].info.id')
    evaluate('document.getElementById("sweep-start").value="4.8";document.getElementById("sweep-stop").value="4.8";document.getElementById("sweep-rt").value="1"')
    click("start-sweep")
    wait('studyState?.status === "complete" && studyState?.completed?.length===1')
    assert evaluate('studyState.completed[0].status') == "complete"
    evaluate('location.hash="diode"')
    time.sleep(.2)
    screenshot = call("Page.captureScreenshot", {"format": "png"})
    Path("/tmp/diodesim-browser-checked.png").write_bytes(base64.b64decode(screenshot["data"]))
    assert not errors, errors
    ws.close()
    print("Browser PASS: start, increment, orientation, checkpoint save/load/import, M², six views, comparison, sweep; no JS exceptions.")


if __name__ == "__main__":
    main()
