# RenderChunk baseline — Android / Minecraft 26.70

Phase 0: lossless container round-trip, no shader optimizations. Input is the 171298-byte RenderChunk supplied in the original project ZIP, format 26; the exact game build is not independently verified. SHA-256: 6c4a79fb4dab2c39c69464c3524bd45929ec8fa836482a3d4171086db59396c3.

Local: install Python 3.12 and `pip install lazurite==0.12.0`, then run `python tools/renderchunk_roundtrip.py /path/to/RenderChunk.material.bin --output baseline`. Do not commit proprietary inputs or rebuilt binaries. CI: configure repository secret RENDERCHUNK_REFERENCE_URL with an authorized HTTPS download, then dispatch the workflow (GitHub requires workflow_dispatch definition on the default branch). Pushes on development/renderer only check installation and Python syntax. Reports are not runtime evidence.

Phase 1: inspect passes, variant flags, uniforms, buffers, vertex inputs and ESSL platforms using Lazurite info/unpack; select a single compatible pass. Current Android binaries do not generally expose restorable GLSL. Use older restored code as a reference only, respecting its license; adapt to the exact current contract and compile using a compatible shaderc. Preserve untouched variants. No full source reconstruction is claimed.

Phase 2: compare Vanilla and rebuilt material on the same device, same world, same settings, same camera route; record frame times (median and p95), visual regressions and loading errors. Optimize only after baseline passes.

References: https://veka0.github.io/lazurite/guide/ ; https://veka0.github.io/lazurite/supported_versions/ ; https://github.com/devendrn/newb-x-mcbe
