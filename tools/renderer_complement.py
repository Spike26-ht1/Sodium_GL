"""Compile Entity and an experimental no-shadow overlay; preserve R4/A2."""
import copy,io,json,pathlib,subprocess,zipfile
from renderer_r4 import load,dump,sha,source_pair,COMPILER,ROOT
from renderer_r3 import optimize
from lazurite.material.shader_pass.bgfx_shader import BgfxShader
out=pathlib.Path('complement');out.mkdir(exist_ok=True)
for n in ['source','original','bgfx']:(out/n).mkdir(exist_ok=True)
compiler=pathlib.Path('r4work/shaderc').resolve();assert sha(compiler.read_bytes())==COMPILER
base=zipfile.ZipFile('r4/Sodium_GL_3.0.0_RenderChunk_R4_Actor_A2.mcpack')
original=zipfile.ZipFile('inputs/Sodium GL 3.0.zip'); supplied=zipfile.ZipFile('upload/material.zip')
inputs={'Entity':original.read('Sodium GL 3.0/src/renderer/materials/Entity.material.bin'),'ShadowOverlay':supplied.read('ShadowOverlay.material.bin')}
payloads={};records=[];pairs=[];oldpairs=[];stats=[];cache={}
for name,data in inputs.items():
 m=load(data);assert dump(m)==data
 counts={}
 for p in m.passes:
  counts[p.name]=len(p.variants)
  for idx,v in enumerate(p.variants):
   ss={s.stage.name:s for s in v.shaders};assert set(ss)=={'Vertex','Fragment'}
   texts={};changes={}
   for stage,kind in [('vert','Vertex'),('frag','Fragment')]:
    s=ss[kind];raw=s.bgfx_shader.shader_bytes
    if name=='ShadowOverlay' and stage=='frag':
     # Suppress all writes to framebuffer/depth/stencil on this overlay.
     texts[stage]=raw.decode().split('void main()',1)[0]+'void main()\n{\n    discard;\n}\n'
     changes[stage]={'overlay_discard':1}
    elif name=='Entity':
     new,cc=optimize(raw,stage,name,p.name,ss['Fragment'].bgfx_shader.shader_bytes)
     texts[stage]=new.decode();changes[stage]=cc
    else:texts[stage]=raw.decode();changes[stage]={}
   sc,vary=source_pair(ss['Vertex'],ss['Fragment'],texts)
   d=out/'bgfx'/name/p.name/str(idx);d.mkdir(parents=True,exist_ok=True);(d/'varying.def.sc').write_text(vary)
   pair=dict(material=name,pass_name=p.name,flags=v.flags);oldpair=pair.copy()
   for stage,kind in [('vert','Vertex'),('frag','Fragment')]:
    s=ss[kind];old=s.bgfx_shader.shader_bytes;f=d/(stage+'.sc');f.write_text(sc[stage])
    key=(stage,sha(sc[stage].encode()),sha(vary.encode()))
    if key not in cache:
     dest=d/(stage+'.bin')
     proc=subprocess.run([str(compiler),'-f',str(f),'-o',str(dest),'--platform','android','-p','310_es','--type',kind.lower(),'--varyingdef',str(d/'varying.def.sc')],capture_output=True,text=True)
     assert proc.returncode==0,(name,p.name,proc.stderr)
     compiled=BgfxShader();compiled.read(io.BytesIO(dest.read_bytes()),s.platform,s.stage);cache[key]=compiled.shader_bytes
    new=cache[key];s.bgfx_shader.shader_bytes=new
    fn=sha(new)+'.'+stage;ofn=sha(old)+'.'+stage
    (out/'source'/fn).write_bytes(new);(out/'original'/ofn).write_bytes(old)
    pair[stage]=fn;oldpair[stage]=ofn
    records.append(dict(material=name,pass_name=p.name,flags=v.flags,stage=stage,file=fn,original=ofn,changes=changes[stage]))
   pairs.append(pair);oldpairs.append(oldpair)
 result=dump(m);check=load(result);assert dump(check)==result
 ref=load(data)
 for p,q in zip(check.passes,ref.passes):
  for v,w in zip(p.variants,q.variants):
   for s,t in zip(v.shaders,w.shaders):s.bgfx_shader.shader_bytes=t.bgfx_shader.shader_bytes
 assert dump(check)==data
 payloads[ROOT+name+'.material.bin']=result
 stats.append(dict(material=name,passes=counts,input_sha256=sha(data),output_sha256=sha(result),metadata_preserved=True))
report=dict(records=records,pairs=pairs,original_pairs=oldpairs,materials=stats,shaderc_invocations=len(cache),device_tested=False,shadow_note='Overlay fragment discards. ShadowVolume is absent: volume submission and stencil costs are not eliminated. Runtime stencil interactions require testing.')
(out/'report.json').write_text(json.dumps(report,indent=2))
target=out/'Sodium_GL_3.0.0_Entity_E1_NoShadow_Test.mcpack'
with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as w:
 for info in base.infolist():
  b=base.read(info.filename)
  if info.filename=='manifest.json':
   j=json.loads(b);j['header']['version']='3.0.11';j['modules'][0]['version']='3.0.11';b=json.dumps(j,indent=2,ensure_ascii=False).encode()
  w.writestr(copy.copy(info),b,compress_type=zipfile.ZIP_DEFLATED)
 for n,b in payloads.items():w.writestr(n,b)
with zipfile.ZipFile(target) as w:
 assert w.testzip() is None
 assert all(w.read(n)==base.read(n) for n in base.namelist() if n!='manifest.json')
print(json.dumps(stats,indent=2));print('stages',len(records),'pairs',len(pairs),'compiler invocations',len(cache))
