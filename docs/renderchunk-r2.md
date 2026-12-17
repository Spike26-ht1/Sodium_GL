# Sodium GL 3.0.0 — RenderChunk R2 (MCBE 26.70)
Target: Android, OpenGL ES / ESSL 310. Input: the R1 pack tested by the project owner.
The generator requires Python 3.12 and Lazurite 0.13.0. It verifies the input material SHA-256, binary roundtrip, five passes, 40 variants, 80 stage entries and metadata preservation. It emits editable sources per pass and flags and deduplicated sources for EGL validation, then packs their ESSL payloads in the existing BGFX v5 envelopes. The unmodified DepthOnlyOpaque fragment has only a constant output; it is rebuilt without unnecessary change.
    
    python -m pip install lazurite==0.13.0
    python reconstruct_renderchunk.py Sodium_GL_3.0.0_RenderChunk_R1.mcpack out
    python validate_egl.py out

To rebuild after editing the generated sources, use a distinct output directory:

    python reconstruct_renderchunk.py Sodium_GL_3.0.0_RenderChunk_R1.mcpack out2 --edited-source out/editable
    python validate_egl.py out2

Local tests: EGL Mesa llvmpipe GLES 3.2 compiled 20 unique shaders, linked 40 pairs; exhaustive CPU float32 comparison confirmed UV sign decoding equivalence for 65,536 packed component values. That is not a GPU benchmark or visual equivalence proof. Android driver and in-game material loading not verified. BGFX .sc source restoration and BGFX Shaderc compilation are not performed. The original game's sources and binaries are not included in the public generator repository; supply your authorized local input.
