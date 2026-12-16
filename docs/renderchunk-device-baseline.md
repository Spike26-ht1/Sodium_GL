# RenderChunk 26.70 — baseline device test

The project owner confirms that the original Sodium GL 3.0 ZIP contains the Minecraft 26.70 materials.

Using the supplied Lazurite 0.12.0 wheel, the binary reader/writer was exercised on the unencrypted RenderChunk only. Missing pyjson5, myers, pcpp and pycryptodome dependencies prevented a full CLI installation; unused imports for JSON5, encryption and source restoration were removed in a temporary local copy. No parser or serializer logic was changed.

Results: format 26, 11 uniforms, 3 buffers, 5 passes (DepthOnlyOpaque, AlphaTest, DepthOnlyAlphaTest, Opaque, Transparent), 8 variants each. Each pass has Dithering, Instancing and Seasons flags (Off/On). All 80 shader occurrences target ESSL_310. Read/write output is byte-identical to input. Mesa GLES validation: 20/20 unique shaders compiled and 40/40 pairs linked. This does not establish Android runtime compatibility or BGFX source recompilation.

A local test MCPACK based on Alpha 6 includes renderer/materials/RenderChunk.material.bin; manifest version 3.0.6; all other original entries preserved. No proprietary binaries or extracted shader sources published. No optimizations yet.

Device test: Redmi A3x, Minecraft 26.70, Simple graphics, existing compatible material loader. Compare Alpha 6 versus baseline with identical settings and world; confirm loading via loader logs, visual equivalence and frame times. The material is identical to Vanilla so FPS gains are not expected. Only after loading is confirmed, introduce an isolated shader change.
