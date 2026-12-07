"""Prepare V3's editable ring revision and dimensioned artwork review."""

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import shutil
import xml.etree.ElementTree as ET


HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / "v2/layers"
NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", NS)


def node(name, **attributes):
    return ET.Element(f"{{{NS}}}{name}", {key.replace("_", "-"): str(value) for key, value in attributes.items()})


def composite(layers, destination, extra_ring):
    svg = node("svg", width="120mm", height="120mm", viewBox="0 0 1200 1200")
    svg.append(node("rect", width=1200, height=1200, fill="#eee9df"))
    definitions = node("defs")
    clip = node("clipPath", id="physical-outline")
    clip.append(node("circle", cx=600, cy=600, r=500))
    tab = ET.parse(layers / "07-hanging-tab.svg").getroot()
    clip.append(deepcopy(tab.find(".//*[@id='tab-fill']")))
    definitions.append(clip)
    svg.append(definitions)
    art = node("g", clip_path="url(#physical-outline)")
    for index, source in enumerate(sorted(layers.glob("*.svg"))):
        layer = ET.parse(source).getroot()
        # The hanging-tab edge marks the cutout, and is not an engraved recess.
        if extra_ring and source.name == "07-hanging-tab.svg":
            group = layer.find(".//*[@id='hanging-tab']")
            group.remove(layer.find(".//*[@id='tab-edge']"))
        group = node("g", transform="translate(100 100)") if index != 6 else node("g")
        for child in layer:
            group.append(child)
        art.append(group)
    svg.append(art)
    ET.ElementTree(svg).write(destination, encoding="utf-8", xml_declaration=True)


def correct_far_propeller(aircraft):
    """Occlude only the confirmed blade where it passes behind the airframe."""
    root = aircraft.getroot()
    mask = node("mask", id="far-prop-airframe-occlusion", maskUnits="userSpaceOnUse",
                x=-40, y=-40, width=80, height=80)
    mask.append(node("rect", x=-40, y=-40, width=80, height=80, fill="white"))
    # Inverse of the propeller's translate(212 287) rotate(-18).
    mask.append(node("use", href="#aircraft-silhouette", fill="black", stroke="none",
                     transform="rotate(18) translate(-212 -287)"))
    root.find(f"{{{NS}}}defs").append(mask)
    propeller = root.find(".//*[@id='propeller-a']")
    blade = propeller.find(f"{{{NS}}}use[@transform='rotate(180)']")
    assert blade is not None
    index = list(propeller).index(blade)
    propeller.remove(blade)
    covered = node("g", mask="url(#far-prop-airframe-occlusion)")
    covered.append(blade)
    propeller.insert(index, covered)


def main():
    layers = HERE / "layers"
    layers.mkdir(parents=True, exist_ok=True)
    for source in SOURCE.glob("*.svg"):
        shutil.copyfile(source, layers / source.name)
    aircraft_path = layers / "04-aircraft-refined.svg"
    aircraft = ET.parse(aircraft_path)
    correct_far_propeller(aircraft)
    aircraft.write(aircraft_path, encoding="utf-8", xml_declaration=True)
    original = ET.parse(SOURCE / "01-rim-lettering.svg").getroot()
    revised = deepcopy(original)
    revised.remove(revised.find(".//*[@id='outer-rim']"))
    for key in ("lettering", "inner-rim", "top-text", "bottom-text"):
        assert ET.tostring(original.find(f".//*[@id='{key}']")) == ET.tostring(revised.find(f".//*[@id='{key}']"))
    ET.ElementTree(revised).write(layers / "01-rim-lettering.svg", encoding="utf-8", xml_declaration=True)
    ring = node("svg", width="100mm", height="100mm", viewBox="0 0 1000 1000")
    title = node("title")
    title.text = "Continuous external engraved ring, radii 46.1 to 48.5 mm"
    ring.append(title)
    ring.append(node("path", id="external-engraved-ring", fill="#171717", fill_rule="evenodd",
                     d="M985 500 A485 485 0 1 0 15 500 A485 485 0 1 0 985 500 Z "
                       "M961 500 A461 461 0 1 0 39 500 A461 461 0 1 0 961 500 Z"))
    ET.ElementTree(ring).write(layers / "08-external-ring.svg", encoding="utf-8", xml_declaration=True)
    composite(SOURCE, HERE / "v2-context.svg", False)
    composite(layers, HERE / "v3.svg", True)
    preserved = {}
    for source in SOURCE.glob("*.svg"):
        if source.name not in ("01-rim-lettering.svg", "04-aircraft-refined.svg"):
            assert source.read_bytes() == (layers / source.name).read_bytes()
            preserved[source.name] = sha256(source.read_bytes()).hexdigest()
    settings = {
        "status": "artwork-review", "body_diameter_mm": 100,
        "stock_mm": [152.4, 203.2, 3.25],
        "main_engraving_depth_mm": .60, "shallow_detail_depth_mm": .30,
        "outer_ring_inner_radius_mm": 46.1, "outer_ring_outer_radius_mm": 48.5,
        "outer_ring_width_mm": 2.4, "full_height_outer_rim_width_mm": 1.5,
        "outer_rim_top_z_mm": 0, "through_depth_mm": 3.60,
        "remaining_tab_thickness_mm": 1.0, "maximum_vbit_stepdown_mm": .25,
        "intended_tools": ["30-degree V-bit, 0.1 mm tip, 3.175 mm shank", "3.175 mm flat bit"],
        "tool_assignment": {"airplane": "V-bit", "external_ring": "V-bit",
                            "visible_engraving_boundaries": "V-bit",
                            "bulk_interiors_hole_and_cutout": "flat bit"},
        "preserved_source_sha256": preserved,
        "aircraft_revision": "Far/left propeller lower-right blade hidden behind airframe; all other aircraft geometry unchanged",
        "proposed_flat_bit_setback_mm": .35,
        "proposed_internal_blend_overlap_mm": .20,
        "preserved_subtrees": ["lettering", "inner-rim", "top-text", "bottom-text"],
        "pending": ["artwork and dimension review", "depth-dependent cutter reach",
                    "full V-bit boundary band and flat-bit setback", "exact native-path preview approval"],
    }
    (HERE / "draft-settings.json").write_text(json.dumps(settings, indent=2), encoding="utf-8")
    section = '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 245">
<rect width="1200" height="245" fill="#fff"/>
<text x="30" y="29" font-family="Arial" font-size="21" font-weight="bold">Proposed rim section · dimensions only</text>
<path d="M70 90 H445 L461 126 H669 L685 90 H835 V205 H70 Z" fill="#e8c995" stroke="#765b38" stroke-width="2"/>
<path d="M461 126 H669" stroke="#171717" stroke-width="4"/>
<path d="M845 80 V213" stroke="#ad4b39" stroke-width="3" stroke-dasharray="6 4"/>
<g font-family="Arial" font-size="17" fill="#28312b">
<text x="88" y="68">Raised lettering field</text>
<text x="473" y="68">2.4 mm groove</text>
<text x="699" y="68">1.5 mm rim</text>
<text x="900" y="104">Stock top Z0</text>
<text x="900" y="134">Groove Z −0.60 mm</text>
<text x="900" y="187">Stock 3.25 mm thick</text>
<text x="900" y="215">Cutout Z −3.60 mm</text>
<text x="70" y="236">Radial positions from the centre</text>
<text x="433" y="155">46.1</text><text x="660" y="155">48.5</text><text x="808" y="155">50 mm</text>
</g></svg>'''
    (HERE / "rim-section.svg").write_text(section, encoding="utf-8")
    (HERE / "review.html").write_text('''<!doctype html><html><meta charset="utf-8"><title>Dome Riders V3 draft</title>
<style>*{box-sizing:border-box}body{margin:0;background:#eee9df;color:#25302a;font-family:Arial,sans-serif}main{padding:20px 26px}h1{font-size:27px;margin:0 0 7px}.intro{margin:0 0 12px;font-size:17px}.row{display:grid;grid-template-columns:1fr 1fr;gap:18px}figure{margin:0;background:white;padding:10px}figcaption{text-align:center;font-weight:bold;font-size:21px}figure img{display:block;width:100%;height:590px;object-fit:contain}.section{display:block;width:100%;height:245px;margin-top:13px}footer{font-size:16px;line-height:1.4;margin-top:10px}</style>
<main><h1>Dome Riders V3 · deeper recesses and a raised outer rim</h1>
<p class="intro">Step 3 of 8 · existing V2 airplane and lettering · same two cutters · proposed main depth 0.60 mm and shallow detail depth 0.30 mm</p>
<div class="row"><figure><figcaption>V2 · existing artwork</figcaption><img src="v2-context.svg"></figure>
<figure><figcaption>V3 · continuous groove inside a full-height rim</figcaption><img src="v3.svg"></figure></div>
<img class="section" src="rim-section.svg">
<footer>Artwork and dimension review. Grey background reveals the physical cutout shape. The section is schematic; cutter reach, toolpaths and the blend between tools follow in the machining preview.</footer>
</main></html>''', encoding="utf-8")


if __name__ == "__main__":
    main()
