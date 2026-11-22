#!/usr/bin/env python3
"""Package every mod file and verify archive integrity; no Factorio installation needed."""
from pathlib import Path
import argparse, hashlib, json, zipfile
parser = argparse.ArgumentParser()
parser.add_argument('output', type=Path)
args = parser.parse_args()
source = Path(__file__).resolve().parent / 'fv_embodied_agent'
info = json.loads((source / 'info.json').read_text())
name = f"{info['name']}_{info['version']}"
args.output.mkdir(parents=True, exist_ok=True)
output = args.output / (name + '.zip')
files = sorted(p for p in source.rglob('*') if p.is_file())
with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as archive:
    for path in files:
        archive.write(path, name + '/' + path.relative_to(source).as_posix())
with zipfile.ZipFile(output) as archive:
    assert archive.testzip() is None
    assert len(archive.namelist()) == len(files)
    assert name + '/utils/utils.lua' in archive.namelist()
print(f'{output}: {len(files)} files, SHA256 {hashlib.sha256(output.read_bytes()).hexdigest()}')
