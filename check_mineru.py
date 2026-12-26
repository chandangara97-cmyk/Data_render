"""Quick diagnostic: checks MinerU imports, model readiness, and the parser on a supplied PDF."""
import sys
from pathlib import Path

try:
    import mineru
    from mineru.parser import parse
    from mineru.render import RenderFormat, render
except Exception as exc:
    raise SystemExit(f"MinerU import failed: {exc}")

print("MinerU package:", getattr(mineru, "__version__", "installed"))
try:
    import subprocess
    subprocess.run(["mineru-kit", "models", "verify", "--tier", "standard"], check=True)
except Exception as exc:
    print("Model verification warning:", exc)

if len(sys.argv) < 2:
    print("Usage: python check_mineru.py sample.pdf")
    raise SystemExit(0)

pdf = Path(sys.argv[1])
if not pdf.is_file():
    raise SystemExit(f"File not found: {pdf}")
result = parse(str(pdf), tier="standard", ocr_mode="auto", image_analysis=False)
blocks = render(result.middle_json, RenderFormat.CONTENT_LIST)
print("Pages:", len(result.pages))
print("Content blocks:", len(blocks))
print("Block types:", sorted({str(b.get("type")) for b in blocks if isinstance(b, dict)}))
if not blocks:
    raise SystemExit("MinerU returned no content blocks; inspect the source PDF.")
print("MinerU scan test passed.")
