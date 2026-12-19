# GPU lab: fast local models for static packs

The first experiment on a rented RTX 4090 (24 GB) answers one question: can local open models make
props and textures for a pack faster and cheaper than FAL, at a quality worth shipping?

## What runs (lab.json)
1. **probe**: GPU, disk, CUDA toolkit.
2. **flux**: FLUX.1-schnell (Apache 2.0) makes one reference picture per object (8 objects the
   procedural kit draws worst: bus shelter, kiosk, bench, dumpster, swing, sculpture, generator,
   ATM) and four texture swatches (panel facade, paving, asphalt, lawn).
3. **trellis**: TRELLIS.2-4B (MIT) turns each picture into a GLB with PBR textures, decimated to
   20k faces with 1K textures.
4. **hunyuan**: Hunyuan3D-2.1 does the same (shape, then PBR paint), for comparison.

## What is measured
- seconds per picture, per swatch and per model, and the one-off setup time;
- peak GPU memory (does it fit in 24 GB without offloading);
- faces and file size after decimation (what a pack can carry);
- the hours the GPU was busy against the hours it was rented;
- by eye, on contact sheets: reference | TRELLIS.2 | Hunyuan3D, next to the procedural pieces.

Cost per asset = rented hours x hourly price / assets, compared with FAL ($0.025 per flux/dev image,
$0.08 per Patina material).

## Licences to settle before anything ships in a paid pack
- TRELLIS.2: MIT, but it renders and bakes with nvdiffrast and nvdiffrec, whose NVIDIA source-code
  licence allows research and evaluation only. Fine for this experiment; for paid packs it needs a
  decision (a lawyer's read, or a pipeline without them).
- Hunyuan3D-2.1: Tencent community licence. Allowed in Ukraine; not in the EU, UK or South Korea,
  which matters if buyers there use the assets; a licence from Tencent above 1M monthly users.
- FLUX.1-schnell: Apache 2.0, no limits on use of the pictures.
