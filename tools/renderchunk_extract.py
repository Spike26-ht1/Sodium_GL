#!/usr/bin/env python3
"""Extract and reconstruct the exact supplied RenderChunk ESSL payloads."""
import argparse, hashlib, json, pathlib, re, struct, zipfile
EXPECTED = '6c4a79fb4dab2c39c69464c3524bd45929ec8fa836482a3d4171086db59396c3'
def sha(b): return hashlib.sha256(b).hexdigest()
def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('reference',type=pathlib.Path); p.add_argument('output',type=pathlib.Path); a=p.parse_args()
    if zipfile.is_zipfile(a.reference):
        with zipfile.ZipFile(a.reference) as z:
            names=[n for n in z.namelist() if n.endswith('/RenderChunk.material.bin')]
            if len(names)!=1: raise ValueError('Expected one RenderChunk in archive')
            data=z.read(names[0])
    else: data=a.reference.read_bytes()
    if sha(data)!=EXPECTED: raise ValueError('Unknown reference; audit format and game version first')
    a.output.mkdir(parents=True,exist_ok=True); src=a.output/'source'; src.mkdir(exist_ok=True)
    chunks=[]; records=[]; cursor=0
    for m in re.finditer(rb'#version 310 es\n',data):
        start=m.start(); prefix=start-4; size=struct.unpack_from('<I',data,prefix)[0]; end=start+size
        if prefix<cursor or end>=len(data) or data[end]!=0: raise ValueError('Invalid source boundary')
        payload=data[start:end]; payload.decode('ascii')
        if b'\0' in payload or not payload.endswith(b'\n\n') or b'void main()' not in payload: raise ValueError('Invalid shader payload')
        stage='vert' if b'gl_Position' in payload else 'frag'
        path=src/f'{sha(payload)}.{stage}'; path.write_bytes(payload)
        chunks.append(data[cursor:prefix]); reread=path.read_bytes(); chunks.extend([struct.pack('<I',len(reread)),reread]); cursor=end
        records.append({'index':len(records),'stage':stage,'offset':start,'size':size,'sha256':sha(payload),'file':path.name})
    chunks.append(data[cursor:]); rebuilt=b''.join(chunks)
    if len(records)!=80 or any(r['stage']!=('vert' if i%2==0 else 'frag') for i,r in enumerate(records)): raise ValueError('Unexpected stage layout')
    if rebuilt!=data: raise ValueError('Non-identical baseline')
    (a.output/'RenderChunk.material.bin').write_bytes(rebuilt)
    report={'reference_sha256':sha(data),'rebuilt_sha256':sha(rebuilt),'byte_identical':True,'shader_count':len(records),'unique_sources':len({r['sha256'] for r in records}),'source_version':'ESSL 310','game_version_verified':False,'runtime_tested':False,'records':records}
    (a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n'); print({k:v for k,v in report.items() if k!='records'})
if __name__=='__main__': main()
