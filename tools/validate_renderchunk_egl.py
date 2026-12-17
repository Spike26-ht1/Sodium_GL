#!/usr/bin/env python3
"""Compile/link extracted shader pairs in an offscreen GLES context."""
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
root=pathlib.Path(sys.argv[1]); r=json.loads((root/'report.json').read_text()); shaders={}; results=[]
for rec in r['records']:
    key=rec['file'];
    if key in shaders: continue
    sh=create(0x8B31 if rec['stage']=='vert' else 0x8B30); raw=(root/'source'/key).read_bytes(); s=S(raw); source(sh,1,C.byref(s),None); compile_(sh); ok=I(); status(sh,0x8B81,C.byref(ok)); buf=C.create_string_buffer(32768); log(sh,len(buf),None,buf); shaders[key]=(sh,bool(ok.value)); results.append({'file':key,'compiled':bool(ok.value),'log':buf.value.decode(errors='replace')})
pairs=[]
for i in range(0,len(r['records']),2):
    v,f=[shaders[x['file']] for x in r['records'][i:i+2]]; ok=I(); buf=C.create_string_buffer(32768)
    if v[1] and f[1]:
        p=cp(); attach(p,v[0]); attach(p,f[0]); link(p); ps(p,0x8B82,C.byref(ok)); pl(p,len(buf),None,buf); dp(p)
    pairs.append({'pair':i//2,'linked':bool(ok.value),'log':buf.value.decode(errors='replace')})
for sh,_ in shaders.values(): delete(sh)
result={'driver':getstr(0x1F01).decode(),'version':getstr(0x1F02).decode(),'compiled':sum(x['compiled'] for x in results),'unique_shaders':len(results),'linked':sum(x['linked'] for x in pairs),'pairs':len(pairs),'shaders':results,'programs':pairs}; (root/'egl-report.json').write_text(json.dumps(result,indent=2)+'\n'); print({k:v for k,v in result.items() if k not in ('shaders','programs')}); sys.exit(0 if result['linked']==len(pairs) else 1)
