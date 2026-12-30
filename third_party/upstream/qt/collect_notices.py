"""Fetch reference notices from official Qt repositories; not a binary compliance audit."""
from pathlib import Path
import urllib.request, json, hashlib, concurrent.futures, posixpath
ROOT=Path(__file__).resolve().parent
REF='v6.12.0'
manifest=[]; errors=[]
def fetch(job):
 url,rel=job
 try:
  data=urllib.request.urlopen(url,timeout=20).read()
  path=ROOT/rel; path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data)
  return {'path':rel,'url':url,'sha256':hashlib.sha256(data).hexdigest(),'bytes':len(data)}
 except Exception as e:return {'url':url,'path':rel,'error':str(e)}
def batch(jobs):
 results=list(concurrent.futures.ThreadPoolExecutor(max_workers=20).map(fetch,jobs))
 for r in results:
  (errors if 'error' in r else manifest).append(r)
 return results
repos=['pyside/pyside-setup','qt/qtbase','qt/qtdeclarative','qt/qttools','qt/qtsvg']
trees={}
for repo in repos:
 url=f'https://api.github.com/repos/{repo}/git/trees/{REF}?recursive=1'
 try:trees[repo]=json.load(urllib.request.urlopen(url,timeout=20))
 except Exception as e:errors.append({'url':url,'error':str(e)})
jobs=[]; attrs=[]
for repo,tree in trees.items():
 label=repo.split('/')[-1]
 for entry in tree.get('tree',[]):
  p=entry['path']
  if p.startswith('LICENSES/') and entry['type']=='blob' and 'Commercial' not in p:
   jobs.append((f'https://raw.githubusercontent.com/{repo}/{REF}/{p}',f'{label}/{p}'))
  elif p.endswith('qt_attribution.json') and (p.startswith('src/') or p.startswith('sources/')) and '/wayland/' not in p:
   jobs.append((f'https://raw.githubusercontent.com/{repo}/{REF}/{p}',f'{label}/{p}')); attrs.append((repo,p))
batch(jobs)
# Include original component-specific texts named by attribution records.
more=[]
for repo,p in attrs:
 f=ROOT/repo.split('/')[-1]/p
 if not f.exists():continue
 try:entries=json.loads(f.read_text(),strict=False)
 except Exception:continue
 if isinstance(entries,dict):entries=[entries]
 for ent in entries:
  lf=ent.get('LicenseFile')
  if isinstance(lf,str):
   sourcepath=posixpath.normpath(posixpath.join(posixpath.dirname(p),lf))
   more.append((f'https://raw.githubusercontent.com/{repo}/{REF}/{sourcepath}',f'{repo.split("/")[-1]}/{sourcepath}'))
batch(list(dict.fromkeys(more)))
batch([
 ('https://doc.qt.io/qt-6/licenses-used-in-qt.html','reference/qt-6.12-third-party-index.html'),
 ('https://doc.qt.io/qtforpython-6/licenses.html','reference/qt-for-python-licenses.html'),
 (f'https://raw.githubusercontent.com/pyside/pyside-setup/{REF}/sources/pyside6/libpyside/pyside.cpp','copyright-sources/pyside.cpp'),
 (f'https://raw.githubusercontent.com/pyside/pyside-setup/{REF}/sources/shiboken6/libshiboken/basewrapper.cpp','copyright-sources/shiboken-basewrapper.cpp'),
])
(ROOT/'provenance.json').write_text(json.dumps({'qt_version':'6.12.0','retrieved_utc_date':'2026-10-15','scope':'Reference license and attribution material for source-only launcher distribution; not evidence of exact wheel build contents or fulfillment of binary redistributor corresponding-source obligations.','repository_refs':{k:{'tag':REF,'commit':v.get('sha')} for k,v in trees.items()},'files':sorted(manifest,key=lambda r:r['path']),'errors':errors},indent=2)+'\n')
print(json.dumps({'files':len(manifest),'errors':errors},indent=2))
