"""Emballe les sources, l’interface compilée et les livrables, hors caches locaux."""
import re
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

root=Path(__file__).resolve().parents[1]
files=['README.md','compose.yaml','Lancer-PixelWar.cmd','Arreter-PixelWar.cmd','.gitignore']
for folder in ['api','spark','tests','web','video','tools','livrables','docs']:
    for f in (root/folder).rglob('*'):
        if not f.is_file() or any(p in ('__pycache__','node_modules','.work') for p in f.parts):
            continue
        if f.suffix in ('.pyc','.log','.zip') or f.name.startswith('.env'):
            continue
        files.append(f.relative_to(root).as_posix())
target=root/'PixelWar-TP8.zip'
with ZipFile(target,'w',compression=ZIP_DEFLATED,compresslevel=7) as z:
    for name in sorted(files):
        z.write(root/name,'PixelWar/'+name)
with ZipFile(target) as z:
    assert z.testzip() is None
    for asset in re.findall(r'"/(assets/[^"]+|logo.svg)"',z.read('PixelWar/web/dist/index.html').decode()):
        assert z.getinfo('PixelWar/web/dist/'+asset).file_size>0
    for name in ['Rapport-PixelWar.pdf','PixelWar.mp4','duel.json','PixelWar.srt']:
        assert z.getinfo('PixelWar/livrables/'+name).file_size>0
    for name in ('api/Dockerfile','spark/Dockerfile','web/main.tsx','web/package-lock.json','README.md','Lancer-PixelWar.cmd'):
        assert z.getinfo('PixelWar/'+name).file_size>0
print(target.name, len(files),'fichiers',target.stat().st_size,'octets')
