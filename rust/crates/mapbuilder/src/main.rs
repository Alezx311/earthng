//! EarthNG Map Builder: pack building steps, one subcommand each.

use std::path::PathBuf;

use anyhow::Result;
use clap::{Parser, Subcommand};

/// The system heap of Windows serialised the cut's threads: writing Ukraine's 35 057 tiles kept
/// 16 threads at 7-10 % each (1.3 cores, ~3 MB/s) while each grew its tile's buffers, 23 minutes
/// of a 25-minute cut. mimalloc keeps a heap per thread.
#[global_allocator]
static GLOBAL: mimalloc::MiMalloc = mimalloc::MiMalloc;

#[derive(Parser)]
#[command(name = "earthng-mapbuilder", version, about = "EarthNG Map Builder")]
struct Cli {
    /// worker threads (default: all cores)
    #[arg(long, global = true)]
    threads: Option<usize>,
    #[command(subcommand)]
    command: Command,
}

#[derive(Subcommand)]
enum Command {
    /// Cut an .osm.pbf into the static tile archive (earthng/osm_tiles.py's format)
    Cut {
        pbf: PathBuf,
        /// new directory
        #[arg(long)]
        out: PathBuf,
        /// the region to cut (west south east north): every tile whose cell overlaps it.
        /// Default: the header's box
        #[arg(long, num_args = 4, allow_negative_numbers = true, value_names = ["W", "S", "E", "N"])]
        region: Option<Vec<f64>>,
    },
    /// Routing graphs of every region of a pack ZIP (earthng/build_routing.py's files):
    /// <out>/<region>.bin, one JSON line per region on stdout
    Routing {
        pack: PathBuf,
        #[arg(long)]
        out: PathBuf,
        /// only these region ids
        #[arg(long)]
        region: Vec<String>,
    },
    /// Far-view rasters of every region of a pack ZIP (pack::far, earthng-far-v1) and their colour
    /// maps (pack::far_tex): <out>/<region>.bin and .dds, one JSON line per region on stdout
    Far {
        pack: PathBuf,
        #[arg(long)]
        out: PathBuf,
        /// only these region ids
        #[arg(long)]
        region: Vec<String>,
        /// raster step, m (a whole fraction of the cell)
        #[arg(long, default_value_t = 200.0)]
        step: f64,
        /// colour map texel, m (a whole fraction of the step); 0 writes no colour map
        #[arg(long, default_value_t = 25.0)]
        tex_step: f64,
        /// the colour map's largest side, texels: the game takes power-of-two sizes only, so the
        /// map is resampled to the nearest one up to this (the roughness map to half of it)
        #[arg(long, default_value_t = 4096)]
        tex_max: usize,
        /// subsamples a colour texel side (5.12: 2; 4 was a third of a country's build for a map
        /// resampled to the game's 4096 anyway)
        #[arg(long, default_value_t = 2)]
        subsamples: usize,
        /// also write <region>.ppm, the colour map as a picture
        #[arg(long)]
        preview: bool,
    },
    /// Settlement nodes and main roads of a PBF for earthng/build_map.py: places as JSON lines
    /// [lat, lon, [[k, v], ...]], roads as (u8 rank, u32 n, n x (lon, lat) f64)
    MapSource {
        pbf: PathBuf,
        #[arg(long)]
        places: PathBuf,
        #[arg(long)]
        roads: PathBuf,
    },
    /// Compile cells as earthng/build_country.compile_cell (task JSON from native_tool.compile_cells):
    /// per cell i64 i, i64 j, u8 status (0 payload, 2 left to Python), u32 roads, u32 n, n bytes
    Compile {
        task: PathBuf,
        #[arg(long)]
        out: PathBuf,
    },
    /// Build one raw OSM tile's scene as fast_sources.Store.build_scene and write_scene do. Input on
    /// stdin from native_tool.build_scene: u32 length + task JSON, then osmium's areas. Prints
    /// "ok <records>" or "python <reason>" (the tile left to Python, nothing written)
    Scene {
        #[arg(long)]
        out: PathBuf,
    },
    /// Scenes and cell compiles one after another in one process (native_tool's export workers):
    /// the start-up, GEOS, PROJ and its transform once, not per tile and per block. Requests on
    /// stdin: u32 length + header JSON {"op": "scene" | "compile", "out": path}, u32 length +
    /// payload (the scene command's stdin; the compile task JSON). Each answered on stdout with
    /// u32 length + JSON {"said": ...} (what the command would print) or {"error": ...}
    Serve,
    /// Read the ways of raw OSM tiles as fast_sources.read_ways (task JSON on stdin from
    /// native_tool.read_ways: {"files", "drivable", "foot"}); prints "ok <ways>" or "python <reason>"
    Ways {
        #[arg(long)]
        out: PathBuf,
    },
    /// Encode cells dumped as JSON lines ({"origin": [x, y], "cell": {...}}) into hex lines
    /// (a check against earthng/country_format.py)
    #[command(hide = true)]
    EncodeCells { input: PathBuf, output: PathBuf },
}

fn main() -> Result<()> {
    let cli = Cli::parse();
    if let Some(n) = cli.threads {
        rayon::ThreadPoolBuilder::new().num_threads(n).build_global()?;
    }
    let emit = |line: String| println!("{line}");
    match cli.command {
        Command::Cut { pbf, out, region } => {
            let region = region.map(|b| [b[0], b[1], b[2], b[3]]);
            osm::cut::cut(&pbf, &out, region, &emit)?;
        }
        Command::MapSource { pbf, places, roads } => {
            let found = osm::mapsrc::extract(&pbf, &|line| eprintln!("{line}"))?;
            osm::mapsrc::write(&found, &places, &roads)?;
            println!("{}", serde_json::json!({"places": found.places.len(), "roads": found.roads.len(), "skipped": found.skipped}));
        }
        Command::Compile { task, out } => {
            let said = compile_task(&std::fs::read(&task)?, &out)?;
            eprintln!("{said}");
        }
        Command::Scene { out } => println!("{}", scene(std::io::stdin().lock(), &out)?),
        Command::Serve => serve()?,
        Command::Ways { out } => ways(&out)?,
        Command::EncodeCells { input, output } => encode_cells(&input, &output)?,
        Command::Routing { pack, out, region } => routing(&pack, &out, &region)?,
        Command::Far { pack, out, region, step, tex_step, tex_max, subsamples, preview } =>
            far(&pack, &out, &region, step, tex_step, tex_max, subsamples, preview)?,
    }
    Ok(())
}

fn ways(out: &std::path::Path) -> Result<()> {
    use rayon::prelude::*;
    #[derive(serde::Deserialize)]
    struct Task {
        files: Vec<PathBuf>,
        drivable: Vec<String>,
        foot: Vec<String>,
        #[serde(default)]
        sides: bool,
    }
    let task: Task = serde_json::from_reader(std::io::stdin().lock())?;
    let rules = osm::ways::Rules { drivable: task.drivable, foot: task.foot, sides: task.sides };
    let read: Result<Vec<_>> = task.files.par_iter().map(|f| osm::ways::read(f, &rules)).collect();
    match read {
        Ok(tiles) => println!("ok {}", osm::ways::write(&tiles, out)?),
        Err(e) => println!("python {e:#}"),
    }
    Ok(())
}

/// The scene command: "ok <records>" with the scene written to out, or "python <reason>".
fn scene(input: impl std::io::Read, out: &std::path::Path) -> Result<String> {
    let t = std::time::Instant::now();
    let (task, areas) = cells::scenebuild::read_input(input)?;
    Ok(match cells::scenebuild::build(&task, areas)? {
        cells::scenebuild::Outcome::Done(data, n) => {
            std::fs::write(out, data)?;
            if std::env::var_os("EARTHNG_SCENE_PROFILE").is_some() {
                eprintln!("scene: {n} records in {:.3} s", t.elapsed().as_secs_f64());
            }
            format!("ok {n}")
        }
        cells::scenebuild::Outcome::Python(why) => format!("python {why}"),
    })
}

fn serve() -> Result<()> {
    use anyhow::Context;
    use std::io::{Read, Write};
    #[derive(serde::Deserialize)]
    struct Header {
        op: String,
        out: PathBuf,
    }
    let (mut input, mut output) = (std::io::stdin().lock(), std::io::stdout().lock());
    let frame = |input: &mut std::io::StdinLock| -> Result<Option<Vec<u8>>> {
        let mut n = [0u8; 4];
        match input.read_exact(&mut n) {
            Ok(()) => {}
            Err(e) if e.kind() == std::io::ErrorKind::UnexpectedEof => return Ok(None),
            Err(e) => return Err(e.into()),
        }
        let mut data = vec![0u8; u32::from_le_bytes(n) as usize];
        input.read_exact(&mut data)?;
        Ok(Some(data))
    };
    while let Some(header) = frame(&mut input)? {
        let payload = frame(&mut input)?.context("a request without its payload")?;
        let answer = serde_json::from_slice::<Header>(&header).map_err(anyhow::Error::from).and_then(|h| match h.op.as_str() {
            "scene" => scene(std::io::Cursor::new(payload), &h.out),
            "compile" => compile_task(&payload, &h.out),
            other => Err(anyhow::anyhow!("unknown op {other}")),
        });
        let reply = match answer {
            Ok(said) => serde_json::json!({"said": said}),
            Err(e) => serde_json::json!({"error": format!("{e:#}")}),
        };
        let data = serde_json::to_vec(&reply)?;
        output.write_all(&(data.len() as u32).to_le_bytes())?;
        output.write_all(&data)?;
        output.flush()?;
    }
    Ok(())
}

fn encode_cells(input: &std::path::Path, output: &std::path::Path) -> Result<()> {
    use std::io::{BufRead, Write};
    #[derive(serde::Deserialize)]
    struct Item {
        origin: [f64; 2],
        cell: pack::format::Cell,
    }
    let mut out = std::io::BufWriter::new(std::fs::File::create(output)?);
    let t = std::time::Instant::now();
    let (mut n, mut bytes) = (0, 0);
    for line in std::io::BufReader::new(std::fs::File::open(input)?).lines() {
        let item: Item = serde_json::from_str(&line?)?;
        let data = pack::format::encode_cell(&item.cell, item.origin)?;
        n += 1;
        bytes += data.len();
        for b in &data {
            write!(out, "{b:02x}")?;
        }
        writeln!(out)?;
    }
    println!("{n} cells, {bytes} bytes in {:.3} s", t.elapsed().as_secs_f64());
    Ok(())
}

/// "<bi>_<bj>.bin" at the end of a block member's name.
fn block_of(name: &str) -> Option<(i64, i64)> {
    let file = name.rsplit('/').next()?.strip_suffix(".bin")?;
    let (a, b) = file.split_once('_')?;
    // build_routing.BLOCK_NAME: -?\d+ each
    let ok = |t: &str| {
        let digits = t.strip_prefix('-').unwrap_or(t);
        !digits.is_empty() && digits.bytes().all(|c| c.is_ascii_digit())
    };
    if !ok(a) || !ok(b) {
        return None;
    }
    Some((a.parse().ok()?, b.parse().ok()?))
}

/// A pack ZIP mapped into memory with its central directory read once. `ZipArchive::new` costs
/// ~0.4 s of CPU on a whole-country pack (Ukraine: 19 238 members, 4 GB), and routing used to
/// open the pack again for each of its 16 667 blocks: 6700 CPU-s, the 19 min after the cells.
/// A clone shares the parsed directory, so every thread reads its own member for free.
struct Pack {
    map: memmap2::Mmap,
}

type PackArchive<'a> = zip::ZipArchive<std::io::Cursor<&'a [u8]>>;

impl Pack {
    fn open(path: &std::path::Path) -> Result<Pack> {
        use anyhow::Context;
        let file = std::fs::File::open(path).with_context(|| format!("open {}", path.display()))?;
        // SAFETY: the pack is a finished archive nobody writes while this process reads it
        // (the Python side appends to it only after the subprocess has exited)
        let map = unsafe { memmap2::Mmap::map(&file) }.with_context(|| format!("map {}", path.display()))?;
        Ok(Pack { map })
    }

    fn archive(&self) -> Result<PackArchive<'_>> {
        Ok(zip::ZipArchive::new(std::io::Cursor::new(&self.map[..]))?)
    }
}

fn member(archive: &PackArchive, name: &str) -> Result<Vec<u8>> {
    use std::io::Read;
    let mut archive = archive.clone();
    let mut entry = archive.by_name(name)?;
    let mut data = Vec::with_capacity(entry.size() as usize);
    entry.read_to_end(&mut data)?;
    Ok(data)
}

fn routing(pack: &std::path::Path, out: &std::path::Path, only: &[String]) -> Result<()> {
    use rayon::prelude::*;
    let mapped = Pack::open(pack)?;
    let archive = mapped.archive()?;
    // central directory order, as Python's namelist(): the roads keep the order Python reads them
    let names: Vec<String> = (0..archive.len()).filter_map(|k| archive.name_for_index(k).map(str::to_string)).collect();
    let mut regions = Vec::new();
    for name in &names {
        if let Some(rest) = name.strip_prefix("earthng/countries/")
            && let Some(prefix_end) = rest.find("/regions/")
        {
            let tail = &rest[prefix_end + "/regions/".len()..];
            if let Some(region) = tail.strip_suffix("/manifest.json")
                && !region.is_empty() && !region.contains('/')
                && !rest[..prefix_end].contains('/')
            {
                let prefix = name[..name.len() - "manifest.json".len()].to_string();
                if only.is_empty() || only.iter().any(|r| r == region) {
                    regions.push((region.to_string(), prefix));
                }
            }
        }
    }
    regions.sort();
    std::fs::create_dir_all(out)?;
    let read = |name: &str| member(&archive, name);
    let results: Vec<Result<String>> = regions
        .par_iter()
        .map(|(region, prefix)| -> Result<String> {
            let t = std::time::Instant::now();
            let manifest: serde_json::Value = serde_json::from_slice(&read(&format!("{prefix}manifest.json"))?)?;
            let cell = manifest.get("cellSize").and_then(|v| v.as_f64()).unwrap_or(1000.0);
            let block = manifest.get("blockCells").and_then(|v| v.as_i64()).unwrap_or(pack::format::BLOCK);
            let blocks: Vec<(&String, (i64, i64))> = names
                .iter()
                .filter(|n| n.starts_with(&format!("{prefix}blocks/")))
                .filter_map(|n| block_of(n).map(|b| (n, b)))
                .collect();
            let decoded: Vec<Result<Vec<pack::format::DecodedRoad>>> = blocks
                .par_iter()
                .map(|(name, (bi, bj))| -> Result<Vec<pack::format::DecodedRoad>> {
                    let data = read(name)?;
                    let mut roads = Vec::new();
                    for (slot, start, end) in pack::format::decode_block(&data)? {
                        let (i, j) = (bi * block + slot as i64 % block, bj * block + slot as i64 / block);
                        roads.extend(pack::format::decode_roads(&data, [i as f64 * cell, j as f64 * cell], start, end)?);
                    }
                    Ok(roads)
                })
                .collect();
            let mut all = Vec::new();
            for d in decoded {
                all.push(d?);
            }
            let g = pack::routing::graph(all.iter().flatten())?;
            let data = pack::routing::encode(&g)?;
            std::fs::write(out.join(format!("{region}.bin")), &data)?;
            Ok(serde_json::json!({"region": region, "nodes": g.nodes.len(), "edges": g.edges.len(),
                                  "bytes": data.len(), "seconds": (t.elapsed().as_secs_f64() * 10.0).round() / 10.0})
                .to_string())
        })
        .collect();
    for r in results {
        println!("{}", r?);
    }
    Ok(())
}

/// The compile command: cells written to out; returns its summary line.
fn compile_task(task: &[u8], out: &std::path::Path) -> Result<String> {
    use std::io::Write;
    #[derive(serde::Deserialize)]
    struct Task {
        geos: PathBuf,
        #[serde(flatten)]
        config: cells::compile::Config,
        cells: Vec<cells::compile::CellTask>,
    }
    let task: Task = serde_json::from_slice(task)?;
    cells::geos::load(&task.geos)?;
    let t = std::time::Instant::now();
    let outcomes = cells::compile::run(task.config, &task.cells)?;
    let mut file = std::io::BufWriter::new(std::fs::File::create(out)?);
    let mut left = 0;
    for (cell, outcome) in task.cells.iter().zip(&outcomes) {
        let (status, roads, body): (u8, usize, &[u8]) = match outcome {
            cells::compile::Outcome::Done { payload, roads } => (0, *roads, payload),
            cells::compile::Outcome::Python(reason) => {
                left += 1;
                (2, 0, reason.as_bytes())
            }
        };
        file.write_all(&cell.i.to_le_bytes())?;
        file.write_all(&cell.j.to_le_bytes())?;
        file.write_all(&[status])?;
        file.write_all(&(roads as u32).to_le_bytes())?;
        file.write_all(&(body.len() as u32).to_le_bytes())?;
        file.write_all(body)?;
    }
    file.flush()?;
    Ok(format!("cells: {} compiled, {} left to Python ({:.2} s)", outcomes.len() - left, left, t.elapsed().as_secs_f64()))
}

/// The regions of a pack ZIP: (id, "earthng/countries/<c>/regions/<id>/"), sorted, and every entry name.
fn pack_regions<R: std::io::Read + std::io::Seek>(archive: &zip::ZipArchive<R>, only: &[String]) -> (Vec<(String, String)>, Vec<String>) {
    let names: Vec<String> = (0..archive.len()).filter_map(|k| archive.name_for_index(k).map(str::to_string)).collect();
    let mut regions = Vec::new();
    for name in &names {
        if let Some(rest) = name.strip_prefix("earthng/countries/")
            && let Some(prefix_end) = rest.find("/regions/")
        {
            let tail = &rest[prefix_end + "/regions/".len()..];
            if let Some(region) = tail.strip_suffix("/manifest.json")
                && !region.is_empty() && !region.contains('/')
                && !rest[..prefix_end].contains('/')
            {
                let prefix = name[..name.len() - "manifest.json".len()].to_string();
                if only.is_empty() || only.iter().any(|r| r == region) {
                    regions.push((region.to_string(), prefix));
                }
            }
        }
    }
    regions.sort();
    (regions, names)
}

/// Regions whose far view is built at once. A region's blocks decode on every core, but its
/// colour map is assembled, resampled and compressed on one thread (~70 % of its 12-30 s), so
/// Ukraine's 101 regions took 31 min one after another. Each region in flight holds ~1 GB.
fn far_regions_at_once(regions: usize) -> usize {
    let cores = std::thread::available_parallelism().map(|n| n.get()).unwrap_or(4);
    (cores / 4).clamp(1, 4).min(regions.max(1))
}

#[allow(clippy::too_many_arguments)]
fn far_region(archive: &PackArchive, names: &[String], region: &str, prefix: &str, out: &std::path::Path, step: f64,
              tex_step: f64, tex_max: usize, subsamples: usize, preview: bool) -> Result<serde_json::Value> {
    use anyhow::Context;
    use rayon::prelude::*;
    let t = std::time::Instant::now();
    let manifest: serde_json::Value = serde_json::from_slice(&member(archive, &format!("{prefix}manifest.json"))?)?;
    let cell = manifest.get("cellSize").and_then(|v| v.as_f64()).unwrap_or(1000.0);
    let block = manifest.get("blockCells").and_then(|v| v.as_i64()).unwrap_or(pack::format::BLOCK);
    let sea = manifest.get("seaLevel").and_then(|v| v.as_f64());
    if (cell / step).fract().abs() > 1e-9 {
        anyhow::bail!("step {step} does not divide the cell {cell}");
    }
    if tex_step > 0.0 && (step / tex_step).fract().abs() > 1e-9 {
        anyhow::bail!("texel {tex_step} does not divide the step {step}");
    }
    // patterns of the colour map hash projected coordinates: the frame origin plus local metres
    let origin = manifest
        .pointer("/frame/origin")
        .and_then(|v| v.as_array())
        .map(|a| [a.first().and_then(|v| v.as_f64()).unwrap_or(0.0), a.get(1).and_then(|v| v.as_f64()).unwrap_or(0.0)])
        .unwrap_or([0.0, 0.0]);
    let blocks_prefix = format!("{prefix}blocks/");
    let blocks: Vec<(&String, (i64, i64))> = names
        .iter()
        .filter(|n| n.starts_with(&blocks_prefix))
        .filter_map(|n| block_of(n).map(|b| (n, b)))
        .collect();
    type Cells = Vec<(i64, i64, pack::far::CellRaster, Option<pack::far_tex::CellTex>)>;
    let rasters: Vec<Result<Cells>> = blocks
        .par_iter()
        .map(|(name, (bi, bj))| -> Result<Cells> {
            let data = member(archive, name)?;
            let mut cells = Vec::new();
            for (slot, start, end) in pack::format::decode_block(&data)? {
                let (i, j) = (bi * block + slot as i64 % block, bj * block + slot as i64 / block);
                let c = pack::far::decode_far(&data, [i as f64 * cell, j as f64 * cell], start, end)
                    .with_context(|| format!("{name} cell {i}_{j}"))?;
                let tex = (tex_step > 0.0).then(|| pack::far_tex::albedo_with(&c, i, j, cell, tex_step, sea, origin, subsamples));
                cells.push((i, j, pack::far::rasterize(&c, i, j, cell, step, sea), tex));
            }
            Ok(cells)
        })
        .collect();
    let mut all = Vec::new();
    let mut texels = Vec::new();
    for r in rasters {
        for (i, j, raster, tex) in r? {
            all.push((i, j, raster));
            if let Some(t) = tex {
                texels.push((i, j, t));
            }
        }
    }
    let mut tex_bytes = 0;
    if !texels.is_empty() {
        use pack::far_tex::{pow2, resample};
        let (w, h, img, rough) = pack::far_tex::assemble(&texels);
        drop(texels);
        // the game loads a compressed texture only at power-of-two sizes; the roughness (water
        // or not) needs less detail than the colour
        let (cw, ch) = (pow2(w, tex_max), pow2(h, tex_max));
        let img = resample(w, h, &img, cw, ch);
        let (rw, rh) = (pow2(w, tex_max / 2), pow2(h, tex_max / 2));
        let rough: Vec<[f32; 1]> = rough.iter().map(|&v| [v]).collect();
        let rough: Vec<f32> = resample(w, h, &rough, rw, rh).iter().map(|v| v[0]).collect();
        let dds = pack::far_tex::dds(cw, ch, &img);
        tex_bytes = dds.len();
        // the game's naming: .color is sRGB, .data linear
        std::fs::write(out.join(format!("{region}.color.dds")), &dds)?;
        std::fs::write(out.join(format!("{region}_r.data.dds")), pack::far_tex::dds_data(rw, rh, &rough))?;
        if preview {
            std::fs::write(out.join(format!("{region}.ppm")), pack::far_tex::ppm(cw, ch, &img))?;
        }
    }
    let landmarks: usize = all.iter().map(|c| c.2.landmarks.len()).sum();
    let data = pack::far::encode(&all, step, sea.unwrap_or(f64::NAN));
    std::fs::write(out.join(format!("{region}.bin")), &data)?;
    Ok(serde_json::json!({"region": region, "cells": all.len(), "landmarks": landmarks,
                          "bytes": data.len(), "texture": tex_bytes,
                          "seconds": (t.elapsed().as_secs_f64() * 10.0).round() / 10.0}))
}

#[allow(clippy::too_many_arguments)]
fn far(pack: &std::path::Path, out: &std::path::Path, only: &[String], step: f64, tex_step: f64, tex_max: usize, subsamples: usize,
       preview: bool) -> Result<()> {
    use std::io::Write;
    use std::sync::atomic::{AtomicBool, AtomicUsize, Ordering};
    let mapped = Pack::open(pack)?;
    let archive = mapped.archive()?;
    let (regions, names) = pack_regions(&archive, only);
    std::fs::create_dir_all(out)?;
    // a line per region as it finishes (native_tool.far sorts them): the regions run side by side
    let next = AtomicUsize::new(0);
    let failed = AtomicBool::new(false);
    let first_error: std::sync::Mutex<Option<anyhow::Error>> = std::sync::Mutex::new(None);
    std::thread::scope(|scope| {
        for _ in 0..far_regions_at_once(regions.len()) {
            scope.spawn(|| {
                while !failed.load(Ordering::Relaxed) {
                    let k = next.fetch_add(1, Ordering::Relaxed);
                    let Some((region, prefix)) = regions.get(k) else { break };
                    match far_region(&archive, &names, region, prefix, out, step, tex_step, tex_max, subsamples, preview) {
                        Ok(line) => {
                            let mut stdout = std::io::stdout().lock();
                            let _ = writeln!(stdout, "{line}");
                            let _ = stdout.flush();
                        }
                        Err(e) => {
                            failed.store(true, Ordering::Relaxed);
                            first_error.lock().expect("far error slot").get_or_insert(e.context(format!("far {region}")));
                        }
                    }
                }
            });
        }
    });
    match first_error.into_inner().expect("far error slot") {
        Some(e) => Err(e),
        None => Ok(()),
    }
}
