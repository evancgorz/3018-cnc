"""Reproduce the narrowly scoped V4 edits from immutable V3 SVG layers."""
from pathlib import Path
from hashlib import sha256
import importlib.util
import json
import shutil
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / 'v3'
NS = 'http://www.w3.org/2000/svg'
ET.register_namespace('', NS)


def main():
    layers = HERE / 'layers'
    layers.mkdir(exist_ok=True)
    for source in (SOURCE / 'layers').glob('*.svg'):
        shutil.copyfile(source, layers / source.name)
    aircraft = layers / '04-aircraft-refined.svg'
    tree = ET.parse(aircraft)
    for name, width in [('propeller-a', '7'), ('propeller-b', '5.5')]:
        tree.getroot().find(f".//*[@id='{name}']").set('stroke-width', width)
    assert tree.getroot().find(".//*[@id='far-prop-airframe-occlusion']") is not None
    tree.write(aircraft, encoding='utf-8', xml_declaration=True)
    ring = layers / '08-external-ring.svg'
    tree = ET.parse(ring)
    tree.getroot().find(".//*[@id='external-engraved-ring']").set('d',
        'M974.6 500 A474.6 474.6 0 1 0 25.4 500 A474.6 474.6 0 1 0 974.6 500 Z '
        'M971.4 500 A471.4 471.4 0 1 1 28.6 500 A471.4 471.4 0 1 1 971.4 500 Z')
    tree.write(ring, encoding='utf-8', xml_declaration=True)
    spec = importlib.util.spec_from_file_location('v3_draft', SOURCE / 'prepare_draft.py')
    draft = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(draft)
    draft.composite(layers, HERE / 'v4.svg', True)
    preserved = {p.name: sha256(p.read_bytes()).hexdigest() for p in layers.glob('*.svg')
                 if p.name not in (aircraft.name, ring.name)}
    assert all((SOURCE / 'layers' / name).read_bytes() == (layers / name).read_bytes()
               for name in preserved)
    (HERE / 'preservation.json').write_text(json.dumps({
        'preserved': preserved, 'prop_strokes': {'far': [4, 7], 'near': [3, 5.5]},
        'far_prop_occlusion_retained': True}, indent=2), encoding='utf-8')


if __name__ == '__main__':
    main()
