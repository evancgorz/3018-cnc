"""Bound FreeCAD document complexity by batching independent pocket faces.

Every input region is used once, in original order. Final combined paths pass
the normal optimizer, cutter-sweep, depth and geometry checks before export.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
from pathlib import Path
import subprocess

from ttc3018_control.cam.freecad import optimize_preview_links, inspect_preview
import ttc3018_control.cam.freecad as cam


HERE = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--freecad-python', type=Path, required=True)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(exist_ok=False)
    raw = (HERE / 'plan.json').read_bytes()
    plan = json.loads(raw)
    (output / 'plan.json').write_bytes(raw)
    batches = []
    for index, stage in enumerate(plan['stages']):
        size = 24 if stage['mode'] == 'v-pocket' else len(stage['regions'])
        for offset in range(0, len(stage['regions']), size):
            batch = deepcopy(plan)
            part = deepcopy(stage)
            part['regions'] = stage['regions'][offset:offset+size]
            batch['stages'] = [part]
            batches.append((index, offset, batch))
    worker = Path(cam.__file__).with_name('freecad_runner.py')

    def generate(item):
        index, offset, batch = item
        folder = output / f'batch-{index+1:02d}-{offset:03d}'
        folder.mkdir()
        source = folder / 'plan.json'
        source.write_text(json.dumps(batch), encoding='utf-8')
        result = subprocess.run([str(args.freecad_python), str(worker), str(source), str(folder)],
                                cwd=args.freecad_python.parent, capture_output=True, text=True,
                                timeout=600, creationflags=subprocess.CREATE_NO_WINDOW)
        (folder / 'freecad.log').write_text(result.stdout+result.stderr, encoding='utf-8')
        if result.returncode:
            raise RuntimeError(f'FreeCAD batch failed: {folder}')
        native = json.loads((folder / 'freecad-paths.json').read_bytes())
        print(f'Generated stage {index+1}, regions {offset+1}-{offset+len(batch["stages"][0]["regions"])}', flush=True)
        return index, native

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(generate, batches))
    version = results[0][1]['freecad_version']
    records = [{'name': stage['name'], 'commands': []} for stage in plan['stages']]
    for index, native in results:
        assert native['freecad_version'] == version
        records[index]['commands'].extend(native['stages'][0]['commands'])
    # Export complete dimensioned stage geometry separately from pocket batching.
    geometry_script = output / 'export_geometry.py'
    geometry_script.write_text("""import sys,json
from pathlib import Path
import FreeCAD as App
import Part
sys.path.insert(0, sys.argv[1])
from freecad_runner import face
out=Path(sys.argv[2]); plan=json.loads((out/'plan.json').read_text())
for i,stage in enumerate(plan['stages'],1):
 doc=App.newDocument('Geometry'+str(i)); model=doc.addObject('Part::Feature','Workpiece')
 if stage['mode']=='profile': model.Shape=face(stage['regions'][0],0).extrude(App.Vector(0,0,-plan['stock_mm'][2]))
 else: model.Shape=Part.makeCompound([face(r,-stage['depth_mm']) for r in stage['regions']])
 assert model.Shape.isValid()
 Part.export([model],str(out/f'{i:02d}-geometry.step')); App.closeDocument(doc.Name)
""", encoding='utf-8')
    subprocess.run([str(args.freecad_python), str(geometry_script), str(worker.parent), str(output)],
                   cwd=args.freecad_python.parent, check=True, capture_output=True, timeout=120,
                   creationflags=subprocess.CREATE_NO_WINDOW)
    (output / 'freecad-paths.json').write_text(json.dumps({'freecad_version':version,'stages':records}), encoding='utf-8')
    (output / 'batch-evidence.json').write_text(json.dumps({'regions_per_batch':24,
        'batches':[{'stage':i+1,'first_region':offset,'count':len(batch['stages'][0]['regions'])}
                   for i,offset,batch in batches], 'all_regions_once_in_original_order':True},indent=2))
    optimize_preview_links(output)
    report = inspect_preview(output)
    assert not any(stage['checks_failed'] for stage in report['stages']), report
    print('Batched FreeCAD preview validated',flush=True)


if __name__ == '__main__': main()
