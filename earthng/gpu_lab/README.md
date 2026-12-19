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

## Where it stopped (19 December 2026)
Stopped at the owner's request; nothing of it is in main.

- **Box:** Vast.ai RTX 5880 Ada 48 GB via the ssh9.vast.ai proxy; an NVIDIA image with torch 2.14 and
  CUDA/nvcc 13.4 (run.sh uses that torch: no second torch, no CUDA mismatch); **disk only 32 GB**.
- **Done:** SDXL base 1.0 made the 8 object pictures and 4 swatches, about 5.2 s each at 1024 px, 10.4 GB
  of GPU memory, 12 s to load. Objects look usable as 3D inputs; the facade swatch is not (it drew a whole
  building). Contact sheets and timings are in docs/gpu_lab/ on this branch (the raw pictures stayed on the box).
- **TRELLIS.2:** its CUDA libraries built (20 minutes, once per box), but the model loads Meta's DINOv3
  encoder, which Hugging Face serves only with a token from an account that accepted its licence.
- **Hunyuan3D-2.1:** the first try broke on its pinned numpy under Python 3.12; the second try (requirements
  one by one, the image's numpy) was stopped while installing.
- **GPU use:** first box (32 GB disk, CUDA 13.4, wrong torch) 0.4 h rented with no GPU work; second box
  0.42 h on the first run with 0.018 h of GPU work, then the Hunyuan retry until it was stopped.

## To carry on
1. A box with **150 GB of disk** (both 3D models with their weights do not fit in 32 GB), same kind of
   image (torch matching nvcc), 40 GB or more of GPU memory.
2. For TRELLIS.2 and FLUX.1-schnell: the owner accepts the DINOv3 and FLUX.1-schnell licences on Hugging
   Face and adds the repository secret **HF_TOKEN** (start.sh passes it to the box over stdin).
3. Update VAST_HOST and VAST_PORT, then push a change under earthng/gpu_lab (not a .md file) to start;
   set STOP in vast-peek.yml to '0' to only look, '1' to stop the experiment.
