"""Draw three original editable Hawkeye concepts in the locked ornament."""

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


def element(name, **attributes):
    return ET.Element(f"{{{NS}}}{name}", {key.replace("_", "-"): str(value) for key, value in attributes.items()})


def path(parent, data, **attributes):
    child = element("path", d=data, **attributes)
    parent.append(child)
    return child


def propeller(parent, x, y, radius, blade_width, tilt):
    group = element("g", transform=f"translate({x} {y}) rotate({tilt}) scale(.68 1)")
    parent.append(group)
    for angle in range(0, 360, 45):
        path(group, f"M-3 -4 L{-blade_width} {-radius + 6} Q{-blade_width} {-radius} 0 {-radius} "
                    f"L{blade_width} {-radius + 3} L4 -4 Z", transform=f"rotate({angle})")
    group.append(element("circle", cx=0, cy=0, r=7))


def airplane(variant):
    svg = element("svg", width="100mm", height="100mm", viewBox="0 0 1000 1000")
    title = element("title")
    title.text = f"Original Hawkeye concept {variant} — nose left, tail right"
    svg.append(title)
    defs = element("defs")
    clip = element("clipPath", id="aircraft-scene")
    clip.append(element("circle", cx=500, cy=500, r=313))
    defs.append(clip)
    forms = element("g", id="original-aircraft-forms")
    defs.append(forms)
    svg.append(defs)
    bold = variant == "B"
    detailed = variant == "C"

    # New wing, fuselage, nacelle, tail and propeller paths. No V1 aircraft paths are reused.
    wing = ("M282 393 Q285 387 297 391 L519 478 L706 589 Q714 594 710 603 "
            "L699 612 Q695 615 686 611 L493 537 L284 419 Q276 414 282 393 Z")
    if bold:
        wing = ("M286 397 L306 389 L526 474 L713 587 L700 617 L491 541 L280 422 Z")
    if detailed:
        wing = ("M279 388 Q281 381 291 386 L511 477 L705 592 L703 607 "
                "Q701 613 692 609 L492 533 L284 414 Q277 411 279 388 Z")
    path(forms, wing, id="high-wing")
    path(forms, "M640 449 L653 444 L792 482 Q802 487 798 496 L789 503 "
                "L646 468 Z", id="horizontal-tail")
    for i, (x, y, height) in enumerate(((652, 460, 36), (686, 469, 45), (721, 479, 52), (755, 488, 60))):
        width = 20 if bold else 15
        path(forms, f"M{x} {y} L{x+4} {y-height} Q{x+9} {y-height-6} {x+width-2} {y-height-2} "
                    f"L{x+width+2} {y+4} Z", id=f"tail-fin-{i+1}")

    if bold:
        fuselage = ("M220 562 Q225 548 250 546 L269 526 Q277 518 291 521 L328 526 "
                    "L639 462 Q666 456 690 462 L782 477 Q794 482 781 491 "
                    "L673 500 L390 579 Q302 605 239 602 Q215 599 212 584 Q211 572 220 562 Z")
    else:
        fuselage = ("M220 566 Q224 552 247 548 L269 527 Q277 520 291 524 L323 529 "
                    "L640 463 Q668 457 690 463 L782 477 Q793 482 780 489 "
                    "L674 497 L393 575 Q302 600 239 598 Q216 596 213 583 Q213 573 220 566 Z")
    path(forms, fuselage, id="fuselage")
    far_pod = "M351 487 Q345 480 353 473 L374 458 Q386 451 404 455 L439 463 L420 479 L377 492 Q359 496 351 487 Z"
    near_pod = "M532 564 Q527 555 538 548 L566 532 Q579 526 597 534 L630 552 L611 566 L557 578 Q541 579 532 564 Z"
    path(forms, far_pod, id="far-engine")
    path(forms, near_pod, id="near-engine")
    propeller(forms, 350, 485, 29 if bold else 27, 7 if bold else 5, -23)
    propeller(forms, 534, 563, 34 if bold else 31, 8 if bold else 6, -23)
    dome_width = 120 if bold else (110 if detailed else 115)
    dome_height = 24 if bold else (20 if detailed else 22)
    forms.append(element("ellipse", id="radar-dome", cx=514, cy=395, rx=dome_width, ry=dome_height,
                         transform="rotate(-3 514 395)"))
    support = "M503 406 L524 405 L541 480 L520 485 Z"
    path(forms, support, id="radar-support")
    if detailed:
        path(forms, "M218 510 L239 510 L269 532 L263 538 L237 518 L218 518 Z", id="refueling-probe")

    ink = element("g", id="aircraft", clip_path="url(#aircraft-scene)")
    ink.append(element("use", href="#original-aircraft-forms", fill="#fff", stroke="#fff",
                       stroke_width=16 if bold else 14, stroke_linejoin="round"))
    ink.append(element("use", href="#original-aircraft-forms", fill="#171717"))
    # Retained white separation around the engines makes the two nacelles legible.
    path(ink, far_pod, fill="#171717", stroke="#fff", stroke_width=8 if bold else 6,
         paint_order="stroke fill", stroke_linejoin="round")
    path(ink, near_pod, fill="#171717", stroke="#fff", stroke_width=8 if bold else 6,
         paint_order="stroke fill", stroke_linejoin="round")
    # Reapply propellers over the nacelles after their boundary strokes.
    props = element("g", fill="#171717", stroke="#fff", stroke_width=4 if bold else 3,
                    paint_order="stroke fill", stroke_linejoin="round")
    propeller(props, 350, 485, 29 if bold else 27, 7 if bold else 5, -23)
    propeller(props, 534, 563, 34 if bold else 31, 8 if bold else 6, -23)
    ink.append(props)
    if bold:
        windows = ("M265 545 L279 530 L291 532 L287 546 Z", "M296 545 L302 533 L318 535 L315 542 Z")
    else:
        windows = ("M261 547 L274 532 L283 532 L278 547 Z", "M287 546 L292 533 L303 534 L300 544 Z",
                   "M309 542 L313 535 L326 536 L322 540 Z")
    for window in windows:
        path(ink, window, fill="#fff")
    if detailed:
        path(ink, "M249 582 Q309 583 365 566", fill="none", stroke="#fff", stroke_width=5,
             stroke_linecap="round", id="fuselage-seam")
        path(ink, "M414 396 Q511 417 613 389", fill="none", stroke="#fff", stroke_width=5,
             stroke_linecap="round", id="dome-lip")
        path(ink, "M526 507 L676 591", fill="none", stroke="#fff", stroke_width=5,
             stroke_linecap="round", id="wing-seam")
    svg.append(ink)
    return svg


def main():
    evidence = {}
    for variant in "ABC":
        folder = HERE / variant
        layers = folder / "layers"
        layers.mkdir(parents=True, exist_ok=True)
        for source in SOURCE.glob("*.svg"):
            if source.name != "04-aircraft-refined.svg":
                shutil.copyfile(source, layers / source.name)
        plane = airplane(variant)
        ET.ElementTree(plane).write(layers / "04-aircraft-refined.svg", encoding="utf-8", xml_declaration=True)
        detail = deepcopy(plane)
        detail.set("viewBox", "175 345 650 305")
        detail.set("width", "130mm")
        detail.set("height", "61mm")
        ET.ElementTree(detail).write(folder / "airplane.svg", encoding="utf-8", xml_declaration=True)
        combined = element("svg", width="120mm", height="120mm", viewBox="0 0 1200 1200")
        for index, source in enumerate(sorted(layers.glob("*.svg"))):
            layer = ET.parse(source).getroot()
            group = element("g", transform="translate(100 100)") if index < 6 else element("g")
            for child in layer:
                group.append(child)
            combined.append(group)
        ET.ElementTree(combined).write(folder / "ornament.svg", encoding="utf-8", xml_declaration=True)
        evidence[variant] = {}
        for source in SOURCE.glob("*.svg"):
            if source.name == "04-aircraft-refined.svg":
                continue
            actual = (layers / source.name).read_bytes()
            assert actual == source.read_bytes()
            evidence[variant][source.name] = sha256(actual).hexdigest()
    (HERE / "preserved-layer-hashes.json").write_text(json.dumps(evidence, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
