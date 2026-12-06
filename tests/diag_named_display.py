r"""Probe: what SAP2000 NamedDisplay.SaveToFile(Name, FilePath) writes. Attaches to the running SAP2000 (a model with
a named display, e.g. NDSP1 = Moment 3-3 diagram), calls SaveToFile with several file names and reports the return
code, the files that appear and their first bytes. Output: tests\results\diag_named_display.txt."""
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "results" / "nd_probe"
OUT.mkdir(parents=True, exist_ok=True)

from live_common import bridge, com  # noqa: E402,I001

KNOWN = {b"\x89PNG": "PNG", b"BM": "BMP", b"\xff\xd8": "JPEG", b"\x01\x00\x00\x00": "EMF", b"\xd7\xcd\xc6\x9a": "WMF (placeable)",
         b"GIF8": "GIF", b"%PDF": "PDF", b"II*\x00": "TIFF", b"MM\x00*": "TIFF"}


def kind(head):
    for k, v in KNOWN.items():
        if head.startswith(k):
            return v
    try:
        return "text: " + head[:80].decode("utf-8", "replace").replace("\r", " ").replace("\n", " | ")
    except Exception:  # noqa: BLE001
        return "binary"


def run():
    sap = com(bridge.sap_model, "SAP2000")
    nd = sap.NamedDisplay
    print("GetNameList:", com(lambda: nd.GetNameList(0, [])), flush=True)
    names = list(com(lambda: nd.GetNameList(0, []))[1] or [])
    name = names[0] if names else "NDSP1"
    tries = ["nd.png", "nd.bmp", "nd.jpg", "nd.emf", "nd.wmf", "nd.gif", "nd.tif", "nd.pdf", "nd.txt", "nd_noext",
             "nd.ndsp", "nd.xml", "nd.$2k", ""]
    for t in tries:
        f = OUT / t if t else OUT
        before = set(os.listdir(OUT))
        t0 = time.time()
        try:
            ret = com(lambda: nd.SaveToFile(name, str(f)))
        except Exception as exc:  # noqa: BLE001
            ret = f"EXC {exc}"
        dt = time.time() - t0
        time.sleep(0.5)
        new = sorted(set(os.listdir(OUT)) - before)
        print(f"\n--- SaveToFile({name!r}, {t!r}) -> {ret!r} in {dt:.2f} s; new files: {new}", flush=True)
        for n in new or ([t] if t and f.exists() else []):
            p = OUT / n
            b = p.read_bytes()
            print(f"    {n}: {len(b)} bytes, {kind(b[:16])}", flush=True)
    # forward slashes and the model folder
    for f in (str(OUT / "fw.png").replace("\\", "/"), str(HERE / "results" / "nd_in_results.png")):
        try:
            print(f"\n--- SaveToFile({name!r}, {f!r}) ->", com(lambda: nd.SaveToFile(name, f)), "exists:",
                  os.path.exists(f), flush=True)
        except Exception as exc:  # noqa: BLE001
            print("EXC", exc, flush=True)
    # a name that does not exist, for the return code
    try:
        print("\nunknown name ->", com(lambda: nd.SaveToFile("NO_SUCH", str(OUT / "none.png"))), flush=True)
    except Exception as exc:  # noqa: BLE001
        print("unknown name EXC", exc, flush=True)


try:
    run()
except Exception as exc:  # noqa: BLE001
    import traceback
    print("EXCEPTION", exc, traceback.format_exc()[-1500:], flush=True)
print("RESULT=DONE", flush=True)
sys.stdout.flush()
os._exit(0)
