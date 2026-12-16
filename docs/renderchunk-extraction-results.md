# RenderChunk baseline: measured results

The supplied project ZIP contains a format-26 RenderChunk (171298 bytes), with readable, length-prefixed ESSL 310 payloads. The exact Minecraft build of this input remains unverified.

Local results: SHA-256 6c4a79fb4dab2c39c69464c3524bd45929ec8fa836482a3d4171086db59396c3 before and after reconstruction; 40 vertex and 40 fragment occurrences, 20 unique sources. Offscreen OpenGL ES 3.2 Mesa 25.0.7-2, llvmpipe LLVM 19.1.7: 20/20 unique shaders compiled and 40/40 adjacent vertex/fragment pairs linked. No rendering benchmark, no Android runtime test, no BGFX shaderc recompile. Pairing is inferred from alternating payload order, not a full variant-table parser.

Run `python tools/renderchunk_extract.py /path/to/reference.zip out` or supply the original material directly. The script is intentionally restricted to this exact hash. All source and rebuilt binary outputs must remain local unless redistribution is authorized.

Next: map the full variant metadata and confirm input provenance before isolated optimization. Do not interpret successful host driver compilation as game compatibility.