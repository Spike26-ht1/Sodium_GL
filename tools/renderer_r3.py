#!/usr/bin/env python3
"""R3: exact-input ESSL reconstruction for RenderChunk and Actor, with paired-stage validation."""
import argparse, collections, hashlib, io, json, pathlib, re, struct, zipfile
from lazurite.material import Material
from lazurite.material.encryption import EncryptionType
PASS_NAMES=['DepthOnlyOpaque','AlphaTest','DepthOnlyAlphaTest','Opaque','Transparent']
ROOT='renderer/materials/'
EXPECTED={'RenderChunk':'f962f8feaf0c58049bb80273b17210ac53ab1a87778226d790bb99698b678f2a','Actor':'62c66333b07301737c0a1bdd13cb2eec67635ac2849b6efc9d72fc82ea64612a'}
def sha(b): return hashlib.sha256(b).hexdigest()
def dump(m):
    f=io.BytesIO(); m.write(f); return f.getvalue()
def load(b):
    m=Material(); f=io.BytesIO(b); m.read(f)
    if m.encryption != EncryptionType.NONE or m.version!=26 or f.tell()!=len(b): raise ValueError('unsupported material')
    return m
def verify_uv():
    f=lambda x:struct.unpack('f',struct.pack('f',x))[0]
    k=f(1.525902189314365386962890625e-05)
    for i in range(65536):
        x=i&32767
        assert f(float(x<<1)*k)==f(float(x)*f(2*k))
    return 65536
def optimize(raw,stage,material,pass_name,fragment):
    header,body=raw.decode('ascii').split('void main()',1)
    counts=collections.Counter()
    def sub(label,pat,repl,expect=None):
        nonlocal body
        body,n=re.subn(pat,repl,body)
        if expect is not None and n!=expect: raise ValueError((material,pass_name,stage,label,n,expect))
        if n: counts[label]+=n
    if stage=='vert':
        if material=='Actor':
            sub('projection_copy',r'    mat4 (_\d+) = u_proj;\n    vec4 (_\d+) = \1\[2\];\n    \2\.x \+= SubPixelOffset\.x;\n    \2\.y -= SubPixelOffset\.y;\n    mat4 (_\d+) = u_proj;\n    \3\[2\] = \2;',r'    mat4 \3 = u_proj;\n    \3[2].x += SubPixelOffset.x;\n    \3[2].y -= SubPixelOffset.y;',1)
        if material=='RenderChunk' and pass_name!='DepthOnlyOpaque':
            sub('uv_scale_fold',r'vec2\(\((_\d+) & uvec2\(32767u\)\) << 1u\) \* vec2\(1\.525902189314365386962890625e-05\)',r'vec2(\1 & uvec2(32767u)) * vec2(3.05180437862873077392578125e-05)',1)
        if pass_name.startswith('DepthOnly'):
            # Restrict specialization to varyings absent from the paired fragment interface.
            # Declare/assign them, but remove the calculations that only feed unused outputs.
            frag_header=fragment.decode('ascii').split('void main()',1)[0]
            for typ,name in re.findall(r'(?m)^(?:centroid )?out (?:highp |mediump |lowp )?(vec[234]) (v_\w+);$',header):
                if not re.search(r'\b'+name+r'\b',frag_header):
                    sub('unused_depth_varying',r'(?m)^(    '+name+r' = )[^;\n]+;',r'\g<1>'+typ+'(0.0);',1)
            # Depth vertex mains are straight-line. Remove local definitions and writes that
            # have no read except their own writes. Keep gl_Position and consumed UV unchanged.
            if re.search(r'\b(if|for|while|switch|return)\b',body): raise ValueError('unexpected depth control flow')
            changed=True
            while changed:
                changed=False
                for m in list(re.finditer(r'(?m)^    (?:highp )?(?:[biu]?vec[234]|float|mat4) (_\d+)(?: = [^;\n]+)?;\n',body)):
                    var=m[1]; lines=body.splitlines(True)
                    refs=[i for i,line in enumerate(lines) if re.search(r'\b'+var+r'\b',line)]
                    removable=[]
                    for i in refs:
                        line=lines[i]
                        if re.fullmatch(r'    (?:(?:highp )?(?:[biu]?vec[234]|float|mat4) )?'+var+r'(?:\[[0-9]+\])?(?:\.[xyzw]+)?(?:\s*(?:=|\+=|-=|\*=|/=) [^;\n]+)?;\n',line):
                            # RHS may read own variable, but nothing else reads the result.
                            removable.append(i)
                    if len(refs)==len(removable):
                        body=''.join(line for i,line in enumerate(lines) if i not in removable)
                        counts['dead_depth_statement']+=len(removable); changed=True; break
    else:
        sub('rgb_swizzle',r'(?m)^( +)(_\d+)\.x = (_\d+)\.x;\n\1\2\.y = \3\.y;\n\1\2\.z = \3\.z;',r'\1\2.xyz = \3;')
        sub('dither_xy_only',r'\(v_clipPosition\.xyz / vec3\(v_clipPosition\.w\)\)\.xy',r'(v_clipPosition.xy / vec2(v_clipPosition.w))')
        sub('dither_direction_xyz',r'vec4\((_\d+)\[0\]\.z, \1\[1\]\.z, \1\[2\]\.z, _\d+\)\.xyz',r'vec3(\1[0].z, \1[1].z, \1[2].z)')
        sub('emissive_rgb_only',r'mix\(vec4\(1\.0\), v_light, vec4\((_\d+\.w)\)\)\.xyz',r'mix(vec3(1.0), v_light.xyz, vec3(\1))')
        # Matrix is highp both in local and uniform declarations, and no local writes.
        for m in list(re.finditer(r'(?m)^        highp mat4 (_\d+) = u_view;\n',body)):
            var=m[1]
            if 'uniform highp mat4 u_view;' not in header: raise ValueError('unknown matrix precision')
            if re.search(r'\b'+var+r'(?:\[[^\]]+\])?(?:\.[xyzw]+)?\s*=(?!=)',body.replace(m[0],'',1)): raise ValueError('matrix written')
            body=body.replace(m[0],'',1); body=re.sub(r'\b'+var+r'\b','u_view',body); counts['dither_matrix_copy']+=1
        # For AlphaTest only: evaluate the existing pure alpha predicate first, then
        # execute dithering only for survivors. Preserve the predicate, thresholds and masks.
        if pass_name=='AlphaTest':
            pat=r'(?m)^    highp vec2 (_\d+) = (DitherParams2\[\d+\]\.xy);\n    bool (_\d+);\n    if \(([^\n]+)\)\n    \{\n((?:        [^\n]+\n)*?)        \3 = ([^\n;]+);\n    \}\n    else\n    \{\n        \3 = false;\n    \}\n    if \(\3(?: \|\| ([^\n]+))?\)\n    \{\n        discard;\n    \}\n'
            def early(m):
                if re.search(r'\b(texture\w*|dFdx\w*|dFdy\w*|fwidth\w*)\s*\(',m[5]+m[6]+(m[7] or '')): raise ValueError('nonpure dither')
                pred=('    if ('+m[7]+')\n    {\n        discard;\n    }\n') if m[7] else ''
                return pred+'    if ('+m[4]+')\n    {\n        highp vec2 '+m[1]+' = '+m[2]+';\n'+m[5]+'        if ('+m[6]+')\n        {\n            discard;\n        }\n    }\n'
            sub('alpha_before_dither' if material=='Actor' else 'dither_branch_direct',pat,early,1 if material=='Actor' else None)
        # Fold final color copies, retaining original alpha or forced opaque alpha.
        sub('final_color_copy',r'(?m)^    highp vec4 (_\d+) = (_\d+);\n    highp vec3 (_\d+) = (mix\([^\n]+);\n    \1\.xyz = \3;\n(    \1\.w = 1\.0;\n)?    bgfx_FragData0 = \1;',lambda m:'    highp vec3 '+m[3]+' = '+m[4]+';\n    bgfx_FragData0 = vec4('+m[3]+', '+('1.0' if m[5] else m[2]+'.w')+');')
    # Remove simple read-only, same-precision local aliases with no intervening source write.
    # Unique numeric temporary names are guaranteed by the pinned input; no globals touched.
    again=True
    while again:
        again=False
        for m in re.finditer(r'(?m)^( +)((?:highp )?(?:[biu]?vec[234]|float|mat4)) (_\d+) = (_\d+);\n',body):
            typ,dst,src=m[2],m[3],m[4]; suffix=body[m.end():]
            decl=re.search(r'(?m)^ +'+re.escape(typ)+r' '+src+r'(?:[ ;=])',body[:m.start()])
            if not decl: continue
            uses=list(re.finditer(r'\b'+dst+r'\b',suffix))
            if not uses: 
                body=body[:m.start()]+suffix; counts['unused_alias']+=1; again=True; break
            def written(var,t):
                return re.search(r'\b'+var+r'(?:\[[^\]]+\])?(?:\.[xyzw]+)?\s*(?:[+*/-]?=(?!=)|\+\+|--)',t)
            if written(dst,suffix) or written(src,suffix[:uses[-1].end()]): continue
            body=body[:m.start()]+re.sub(r'\b'+dst+r'\b',src,suffix)
            counts['readonly_alias']+=1; again=True; break
    return (header+'void main()'+body).encode('ascii'),dict(counts)

def reconstruct(data,material,out,edited=None):
    assert sha(data)==EXPECTED[material], (material,sha(data))
    m=load(data); assert dump(m)==data and m.name==material and [p.name for p in m.passes]==PASS_NAMES
    records=[]; pairs=[]; original_pairs=[]; cache={}
    src=out/'source'; src.mkdir(parents=True,exist_ok=True)
    origsrc=out/'original'; origsrc.mkdir(exist_ok=True)
    for p in m.passes:
        assert len(p.variants)==(8 if material=='RenderChunk' else 72)
        for v in p.variants:
            stages={s.stage.name:s for s in v.shaders}
            assert len(v.shaders)==2 and set(stages)=={'Vertex','Fragment'} and all(s.platform.name=='ESSL_310' for s in v.shaders)
            frag=stages['Fragment'].bgfx_shader.shader_bytes
            pair={}; origpair={}
            for stage,kind in [('vert','Vertex'),('frag','Fragment')]:
                s=stages[kind]; old=s.bgfx_shader.shader_bytes; key=(p.name,stage,sha(old),sha(frag) if stage=='vert' else '')
                if key not in cache: cache[key]=optimize(old,stage,material,p.name,frag)
                new,c=cache[key]
                rel=pathlib.Path('editable')/material/p.name/('_'.join(k+'-'+v.flags[k] for k in sorted(v.flags)))/('shader.'+stage)
                if edited:
                    new=(edited/rel).read_bytes()
                    c={'manual_override':1} if new!=old else {}
                assert old.split(b'void main()',1)[0]==new.split(b'void main()',1)[0] and b'\x00' not in new
                fn=sha(new)+'.'+stage; ofn=sha(old)+'.'+stage
                (src/fn).write_bytes(new); (origsrc/ofn).write_bytes(old)
                (out/rel).parent.mkdir(parents=True,exist_ok=True); (out/rel).write_bytes(new)
                s.bgfx_shader.shader_bytes=(out/rel).read_bytes()
                pair[stage]=fn; origpair[stage]=ofn
                records.append(dict(material=material,pass_name=p.name,flags=v.flags,stage=stage,file=fn,original=ofn,editable=rel.as_posix(),changes=c))
            pairs.append(dict(material=material,pass_name=p.name,flags=v.flags,**pair))
            original_pairs.append(dict(material=material,pass_name=p.name,flags=v.flags,**origpair))
    result=dump(m); assert dump(load(result))==result
    # Prove that restoring original stage payloads reproduces every byte of container metadata.
    check=load(result); orig=load(data)
    for pa,pb in zip(check.passes,orig.passes):
        for va,vb in zip(pa.variants,pb.variants):
            for sa,sb in zip(va.shaders,vb.shaders):
                sa.bgfx_shader.shader_bytes=sb.bgfx_shader.shader_bytes
    assert dump(check)==data
    stats={p:dict(stages=sum(r['pass_name']==p for r in records),changed=sum(r['pass_name']==p and r['file']!=r['original'] for r in records)) for p in PASS_NAMES}
    return result,dict(material=material,original_sha256=sha(data),sha256=sha(result),original_bytes=len(data),bytes=len(result),metadata_preserved=True,passes=stats),records,pairs,original_pairs

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('r2',type=pathlib.Path); ap.add_argument('vanilla_zip',type=pathlib.Path); ap.add_argument('output',type=pathlib.Path); ap.add_argument('--edited-source',type=pathlib.Path); a=ap.parse_args()
    a.output.mkdir(parents=True,exist_ok=True)
    verification=verify_uv()
    with zipfile.ZipFile(a.r2) as z,zipfile.ZipFile(a.vanilla_zip) as orig:
        actor_paths=[n for n in orig.namelist() if n.endswith('/Actor.material.bin')]; assert len(actor_paths)==1
        inputs={'RenderChunk':z.read(ROOT+'RenderChunk.material.bin'),'Actor':orig.read(actor_paths[0])}
        all_stats=[]; records=[]; pairs=[]; original_pairs=[]; payloads={}
        for name,data in inputs.items():
            b,stats,rr,pp,oo=reconstruct(data,name,a.output,a.edited_source); payloads[ROOT+name+'.material.bin']=b
            all_stats.append(stats); records+=rr; pairs+=pp; original_pairs+=oo
        target=a.output/'Sodium_GL_3.0.0_RenderChunk_R3_Actor_A1.mcpack'
        with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as w:
            for info in z.infolist():
                n=info.filename; b=payloads.pop(n) if n in payloads else z.read(n)
                if n=='manifest.json':
                    j=json.loads(b); j['header']['version']='3.0.9'; j['modules'][0]['version']='3.0.9'; b=json.dumps(j,ensure_ascii=False,indent=2).encode()
                w.writestr(info,b,compress_type=zipfile.ZIP_DEFLATED)
            for n,b in payloads.items(): w.writestr(zipfile.ZipInfo(n,date_time=(2026,12,17,0,0,0)),b,compress_type=zipfile.ZIP_DEFLATED)
        with zipfile.ZipFile(target) as w:
            assert w.testzip() is None
            assert set(w.namelist())==set(z.namelist())|{ROOT+'Actor.material.bin'}
            assert all(w.read(n)==z.read(n) for n in z.namelist() if n not in {ROOT+'RenderChunk.material.bin','manifest.json'})
        report=dict(materials=all_stats,uv_equivalent_values=verification,records=records,pairs=pairs,original_pairs=original_pairs,bgfx_shaderc_used=False,device_tested=False)
        (a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
        print(json.dumps(all_stats,indent=2)); print(target,target.stat().st_size)
if __name__=='__main__': main()
