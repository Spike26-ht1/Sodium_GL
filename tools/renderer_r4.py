#!/usr/bin/env python3
"""Sodium GL R4/A2: regenerate per-variant BGFX .sc for Android, compile with pinned RenderDragon shaderc, preserve engine envelopes."""
import copy,argparse,collections,hashlib,io,json,pathlib,re,subprocess,zipfile
from lazurite.material import Material
from lazurite.material.encryption import EncryptionType
from lazurite.material.shader_pass.bgfx_shader import BgfxShader
EXPECTED={'RenderChunk':'388d4e137ddd02c877f389aca988921c6d279e67b032b66a1422fa10a6a3c0da','Actor':'dcc274bf851ab85854629f5caaa4c00b0033c57d2d0e971283c6b5b77bf965b2'}
COMPILER='7b0b2679d788f3d86cfdb8afe33f545e992465b94127b5e6bd85807b261ff87b'
ROOT='renderer/materials/'
def sha(b):return hashlib.sha256(b).hexdigest()
def load(b):
 m=Material();f=io.BytesIO(b);m.read(f)
 if m.version!=26 or m.encryption!=EncryptionType.NONE or f.tell()!=len(b):raise ValueError('unsupported material')
 return m
def dump(m):
 f=io.BytesIO();m.write(f);return f.getvalue()
def optimize(raw,material,pass_name,flags,stage):
 t=raw.decode('ascii');counts=collections.Counter()
 def sub(label,pat,repl):
  nonlocal t
  t,n=re.subn(pat,repl,t)
  if n:counts[label]+=n
 if stage=='vert':
  # Instanced affine transform, three dot products instead of constructing a full mat4.
  sub('instance_affine',r'    mat4 (_\d+);\n    \1\[0\] = vec4\(i_data1.x, i_data2.x, i_data3.x, 0.0\);\n    \1\[1\] = vec4\(i_data1.y, i_data2.y, i_data3.y, 0.0\);\n    \1\[2\] = vec4\(i_data1.z, i_data2.z, i_data3.z, 0.0\);\n    \1\[3\] = vec4\(i_data1.w, i_data2.w, i_data3.w, 1.0\);\n    vec4 (_\d+) = \1 \* vec4\(a_position, 1.0\);',r'    vec4 instancePosition = vec4(a_position, 1.0);\n    vec4 \2 = vec4(dot(i_data1, instancePosition), dot(i_data2, instancePosition), dot(i_data3, instancePosition), 1.0);')
  if material=='Actor':
   # Avoid matrix-matrix multiply when only transformed vectors are needed.
   for m in list(re.finditer(r'(?m)^    mat4 (_\d+) = u_model\[0\] \* Bones\[int\(a_indices\)\];\n',t)):
    name=m[1];t=t.replace(m[0],'    mat4 boneTransform = Bones[int(a_indices)];\n',1)
    t,n=re.subn(r'\b'+name+r' \* (vec4\(a_(?:normal.xyz|position), [01]\.0\))',r'(u_model[0] * (boneTransform * \1))',t)
    assert n in (1,2) and not re.search(r'\b'+name+r'\b',t);counts['skinning_matvec']+=n
   sub('skinning_matvec',r'\(u_model\[0\] \* Bones\[int\(a_indices\)\]\) \* (vec4\(a_(?:normal.xyz|position), [01]\.0\))',r'(u_model[0] * (Bones[int(a_indices)] * \1))')
   # Fancy-only directional light approximation. Retain y, ambient term and overlay.
   if flags.get('Fancy')=='On' and not pass_name.startswith('DepthOnly'):
    sub('fancy_directional_simplification',r'\(\(\(\(1\.0 \+ (_\d+)\.y\) \* 0\.2750000059604644775390625\) \+ \(\(\1\.x \* \1\.x\) \* \(-0\.100000001490116119384765625\)\)\) \+ \(\(\1\.z \* \1\.z\) \* 0\.100000001490116119384765625\)\)',r'((1.0 + \1.y) * 0.2750000059604644775390625)')
 else:
  if material=='RenderChunk' and not pass_name.startswith('DepthOnly'):
   # Explicitly lower ONLY sampled RGB and RGB multiplication precision. Alpha,
   # UV, fog factor, and dithering remain original. Retain the actual lightmap.
   sub('lightmap_rgb_mediump',r'(?m)^    highp vec4 (_\d+) = vec4\(texture\(s_LightMapTexture, v_lightmapUV\)\.xyz \* (_\d+)\.xyz, ([^\n;]+)\);',r'    mediump vec3 lightRGB = texture(s_LightMapTexture, v_lightmapUV).xyz;\n    mediump vec3 baseRGB = \2.xyz;\n    mediump vec3 litRGB = lightRGB * baseRGB;\n    highp vec4 \1 = vec4(litRGB, \3);')
   if counts['lightmap_rgb_mediump']!=1: raise ValueError('unrecognized lightmap')
 return t,dict(counts)
IO=re.compile(r'(?m)^(?:(centroid|flat|smooth) )?(in|out) (?:(highp|mediump|lowp) )?(\w+) (\w+);$')
def stage_name(i,vertex):
 if i.name.startswith('instanceData'):return 'i_data'+str(int(i.name.removeprefix('instanceData'))+1)
 return 'a_'+i.semantic.get_variable_name() if vertex else 'v_'+i.name
def source_pair(vs,fs,texts):
 sem={stage_name(i,True):i.semantic.get_name() for i in vs.inputs}|{stage_name(i,False):i.semantic.get_name() for i in fs.inputs}
 vary={}; result={}
 for stage in ['vert','frag']:
  txt=texts[stage]; ins=[];outs=[]
  for qual,direction,prec,typ,name in IO.findall(txt):
   assert name in sem,(name,sem)
   line=f'{prec or "highp"} {qual+" " if qual else ""}{typ} {name} : {sem[name]};'
   assert name not in vary or vary[name]==line,(name,vary.get(name),line)
   vary[name]=line
   (ins if direction=='in' else outs).append(name)
  txt=IO.sub('',txt)
  txt=re.sub(r'(?m)^#version[^\n]*\n','',txt)
  # Explicit fragment output retained to avoid shaderc's lower-precision default.
  result[stage]=('$input '+', '.join(ins)+'\n' if ins else '')+('$output '+', '.join(outs)+'\n' if outs else '')+txt
 return result,'\n'.join(vary.values())+'\n'
def verify_body(src,compiled):
 # ESSL preprocessor may alter whitespace; compare token spelling in main.
 body=lambda t:re.sub(r'\s+','',t.split('void main()',1)[1])
 if body(src)!=body(compiled):raise ValueError('shaderc changed main body unexpectedly')
def main():
 ap=argparse.ArgumentParser();ap.add_argument('base',type=pathlib.Path);ap.add_argument('shaderc',type=pathlib.Path);ap.add_argument('output',type=pathlib.Path);a=ap.parse_args()
 compiler=a.shaderc.resolve();assert sha(compiler.read_bytes())==COMPILER
 version=subprocess.check_output([compiler,'-v'],text=True).strip();print(version)
 out=a.output;out.mkdir(parents=True,exist_ok=True); (out/'source').mkdir(exist_ok=True);(out/'original').mkdir(exist_ok=True)
 records=[];pairs=[];original_pairs=[];stats=[];payloads={};cache={}
 with zipfile.ZipFile(a.base) as z:
  for material in EXPECTED:
   data=z.read(ROOT+material+'.material.bin');assert sha(data)==EXPECTED[material]
   m=load(data);assert dump(m)==data;pass_stats={}
   for p in m.passes:
    ps=collections.Counter()
    for idx,v in enumerate(p.variants):
     stage_map={s.stage.name:s for s in v.shaders};assert set(stage_map)=={'Vertex','Fragment'}
     vs,fs=stage_map['Vertex'],stage_map['Fragment']
     texts={};changes={}
     for stage,s in [('vert',vs),('frag',fs)]:
      texts[stage],changes[stage]=optimize(s.bgfx_shader.shader_bytes,material,p.name,v.flags,stage)
     sc,vary=source_pair(vs,fs,texts)
     path=out/'bgfx'/material/p.name/f'{idx:03d}';path.mkdir(parents=True,exist_ok=True)
     (path/'varying.def.sc').write_text(vary)
     pair=dict(material=material,pass_name=p.name,flags=v.flags);oldpair=pair.copy()
     for stage,s in [('vert',vs),('frag',fs)]:
      old=s.bgfx_shader.shader_bytes
      scfile=path/(stage+'.sc');scfile.write_text(sc[stage])
      key=(stage,sha(sc[stage].encode()),sha(vary.encode()))
      if key not in cache:
       binfile=path/(stage+'.bin'); cmd=[str(compiler),'-f',str(scfile),'-o',str(binfile),'--platform','android','-p','310_es','--type',s.stage.name.lower(),'--varyingdef',str(path/'varying.def.sc')]
       proc=subprocess.run(cmd,capture_output=True,text=True)
       if proc.returncode or 'ERROR:' in proc.stderr:raise RuntimeError((material,p.name,idx,stage,proc.stderr,proc.stdout))
       raw=binfile.read_bytes();f=io.BytesIO(raw);bg=BgfxShader();bg.read(f,s.platform,s.stage);assert f.tell()==len(raw)
       verify_body(texts[stage],bg.shader_bytes.decode())
       cache[key]=(bg.shader_bytes,bg.serialize_properties(),sha(raw))
      new,compiled_metadata,binsha=cache[key]
      # Compiler's generated uniforms/hash differ from Minecraft's proprietary envelope.
      # Transplant compiler-emitted ESSL only; retain all original runtime-binding metadata.
      s.bgfx_shader.shader_bytes=new
      fn=sha(new)+'.'+stage;ofn=sha(old)+'.'+stage
      (out/'source'/fn).write_bytes(new);(out/'original'/ofn).write_bytes(old)
      pair[stage]=fn;oldpair[stage]=ofn
      ps['stages']+=1;ps['optimized']+=bool(changes[stage]);ps['shaderc_recompiled']+=1;ps.update(changes[stage])
      records.append(dict(material=material,pass_name=p.name,flags=v.flags,stage=stage,file=fn,original=ofn,changes=changes[stage],bgfx_source=str(scfile.relative_to(out)),shaderc_binary_sha256=binsha,compiled_metadata=compiled_metadata))
     pairs.append(pair);original_pairs.append(oldpair)
    pass_stats[p.name]=dict(ps)
   result=dump(m);check=load(result);assert dump(check)==result
   original=load(data)
   for p,q in zip(check.passes,original.passes):
    for v,w in zip(p.variants,q.variants):
     for s,t in zip(v.shaders,w.shaders):s.bgfx_shader.shader_bytes=t.bgfx_shader.shader_bytes
   assert dump(check)==data
   payloads[ROOT+material+'.material.bin']=result
   stats.append(dict(material=material,original_bytes=len(data),bytes=len(result),sha256=sha(result),metadata_preserved=True,passes=pass_stats))
  target=out/'Sodium_GL_3.0.0_RenderChunk_R4_Actor_A2.mcpack'
  with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as w:
   for info in z.infolist():
    n=info.filename;b=payloads.get(n,z.read(n))
    if n=='manifest.json':
     j=json.loads(b);j['header']['version']='3.0.10';j['modules'][0]['version']='3.0.10';b=json.dumps(j,ensure_ascii=False,indent=2).encode()
    w.writestr(copy.copy(info),b,compress_type=zipfile.ZIP_DEFLATED)
  with zipfile.ZipFile(target) as q:
   assert q.testzip() is None and set(q.namelist())==set(z.namelist())
   assert all(q.read(n)==z.read(n) for n in z.namelist() if n not in set(payloads)|{'manifest.json'})
 report=dict(materials=stats,records=records,pairs=pairs,original_pairs=original_pairs,shaderc_version=version,shaderc_sha256=COMPILER,compiler_invocations=len(cache),bgfx_source='per-variant ESSL-oriented BGFX .sc with recovered varying metadata',compiler_envelope_replaced=False,device_tested=False)
 (out/'report.json').write_text(json.dumps(report,indent=2)+'\n')
 print(json.dumps(stats,indent=2));print('compiler invocations',len(cache), 'pack',target)
if __name__=='__main__':main()
