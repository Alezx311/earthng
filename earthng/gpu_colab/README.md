# Colab GPU for the home PC

Google Colab (the owner's Google AI plan) takes GPU work off the home PC: Blender renders on the GPU,
torch jobs, batches of 3D. The link is a folder in Google Drive, `My Drive/EarthNG GPU`:

- the PC puts a job in `inbox/` (`submit.py`, through Google Drive for desktop);
- the notebook `EarthNG_GPU_Colab.ipynb` runs `colab_worker.py`, which takes it, runs it on the GPU
  and puts the result in `done/` (or `failed/` with the reason);
- `workers/<name>.json` is the worker's heartbeat (GPU, state, current job), refreshed every minute.

Why a Drive folder and not a tunnel or SSH: nothing opens on the PC or in Colab, there is no key to
keep, and Colab's FAQ forbids connecting runtimes to remote proxies. The price is Drive sync time
(seconds to a couple of minutes per job each way), so it suits batches, not one frame at a time.
A job can also be put in `inbox/` from a phone or by Claude through the Drive connector while the PC
is off; the result waits in `done/`.

## On Colab
Open the notebook from Drive, Runtime → Change runtime type → L4 GPU, Run all, allow Drive.
The runtime lives while the tab is open (Pro has no background execution); an interrupted job goes
back to `inbox/`.

## On the PC
    python earthng/gpu_colab/submit.py probe --wait
    python earthng/gpu_colab/submit.py blender --blend scene.blend --script fit.py --wait -- --steps 200
    python earthng/gpu_colab/submit.py blender --blend scene.blend --frames 1..48 --wait
    python earthng/gpu_colab/submit.py python --script job.py --file data/ --pip trimesh --wait
    python earthng/gpu_colab/submit.py status

The Drive folder defaults to `G:/My Drive/EarthNG GPU`; set EARTHNG_GPU_DRIVE or `--drive` if Google
Drive for desktop shows it elsewhere. A script gets `--out <folder>` and its arguments; whatever it
writes there comes back. Blender jobs use the newest 4.5 LTS (`--blender` to change), Cycles on OptiX,
else CUDA; the download is kept in `cache/` for the next session.

## GPU memory (Colab, March 2026 prices from mccormickml.com)
| GPU | VRAM | compute units per hour |
| --- | --- | --- |
| T4 | 15 GB | 1.19 |
| L4 | 22.5 GB | 1.71 |
| A100 40 GB | 40 GB | 5.40 |
| A100 80 GB | 80 GB | 7.52 |

Google AI Pro includes 200 units a month (about 115 L4 hours or 37 A100 40 GB hours), per
magica.com's reading of Google's plan page; check the balance in Colab before long runs.

After changing colab_worker.py run `python earthng/gpu_colab/build_notebook.py` and upload the
notebook again. Tests: `earthng/tests/test_gpu_colab.py`.
