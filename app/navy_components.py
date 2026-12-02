"""QTC Navy candidate components, with episode data resolved before rendering."""
import hashlib
import json
import re
import shutil
from datetime import date
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlparse

from engine import media

ASSETS = Path(__file__).with_name("navy_assets")
CANDIDATE = "qtc-navy-editorial@1.1.0"
FAMILY = ASSETS / "qtc-navy-editorial"
LOCK = "967ebdda7a9755cadcb0874ffffead9c28ec25d03a6017124e7eafbdda9614a8"

# Append each reviewed source revision here. Old entries remain replayable.
VERSIONS = {CANDIDATE: LOCK, "qtc-navy-editorial@1.2.0": "49f3eee45d1e64f0b687cbd27bc5bbc6355e68567c54533533fb736dd2ef6ead"}
VERSIONS["qtc-navy-editorial@1.3.0"] = "2026a9bca8858f7a26a1cb50dab5a8279a9e45787d8a4b8c34399941e5841af4"

VERSIONS["qtc-navy-editorial@1.4.0"] = "bf388cfa97bcd8ebd21b763ef7db674f470aedfb97a8f3ca79698cbea5877d8c"


def pack_directory(version):
    if version not in VERSIONS:
        raise ValueError("UNKNOWN_PACK_VERSION")
    return FAMILY / version.split("@", 1)[1]


def checked_text(path, expected):
    data = path.read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError("PACK_CONTENT_CHANGED " + path.name)
    return data.decode("utf8")


def pack_file(version, name):
    # Follow only pinned parent revisions in this family, strictly backwards.
    for identity in reversed(list(VERSIONS)[:list(VERSIONS).index(version)+1]):
        if identity != version:
            continue
        directory = pack_directory(identity)
        manifest = json.loads(checked_text(directory/"manifest.json", VERSIONS[identity]))
        if name in manifest["files"]:
            file = directory/name
            checked_text(file, manifest["files"][name])
            return file
        if name not in manifest.get("inherited_files", {}):
            break
        version = next((v for v, key in VERSIONS.items() if key == manifest["parent"]), None)
    raise ValueError("MISSING_PACK_FILE " + name)


def contract(version, base, parent):
    folder = pack_directory(version)
    manifest = json.loads(checked_text(folder / "manifest.json", VERSIONS[version]))
    if manifest["parent"] != parent or manifest["id"] != version:
        raise ValueError("PACK_PARENT_CHANGED")
    for name, expected in manifest["files"].items():
        checked_text(folder / name, expected)
    for name, expected in manifest.get("inherited_files", {}).items():
        checked_text(pack_file(version,name), expected)
    return {**base, "id": version, "parent": parent, "stage": "candidate",
            "composition": manifest.get("composition",base.get("composition")),
            "catalog": {**base["catalog"], **manifest["catalog"]}}


def cpi_props(claim, span_id, text):
    if not claim or span_id not in claim.get("spans", []):
        raise ValueError("CPI_ANCHOR_REQUIRED")
    if claim.get("kind") == "HYPOTHETICAL":
        match = re.search(r"(\d+(?:[.,]\d+)?)\s*%", text)
        if not (re.search(r"nếu|giả định|giả sử", text, re.I) and "lạm phát" in text.lower()
                and "năm" in text.lower() and match and
                Decimal(match[1].replace(",", ".")) == Decimal(str(claim["rate_pct"]))):
            raise ValueError("CPI_ASSUMPTION_MISMATCH")
        return ["GIẢ ĐỊNH CỦA TẬP", match[1] + "% mỗi năm", "Mức tăng giá dùng trong ví dụ", "Theo lời người nói"]
    if claim.get("classification") != "verified_historical" or claim.get("verified") is not True:
        raise ValueError("VERIFIED_CPI_SOURCE_REQUIRED")
    source = urlparse(claim.get("source_url", ""))
    if source.scheme != "https" or not source.hostname or not claim.get("source_name"):
        raise ValueError("CPI_SOURCE_MISSING")
    if (claim.get("statistic") != "annual-average CPI growth" or claim.get("unit") != "percent"
            or not all(re.fullmatch(r"\d{4}", str(claim.get(k, ""))) for k in ("period","comparator"))):
        raise ValueError("CPI_SCOPE_MISMATCH")
    number = Decimal(str(claim["value"]))
    rates = re.findall(r"([-+]?\d+(?:[.,]\d+)?)\s*%", text)
    if not number.is_finite() or number not in [Decimal(x.replace(",", ".")) for x in rates] or claim["period"] not in text:
        raise ValueError("CPI_EPISODE_MISMATCH")
    day = date.fromisoformat(claim["publication_date"])
    return [f'{claim["geography"]} · CPI bình quân {claim["period"]}', f'{number:+f}%'.replace(".",","),
            "So với năm " + claim["comparator"], f'{claim["source_name"]} · {day:%d/%m/%Y}']


def project(scene, theme, root):
    frames = scene["output_frames"][1] - scene["output_frames"][0]
    assets = root / "assets"
    assets.mkdir(parents=True)
    for name in theme["fonts"]:
        shutil.copyfile(ASSETS / name, assets / name)
    for name in ("real-return.js", "gsap.min.js"):
        shutil.copyfile(pack_file(theme["id"], name), assets / name)
    spec = {"frames": frames, "palette": theme["palette"]}
    html = pack_file(theme["id"], "index.html").read_text(encoding="utf8")
    html = html.replace("__DURATION__", str(frames/30)).replace("__SPEC__", json.dumps(spec))
    (root / "index.html").write_text(html, encoding="utf8")
    return root


def render_panel(scene, theme, folder):
    import hyperframes_bridge
    root = project(scene, theme, folder / "components" / scene["event"])
    output = root / "panel.mp4"
    receipt = hyperframes_bridge.render(root, output, gpu=False)
    stream = receipt["video"]
    start, end = scene["output_frames"]
    if [stream["width"], stream["height"], int(stream["nb_frames"])] != [720,532,end-start]:
        raise ValueError("HYPERFRAMES_OUTPUT_MISMATCH")
    receipt.update(project=".", output_frames=[start,end], span=scene["span"])
    media.write_json(output.with_suffix(".receipt.json"), receipt)
    return output
