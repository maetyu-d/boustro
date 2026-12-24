"""Integration tests for the native private server. Meter replaces output with silence."""
from pathlib import Path
import subprocess
import os
import json
import tempfile

APP = Path(__file__).resolve().parents[1] / "dist/boustro Native.app/Contents/MacOS/boustro"
env = os.environ.copy()
env.pop("BOUSTRO_ISOLATED_TEST_PORT", None)
scratch = tempfile.TemporaryDirectory()
env["BOUSTRO_RECOVERY_TEST"] = scratch.name
for flags in [
    ["--switch-test","--resize-bank","--continuous-bank","--short-bank","--window-bank","first-steps"],
    ["--recovery-test","--bank-restart","--continuous-bank","--short-bank","first-steps"],
    ["--switch-test","--continuous-bank","--resize-bank","--supersede-bank","first-steps"],
    ["--recovery-test","--bank-restart","--continuous-bank","first-steps"],
    ["--switch-test","--continuous-bank","--resize-bank","--long-bank","first-steps"],
    ["--recovery-test","--bank-restart","--continuous-bank","first-steps"],
    ["--switch-test","--continuous-bank","--resize-bank","--slow-bank","first-steps"],
    ["--recovery-test","--bank-restart","--continuous-bank","first-steps"],
    ["--switch-test","--continuous-bank","--resize-bank","--bank-crash","first-steps"],
    ["--recovery-test","--bank-restart","--continuous-bank","first-steps"],
    ["--switch-test","--continuous-bank","--resize-bank","--bank-crash","--dual-crash","first-steps"],
    ["--recovery-test","--bank-restart","--continuous-bank","first-steps"],
    ["--dynamic-bank", "first-steps"],
    ["--dynamic-bank", "--reader-first", "first-steps"],
    ["--grow-bank", "first-steps"],
    ["--grow-bank", "--recovery-test", "first-steps"],
    ["--grow-bank", "--archive-test", "--archive-warm", "first-steps"],
    ["--grow-bank", "--archive-test", "first-steps"],
    ["--archive-test", "three-speeds"],
    ["--archive-test", "--archive-warm", "three-speeds"],
    ["--rebuild-test", "three-speeds"],
    ["--rebuild-test", "first-reverb"],
    ["--structural-test", "first-steps"],
    ["--chain-test", "first-reverb"],
    ["--chain-test", "--recovery-test", "first-reverb"],
    ["--park-test", "first-reverb"],
    ["--tail-test", "first-reverb"],
    ["--long-tail", "first-reverb"],
    ["--tail-pause", "first-reverb"],
    ["--tail-crash", "first-reverb"],
    ["--dsp-restart", "first-reverb"],
    ["--switch-test", "first-steps"],
    ["--recovery-test", "--bank-restart", "first-steps"],
    ["--switch-test", "--resize-bank", "first-steps"],
    ["--recovery-test", "--bank-restart", "first-steps"],
    ["--switch-test", "--resize-bank", "--continuous-bank", "--short-bank", "first-steps"],
    ["--recovery-test", "--bank-restart", "--continuous-bank", "--short-bank", "first-steps"],
    ["--switch-test", "--resize-bank", "--continuous-bank", "--wet-bank", "first-steps"],
    ["--recovery-test", "--bank-restart", "--continuous-bank", "--wet-bank", "first-steps"],
    ["--switch-test", "--resize-bank", "--continuous-bank", "--falling-bank", "first-steps"],
    ["--recovery-test", "--bank-restart", "--continuous-bank", "--falling-bank", "first-steps"],
    ["--switch-test", "--continuous-bank", "first-steps"],
    ["--recovery-test", "--bank-restart", "--continuous-bank", "first-steps"],
    ["--switch-test", "--resize-bank", "--continuous-bank", "first-steps"],
    ["--recovery-test", "--bank-restart", "--continuous-bank", "first-steps"],
    ["--switch-test","--retire-bank","first-steps"],
    ["--switch-test","--continuous-bank","--resize-bank","--bank-crash","--dual-crash","--omit-prefix-file","first-steps"],
    ["--recovery-test","--bank-restart","--continuous-bank","first-steps"],
]:
    result = subprocess.run([APP, "--check", "--test-live", "--test-meter", *flags],
        text=True, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=100)
    log = result.stdout
    if result.returncode: raise SystemExit((flags,result.returncode,log[-1200:]))
    required = ["In-memory tail resumed with no new nodes"] if "--park-test" in flags else ["late 0", "stereo peaks"]
    if "--tail-test" in flags or "--long-tail" in flags:
        required = ["Retiring return", "late 0"]
    if "--tail-pause" in flags:
        required=["Resumed outgoing return", "late 0"]
    if "--tail-crash" in flags:
        required=["Recovered return at", "late 0"]
    if "--dsp-restart" in flags:
        required = ["Restarting with suspended DSP", "Inherited DSP · 0 new nodes", "late 0"]
        if log.count("SuperCollider 3 server ready.") != 1:
            raise SystemExit(f"Expected a single audio host across restart\n{log}")
    if "--switch-test" in flags:
        required.extend(["Verified recording transfer byte for byte", "Server swaps 2 · Edit live"])
    if "--switch-test" in flags:
        slots = 32 if "--short-bank" in flags else 8 if "--resize-bank" in flags else 4
        snapshot = json.loads((Path(scratch.name) / "performance.json").read_text())
        assert 0 < snapshot["serverStart"] < snapshot["frame"]
        assert len(snapshot["handoffPCM"]) == slots
    if "--retire-bank" in flags:
        required.extend(["0 of 4 slots retained","Retired writer without recording hold"])
    if "--bank-restart" in flags:
        required = [f"Verified {slots} restored buffers byte for byte", "Disk recovered at frame", "late 0"]
    if "--supersede-bank" in flags:
        required.append("Superseded delayed bank revision")
    if "--slow-bank" in flags or "--long-bank" in flags:
        required.append("during slow staging")
    if "--resize-bank" in flags:
        counts = range(12,17) if "--short-bank" in flags else (3,4)
        if not any(f"{count} of {slots} slots retained" in log for count in counts):
            raise SystemExit(f"Incorrect bank transfer count\n{log}")
    if "--continuous-bank" in flags:
        required.append("Verified partial take")
        if "--switch-test" in flags:
            required.append("Continuous recording holds 0")
            if "--wet-bank" in flags:
                required.append("Recording tail reports")
            if "--falling-bank" in flags:
                required.append("latency 1984 to 0")
            if "--resize-bank" not in flags:
                required.append("latency 0 to 1984")
    if "--bank-crash" in flags:
        required=["Interrupted replacement during recording transfer", "Sealed interrupted bank",
                  "Recovered interrupted recording", "Verified partial take", "late 0"]
        if "--omit-prefix-file" in flags:
            required.append("Recovered mapped recording without WAV")
        elif "--dual-crash" in flags:
            required.append("Mapped recording matched scheduled WAV")
        if "--dual-crash" in flags:
            required.extend(["Interrupted outgoing server", "Loaded detached recording prefix"])
        else:
            required.append("Matched scheduled recording prefix")
    if "--chain-test" in flags:
        cold = "--recovery-test" in flags
        required = [("Cold" if cold else "Live")+" overlapping tails 2", "late 0"]
        if not cold:
            doc = json.loads((Path(scratch.name) / "performance.json").read_text())
            a,b = doc["wetHistory"]["graphs"]
            assert a["windows"] and a["cut"]==b["start"]<b["cut"]==doc["serverStart"]
    if "--dynamic-bank" in flags:
        required.extend(["Variable take ", "Grew rolling bank 1 to 2"])
    if "--grow-bank" in flags:
        required=["Grew rolling bank 2 to 5","Grew rolling bank 5 to 8","Verified six grown slots","late 0"]
    if "--archive-test" in flags:
        required.append("restored buffers byte for byte")
    if "--structural-test" in flags:
        required.extend(["Stress applied 6 edits", "outstanding 0"])
    if result.returncode or any(x not in log for x in required) or "FAILURE IN SERVER" in log:
        print(log)
        raise SystemExit(f"failed {flags} ({result.returncode})")
    print(*flags, log.strip().splitlines()[-1], flush=True)
