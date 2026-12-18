#!/usr/bin/env python3
"""Compile/link baseline and candidate, compare active GLES uniform/attribute signatures."""
import ctypes as C, json, pathlib, sys, os
os.environ.setdefault('EGL_PLATFORM','surfaceless')
P=C.c_void_p; I=C.c_int; U=C.c_uint; S=C.c_char_p
E=C.CDLL('libEGL.so.1')
def egl(name,ret,*args):
    f=getattr(E,name); f.restype=ret; f.argtypes=args; return f
get=egl('eglGetProcAddress',P,S)
def gl(name,ret,*args):
    addr=get(name.encode());
    if not addr: raise RuntimeError(name)
    return C.CFUNCTYPE(ret,*args)(addr)
d=egl('eglGetDisplay',P,P)(None); a=I(); b=I()
if not egl('eglInitialize',U,P,C.POINTER(I),C.POINTER(I))(d,C.byref(a),C.byref(b)): raise RuntimeError('eglInitialize failed')
assert egl('eglBindAPI',U,U)(0x30A0)
attrs=(I*5)(0x3040,0x40,0x3033,1,0x3038); config=P(); n=I()
assert egl('eglChooseConfig',U,P,C.POINTER(I),C.POINTER(P),I,C.POINTER(I))(d,attrs,C.byref(config),1,C.byref(n)) and n.value
ctx=egl('eglCreateContext',P,P,P,P,C.POINTER(I))(d,config,None,(I*3)(0x3098,3,0x3038)); assert ctx
assert egl('eglMakeCurrent',U,P,P,P,P)(d,None,None,ctx)
getstr=gl('glGetString',S,U); print(getstr(0x1F02),getstr(0x1F01))
create=gl('glCreateShader',U,U); source=gl('glShaderSource',None,U,I,C.POINTER(S),C.POINTER(I)); compile_=gl('glCompileShader',None,U); status=gl('glGetShaderiv',None,U,U,C.POINTER(I)); log=gl('glGetShaderInfoLog',None,U,I,C.POINTER(I),P); delete=gl('glDeleteShader',None,U)
cp=gl('glCreateProgram',U); attach=gl('glAttachShader',None,U,U); link=gl('glLinkProgram',None,U); ps=gl('glGetProgramiv',None,U,U,C.POINTER(I)); pl=gl('glGetProgramInfoLog',None,U,I,C.POINTER(I),P); dp=gl('glDeleteProgram',None,U)

active_uniform=gl('glGetActiveUniform',None,U,U,I,C.POINTER(I),C.POINTER(I),C.POINTER(U),P)
active_attrib=gl('glGetActiveAttrib',None,U,U,I,C.POINTER(I),C.POINTER(I),C.POINTER(U),P)
def reflect(program):
    result={}
    for name,count_enum,fn in [('uniforms',0x8B86,active_uniform),('attributes',0x8B89,active_attrib)]:
        count=I(); ps(program,count_enum,C.byref(count)); entries=[]
        for idx in range(count.value):
            buf=C.create_string_buffer(4096); length=I(); size=I(); typ=U()
            fn(program,idx,len(buf),C.byref(length),C.byref(size),C.byref(typ),buf)
            entries.append((buf.value.decode(),size.value,typ.value))
        result[name]=sorted(entries)
    return result
root=pathlib.Path(sys.argv[1]); r=json.loads((root/'report.json').read_text())
def validate(pairs,folder):
    cache={}; compiled=[]; programs={}; result=[]
    for pair in pairs:
        for stage in ['vert','frag']:
            key=pair[stage]
            if key in cache: continue
            sh=create(0x8B31 if stage=='vert' else 0x8B30)
            raw=(root/folder/key).read_bytes(); data=S(raw); length=I(len(raw))
            source(sh,1,C.byref(data),C.byref(length)); compile_(sh)
            ok=I();status(sh,0x8B81,C.byref(ok));buf=C.create_string_buffer(32768);log(sh,len(buf),None,buf)
            cache[key]=(sh,bool(ok.value));compiled.append(dict(file=key,compiled=bool(ok.value),log=buf.value.decode(errors='replace')))
        key=(pair['vert'],pair['frag'])
        if key not in programs:
            ok=I();buf=C.create_string_buffer(32768); interface=None
            if all(cache[k][1] for k in key):
                p=cp(); attach(p,cache[key[0]][0]); attach(p,cache[key[1]][0]);link(p);ps(p,0x8B82,C.byref(ok));pl(p,len(buf),None,buf)
                if ok.value: interface=reflect(p)
                dp(p)
            programs[key]=dict(linked=bool(ok.value),log=buf.value.decode(errors='replace'),interface=interface)
        result.append(dict(material=pair['material'],pass_name=pair['pass_name'],flags=pair['flags'],**programs[key]))
    for sh,_ in cache.values(): delete(sh)
    return dict(compiled=sum(x['compiled'] for x in compiled),unique_shaders=len(compiled),linked=sum(x['linked'] for x in result),pairs=len(result),unique_programs=len(programs),shaders=compiled,programs=result)
old=validate(r['original_pairs'],'original'); new=validate(r['pairs'],'source')
diff=[]
for x,y in zip(old['programs'],new['programs']):
    if x['interface']!=y['interface']: diff.append(dict(material=x['material'],pass_name=x['pass_name'],flags=x['flags'],original=x['interface'],candidate=y['interface']))
summary={}
for name in ['Entity','ShadowOverlay']:
    summary[name]={}
    for version,data,pair_list in [('original',old,r['original_pairs']),('candidate',new,r['pairs'])]:
        relevant=[p for p in data['programs'] if p['material']==name]
        keys={p[s] for p in pair_list if p['material']==name for s in ['vert','frag']}
        summary[name][version]=dict(compiled=sum(x['compiled'] for x in data['shaders'] if x['file'] in keys),unique_shaders=len(keys),linked=sum(x['linked'] for x in relevant),pairs=len(relevant))
    summary[name]['interface_differences']=sum(x['material']==name for x in diff)
result=dict(driver=getstr(0x1F01).decode(),version=getstr(0x1F02).decode(),materials=summary,original=old,candidate=new,interface_differences=diff)
(root/'egl-report.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(summary,indent=2))
sys.exit(0 if old['linked']==old['pairs'] and new['linked']==new['pairs'] and all(x['material']=='ShadowOverlay' for x in diff) else 1)
