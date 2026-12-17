#!/usr/bin/env python3
"""Reconstruct and repack all RenderChunk ESSL 310 stages from the tested R1 input.
Requires lazurite==0.13.0. No BGFX shaderc or FPS claims are made.
"""
import argparse, hashlib, io, json, pathlib, re, zipfile, collections, struct
from lazurite.material import Material
from lazurite.material.encryption import EncryptionType
PATH = 'renderer/materials/RenderChunk.material.bin'
EXPECTED = '7153c3f675989215dc1e7a453fa649703357fe3bde3a4be7571673c417a81e5f'
PASSES = ['DepthOnlyOpaque','AlphaTest','DepthOnlyAlphaTest','Opaque','Transparent']
def sha(b): return hashlib.sha256(b).hexdigest()
def load(b):
    m=Material(); f=io.BytesIO(b); m.read(f)
    if m.encryption!=EncryptionType.NONE or f.tell()!=len(b) or m.version!=26: raise ValueError('unsupported material')
    return m
def dump(m):
    f=io.BytesIO(); m.write(f); return f.getvalue()
# Each rewrite is constrained to the known R1 layout and preserves arithmetic order
# except the UV sign calculation, exactly equivalent for the one-bit domain.
def rewrite(raw, stage, pass_name):
    t=raw.decode('ascii'); before=t; counts=collections.Counter()
    def sub(name,pat,repl,expected=None):
        nonlocal t
        t,n=re.subn(pat,repl,t)
        if expected is not None and n!=expected: raise ValueError((pass_name,stage,name,n,expected))
        if n: counts[name]+=n
    if stage=='vert':
        if pass_name=='DepthOnlyOpaque':
            sub('constant_uv',r'    vec2 (_\d+) = round\(vec2\(0\.0\)\);\n    uvec2 (_\d+) = uvec2\(\1\);\n    vec2 (_\d+) = [^\n]+;\n    \3\.x \+= [^\n]+;\n    \3\.y \+= [^\n]+;',r'    vec2 \3 = vec2(-3.0517578125e-05);',1)
        else:
            sub('vector_uv_decode',r'    vec2 (_\d+) = vec2\(float\(\((_\d+)\.x & 32767u\) << uint\(1\)\), float\(\(\2\.y & 32767u\) << uint\(1\)\)\) \* vec2\(1\.525902189314365386962890625e-05\);\n    \1\.x \+= \(3\.0517578125e-05 \* \(\(2\.0 \* float\(\(\2\.x & 32768u\) >> uint\(15\)\)\) - 1\.0\)\);\n    \1\.y \+= \(3\.0517578125e-05 \* \(\(2\.0 \* float\(\(\2\.y & 32768u\) >> uint\(15\)\)\) - 1\.0\)\);',r'    vec2 \1 = vec2((\2 & uvec2(32767u)) << 1u) * vec2(1.525902189314365386962890625e-05);\n    \1 += mix(vec2(-3.0517578125e-05), vec2(3.0517578125e-05), notEqual(\2 & uvec2(32768u), uvec2(0u)));',1)
        sub('projection_copy',r'    mat4 (_\d+) = u_proj;\n    vec4 (_\d+) = \1\[2\];\n    \2\.x \+= SubPixelOffset\.x;\n    \2\.y -= SubPixelOffset\.y;\n    mat4 (_\d+) = u_proj;\n    \3\[2\] = \2;',r'    mat4 \3 = u_proj;\n    \3[2].x += SubPixelOffset.x;\n    \3[2].y -= SubPixelOffset.y;',1)
        # Single-assignment UV alias; restrict to the known lightmap expression.
        m=re.search(r'    uvec2 (_\d+) = (_\d+);\n',t)
        if m:
            old,new=m.groups()
            if len(re.findall(r'\b'+old+r'\b',t))!=3: raise ValueError('unknown UV alias use')
            t=t[:m.start()]+t[m.end():]; t=re.sub(r'\b'+old+r'\b',new,t); counts['lightmap_alias']+=1
        # Reuse exactly identical fog parameter selection in Transparent.
        if pass_name=='Transparent':
            matches=list(re.finditer(r'(?m)^\s+vec4 (_\d+) = (mix\(FogAndDistanceControl,[^\n]+);$',t))
            if len(matches)!=2 or matches[0][2]!=matches[1][2]: raise ValueError('fog expression mismatch')
            first,second=matches
            t=t[:second.start()]+t[second.end():]; t=re.sub(r'\b'+second[1]+r'\b',first[1],t); counts['reuse_fog_selection']+=1
    else:
        if pass_name=='DepthOnlyAlphaTest':
            sub('alpha_only_sample',r'highp vec4 (_\d+) = texture\(s_MatTexture, v_texcoord0\);\n    if \(\1\.w < 0\.5\)',r'highp float alpha = texture(s_MatTexture, v_texcoord0).w;\n    if (alpha < 0.5)',1)
        # Simplify RGB assignments without changing precision, expression order or alpha.
        sub('rgb_swizzle',r'(?m)^( +)(_\d+)\.x = (_\d+)\.x;\n\1\2\.y = \3\.y;\n\1\2\.z = \3\.z;',r'\1\2.xyz = \3;',0 if pass_name.startswith('DepthOnly') else None)
        sub('false_or',r'if \(false \|\| \((_\d+\.w < 0\.5)\)\)',r'if (\1)')
        # No change to transparent dithering's alpha-zero semantics.
        sub('dither_xy_only',r'\(v_clipPosition\.xyz / vec3\(v_clipPosition\.w\)\)\.xy',r'(v_clipPosition.xy / vec2(v_clipPosition.w))')
        sub('dither_view_direction',r'vec4\((_\d+)\[0\]\.z, \1\[1\]\.z, \1\[2\]\.z, _\d+\)\.xyz',r'vec3(\1[0].z, \1[1].z, \1[2].z)')
        # Remove final color copy; preserve the original highp intermediate mix.
        sub('final_color_copy',r'    highp vec4 (_\d+) = (_\d+);\n    highp vec3 (_\d+) = (mix\([^\n]+);\n    \1\.xyz = \3;\n    bgfx_FragData0 = \1;',r'    highp vec3 \3 = \4;\n    bgfx_FragData0 = vec4(\3, \2.w);',0 if pass_name.startswith('DepthOnly') else 1)
    # Original interface/global declarations must remain byte-identical.
    if t.split('void main()',1)[0]!=before.split('void main()',1)[0]: raise ValueError('interface changed')
    return t.encode('ascii'),dict(counts)
def verify_uv():
    f=lambda x: struct.unpack("f",struct.pack("f",x))[0]
    for u in range(65536):
        base=f(f(float((u & 32767)<<1))*f(1.525902189314365386962890625e-05))
        old=f(base+f(f(3.0517578125e-05)*f(f(2.0*float((u&32768)>>15))-1.0)))
        new=f(base+(-3.0517578125e-05 if not u&32768 else 3.0517578125e-05))
        if struct.pack("f",old)!=struct.pack("f",new): raise ValueError(("UV",u))
    return 65536
def main():
    ap=argparse.ArgumentParser(); ap.add_argument('r1',type=pathlib.Path); ap.add_argument('output',type=pathlib.Path); ap.add_argument('--edited-source',type=pathlib.Path,help='optional directory of edited per-variant sources'); args=ap.parse_args()
    out=args.output; out.mkdir(parents=True,exist_ok=True); src=out/'source'; src.mkdir(exist_ok=True); editable=out/'editable'; editable.mkdir(exist_ok=True); uv_verified=verify_uv()
    with zipfile.ZipFile(args.r1) as z:
        data=z.read(PATH)
        if sha(data)!=EXPECTED: raise ValueError('expected tested R1 material SHA256')
        m=load(data)
        assert dump(m)==data and [p.name for p in m.passes]==PASSES
        records=[]
        for p in m.passes:
            assert len(p.variants)==8
            for v in p.variants:
                assert len(v.shaders)==2
                for s in v.shaders:
                    assert s.platform.name=='ESSL_310'
                    stage={'Vertex':'vert','Fragment':'frag'}[s.stage.name]
                    old=s.bgfx_shader.shader_bytes
                    new,changes=rewrite(old,stage,p.name)
                    # Store the editable ESSL source and load it back as the build input.
                    rel=pathlib.Path(p.name)/('_'.join(k+'-'+v.flags[k] for k in sorted(v.flags)))/('shader.'+stage)
                    if args.edited_source:
                        new=(args.edited_source/rel).read_bytes()
                        if new.split(b'void main()',1)[0]!=old.split(b'void main()',1)[0] or b'\x00' in new: raise ValueError('edited source interface changed')
                        changes={'manual_override':1} if new!=old else {}
                    (editable/rel).parent.mkdir(parents=True,exist_ok=True)
                    (editable/rel).write_bytes(new)
                    key=sha(new)+'.'+stage; (src/key).write_bytes(new)
                    s.bgfx_shader.shader_bytes=(src/key).read_bytes()
                    records.append(dict(pass_name=p.name,flags=v.flags,stage=stage,file=key,editable_file=rel.as_posix(),sha256=sha(new),original_sha256=sha(old),changes=changes))
        assert len(records)==80
        result=dump(m); assert result!=data and dump(load(result))==result
        check=load(result); orig=load(data)
        for a,b in zip(check.passes,orig.passes):
            for va,vb in zip(a.variants,b.variants):
                for sa,sb in zip(va.shaders,vb.shaders):
                    sa.bgfx_shader.shader_bytes=sb.bgfx_shader.shader_bytes
        assert dump(check)==data
        target=out/'Sodium_GL_3.0.0_RenderChunk_R2.mcpack'
        with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as w:
            for name in z.namelist():
                b=z.read(name)
                if name==PATH: b=result
                elif name=='manifest.json':
                    j=json.loads(b); j['header']['version']='3.0.8'; j['modules'][0]['version']='3.0.8'; b=json.dumps(j,ensure_ascii=False,indent=2).encode()
                w.writestr(z.getinfo(name),b,compress_type=zipfile.ZIP_DEFLATED)
        with zipfile.ZipFile(target) as w:
            assert w.testzip() is None and set(w.namelist())==set(z.namelist())
            assert all(w.read(n)==z.read(n) for n in z.namelist() if n not in (PATH,'manifest.json'))
        stats={p:dict(stages=sum(r['pass_name']==p for r in records),changed=sum(r['pass_name']==p and bool(r['changes']) for r in records)) for p in PASSES}
        report=dict(reference_sha256=sha(data),modified_sha256=sha(result),reference_bytes=len(data),modified_bytes=len(result),metadata_preserved=True,uv_scalar_float32_verified=uv_verified,passes=stats,records=records,bgfx_sc_restored=False,bgfx_shaderc_used=False,device_tested=False)
        (out/'report.json').write_text(json.dumps(report,indent=2)+'\n')
        print(json.dumps(stats,indent=2)); print(target, target.stat().st_size)
if __name__=='__main__': main()
