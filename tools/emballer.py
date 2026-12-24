"""Emballe la V4 de l’application, sans la vidéo et les sous-titres de la V1."""
import re
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

root=Path(__file__).resolve().parents[1]
files=['README.md','compose.yaml','Lancer-PixelWar.cmd','Arreter-PixelWar.cmd','.gitignore',
       '.gitattributes','.dockerignore','.github/workflows/ci.yml','PixelWar-cahier-des-charges.md']
for folder in ['api','spark','federation','bigdata','tests','web','video','tools','livrables','docs']:
    for f in (root/folder).rglob('*'):
        if not f.is_file() or any(p in ('__pycache__','node_modules','.work') for p in f.parts):
            continue
        if f.suffix in ('.pyc','.log','.zip','.mp4','.srt') or f.name.startswith('.env'):
            continue
        files.append(f.relative_to(root).as_posix())
target=root/'PixelWar-TP8-V4.zip'
with ZipFile(target,'w',compression=ZIP_DEFLATED,compresslevel=7) as z:
    for name in sorted(files):
        z.write(root/name,'PixelWar/'+name)
with ZipFile(target) as z:
    assert z.testzip() is None
    for asset in re.findall(r'"/(assets/[^"]+|logo.svg)"',z.read('PixelWar/web/dist/index.html').decode()):
        assert z.getinfo('PixelWar/web/dist/'+asset).file_size>0
    for name in ['Rapport-PixelWar.pdf','duel.json','benchmark.csv','benchmark.json']:
        assert z.getinfo('PixelWar/livrables/'+name).file_size>0
    packaged = [n for n in z.namelist() if n.startswith('PixelWar/web/dist/assets/benchmark-') and n.endswith('.csv')]
    assert len(packaged) == 1 and z.read(packaged[0]) == z.read('PixelWar/livrables/benchmark.csv'), 'Recompiler web après la mise à jour du CSV'
    for name in ('api/Dockerfile','spark/Dockerfile','federation/Dockerfile','bigdata/modele/seuil.json','.dockerignore','web/main.tsx','web/package-lock.json','README.md','Lancer-PixelWar.cmd'):
        assert z.getinfo('PixelWar/'+name).file_size>0
print(target.name, len(files),'fichiers',target.stat().st_size,'octets')
