import sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
T = Path(sys.argv[1]); O = Path(sys.argv[2])
f = lambda k: next(T.glob(f"*{k}*"))
mcp = {s: sorted((O / "plots").glob(f"{s}_loads_LL_3D_*.png"))[-1] for s in ("ETABS", "SAP2000", "SAFE")}
mcp_plan = {s: sorted(x for x in (O / "plots").glob(f"{s}_loads_LL_*.png") if "_3D_" not in x.name)[-1]
            for s in ("ETABS", "SAP2000", "SAFE")}
sheets = {"ETABS": [("ETABS 24: 3-D View, Frame Span Loads (LL)", f("1797340200588")),
                    ("ETABS 24: 3-D View, Joint Loads (LL)", f("1797340226765")),
                    ("ETABS 24: Plan, Uniform Loads Gravity (LL) kN/m2", f("1797340173824"))],
          "SAP2000": [("SAP2000 27: All Object Loading (LL), 3-D", f("1797340329891")),
                      ("SAP2000 27: All Object Loading (LL), plan", f("1797340305819"))],
          "SAFE": [("SAFE 24: 3-D View, Frame Span Loads (LL)", f("1797340381729"))]}
try:
    font = ImageFont.truetype("arial.ttf", 22)
except OSError:
    font = ImageFont.load_default()
H = 820
for sw, progs in sheets.items():
    ims = [(t, Image.open(p).convert("RGB")) for t, p in progs] + [(f"CSI MCP plot_results loads (3d) - {sw}",
                                                                      Image.open(mcp[sw]).convert("RGB")),
                                                                     (f"CSI MCP plot_results loads (plan) - {sw}",
                                                                      Image.open(mcp_plan[sw]).convert("RGB"))]
    ims = [(t, im.resize((int(im.width * H / im.height), H))) for t, im in ims]
    W = sum(im.width for _, im in ims) + 20 * (len(ims) + 1)
    sheet = Image.new("RGB", (W, H + 70), "white")
    d = ImageDraw.Draw(sheet); x = 20
    for t, im in ims:
        sheet.paste(im, (x, 55)); d.text((x, 15), t, fill="black", font=font)
        d.rectangle([x - 1, 54, x + im.width, 55 + H], outline="#999999"); x += im.width + 20
    sheet.save(O / f"compare_loads_{sw}.png")
    print(O / f"compare_loads_{sw}.png", sheet.size)
