# Sodium GL 3.0.0 — RenderChunk R4 / Actor A2
Target: Minecraft 26.70, Android ESSL 310. Input: the tested R3/A1 pack.
This revision reconstructs specialized BGFX .sc and varying.def.sc files per pass/variant from the user's R3/A1 material payloads and semantic metadata. The files are Android/GLSL-oriented, not the original Mojang multi-platform macro source. No original game assets are committed to the public repository.

## Build
    python -m pip install lazurite==0.13.0
    curl -fL https://github.com/devendrn/newb-shader/releases/download/dev/shaderc-linux-x64 -o shaderc
    chmod +x shaderc
    python tools/renderer_r4.py path/to/R3_A1.mcpack ./shaderc out
    python tools/validate_renderer_r3.py out

For the local tools ZIP use the filenames without tools/. Shaderc SHA-256 is pinned in the generator; version 1.18.121. The generator writes out/bgfx/Material/Pass/Variant/vert.sc, frag.sc, varying.def.sc, and cached compiler binaries alongside the generated source. It compiles all 800 stage entries using 214 unique source/metadata invocations, confirms compiler-emitted main body spelling, then copies the emitted ESSL into the original RenderDragon BGFX v5 envelopes. The compiler-generated metadata is audited, not used to replace the engine's original uniform table/hash. This preserves the exact material metadata on byte-for-byte restoration of original payloads. The generated pack is deterministic.

## Changes
- RenderChunk: explicit mediump lightmap RGB and color multiplication; position/UV/alpha and actual lightmap remain. No Fancy or graphics mode flag found in this material (only Dithering, Instancing, Seasons).
- RenderChunk and Actor: instanced affine transformation via three dot products; Actor skeletal transforms use two matrix-vector operations instead of building a matrix product. Mathematically equivalent, but float rounding can vary.
- Actor: Fancy=On color-pass directional lighting approximation removes two quadratic cross-axis contributions. Lighting changes are intentional. Fancy=Off is preserved except for geometry optimizations. Fancy flag mapping to the UI's graphics mode has not been observed directly in-game.
- Do not fake a texture-free light model, remove light sources, or disable smooth lighting interpolation without a real engine control. Reduced precision preserves real lightmap sources, and may not result in faster GPU code.
- Entity and shadow resources unchanged. Need the exact 26.70 ShadowOverlay and ShadowVolume material files, or an actual engine-confirmed entity-shadow setting. Old shadows.material tricks are not supported in RenderDragon.

## Validation
Original and candidate: RenderChunk 40/40, Actor 360/360 linked on Mesa GLES 3.2 llvmpipe, active uniform/attribute names/types/array sizes identical across every pair. All candidate shaderc-compiled stage payloads passed compilation. No Redmi A3x is attached; in-game visual stability, actual shader loading, and FPS remain to be tested. Manifest revision 3.0.10.
