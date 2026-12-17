# Sodium GL 3.0.0 — RenderChunk R3 / Actor A1
Target: Android GLES, ESSL 310; the supplied 26.70 material format 26 iteration 2.
Inputs: exact R2 pack and the original project ZIP supplied by its owner.
Outputs: a combined resource pack, per-variant editable sources, deduplicated ESSL sources and original/candidate audit records.
No Minecraft shader assets are checked into the public source repository.
    
    python -m pip install lazurite==0.13.0
    python tools/renderer_r3.py path/to/R2.mcpack "path/to/Sodium GL 3.0.zip" out
    python tools/validate_renderer_r3.py out
    
For a local tools download, omit the tools/ prefix. To rebuild from edited sources, use an independent output folder and --edited-source out. The generator checks the two exact SHA-256 inputs and refuses unexpected layouts. All 400 variants are reconstructed from source payloads while preserving the BGFX v5 container metadata. No BGFX .sc restoration or Shaderc compilation was performed.

## Changes
- RenderChunk: fold the UV bit shift into the scaling constant (all 65,536 encoded scalar values verified in float32); eliminate unused depth-varying calculations only where the paired fragment has no matching input; simplify safe read-only aliases, and route dither discard directly.
- Actor: specialize the two depth passes per linked fragment; simplify projection matrix copies, RGB swizzles, read-only aliases and emissive RGB calculation. AlphaTest evaluates its existing original alpha-rejection predicate before its pure dithering path; all 72 variants retain the original predicates and thresholds. Opaque and Transparent retain original color, masks, blend alpha, animation and lighting equations.
- Actor's two original depth fragments are constant and unchanged, including DepthOnlyAlphaTest. No alpha testing was invented for that pass.
- No Entity modification. Manifest version only incremented to 3.0.9; particle archives and other assets unchanged.

## Validation
- Roundtrip, interface declaration checks, metadata reconstruction and deterministic rebuild from editable sources.
- Local Mesa GLES 3.2 llvmpipe compilation/link: 40/40 RenderChunk and 360/360 Actor paired variants, original and candidate. Reflected active uniform/attribute names, types and array lengths match exactly for all 400 pairs (not uniform locations). This is not an Android test, visual equivalence proof, or performance measurement. Depth-varying elimination and local algebra may already be performed by a driver.
