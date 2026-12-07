"""Reuse hash-verified unchanged stages and substitute the checked cutout."""
from pathlib import Path
import json,shutil
from hashlib import sha256
from ttc3018_control.cam.freecad import _svg,preview_program
HERE=Path(__file__).resolve().parent
old=HERE/'preview-b'; cut=HERE/'cutout-final'; out=HERE/'preview-c'
plan=json.loads((HERE/'plan.json').read_bytes()); prior=json.loads((old/'plan.json').read_bytes())
a=json.loads((old/'preview-report.json').read_bytes()); b=json.loads((cut/'preview-report.json').read_bytes())
for folder,report in [(old,a),(cut,b)]:
 for key,name in [('plan_sha256','plan.json'),('native_paths_sha256','freecad-paths.json'),('preview_sha256','cutter-sweep.svg')]:
  assert report[key]==sha256((folder/name).read_bytes()).hexdigest()
assert plan['stages'][:-1]==prior['stages'][:-1]
assert json.loads((cut/'plan.json').read_bytes())['stages']==[plan['stages'][-1]]
assert all(not s['checks_failed'] for s in a['stages'][:-1]+b['stages'])
x=json.loads((old/'freecad-paths.json').read_bytes()); y=json.loads((cut/'freecad-paths.json').read_bytes())
assert x['freecad_version']==y['freecad_version']
records=x['stages'][:-1]+y['stages']; findings=a['stages'][:-1]+b['stages']
out.mkdir(exist_ok=False)
raw=json.dumps({'freecad_version':x['freecad_version'],'stages':records}).encode()
pbytes=(HERE/'plan.json').read_bytes(); svg=_svg(plan,[preview_program(s['commands']) for s in records]).encode()
for name,data in [('plan.json',pbytes),('freecad-paths.json',raw),('cutter-sweep.svg',svg)]: (out/name).write_bytes(data)
for i in range(1,6): shutil.copyfile(old/f'{i:02d}-geometry.step',out/f'{i:02d}-geometry.step')
shutil.copyfile(cut/'01-geometry.step',out/'06-geometry.step')
report={'status':'preview-only','freecad_version':x['freecad_version'],'stock_mm':plan['stock_mm'],
 'plan_sha256':sha256(pbytes).hexdigest(),'native_paths_sha256':sha256(raw).hexdigest(),'preview_sha256':sha256(svg).hexdigest(),'stages':findings}
(out/'preview-report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
(out/'assembly-evidence.json').write_text(json.dumps({'unchanged_first_five_stage_report_sha256':sha256((old/'preview-report.json').read_bytes()).hexdigest(),'checked_cutout_report_sha256':sha256((cut/'preview-report.json').read_bytes()).hexdigest(),'all_checks_pass':True},indent=2))
print('Final six-stage preview: all checks pass',flush=True)
