//! Atomic zarr v3 output writer — Task 7d.
//!
//! Consumes a [`crate::stream::RunOutputs`] and a
//! [`crate::api::ValidationConfig`] and writes one zarr v3 group to
//! `output_path`. The output structure (per the
//! [`SPEC-analysis-reader.md`] contract, simplified for the v1
//! kernel):
//!
//! ```text
//! <output_path>/
//!   zarr.json                              # group metadata
//!   lat/                                   # aux coordinate, shape (n_pixels,) float64
//!   lon/                                   # aux coordinate, shape (n_pixels,) float64
//!   gpi/                                   # aux coordinate, shape (n_pixels,) int64
//!   pairwise_<ci>_<metric>/                # scalar arrays, shape (n_pixels,)
//!   pairwise_<ci>_<metric>_ci/             # CI arrays, shape (n_pixels, 2) — only when bootstrap enabled
//!   tcol_<metric>/                         # vec3 arrays, shape (n_pixels, 3)
//!   tcol_<metric>_ci/                      # CI arrays, shape (n_pixels, 3, 2) — only when bootstrap enabled
//!   stability_<metric>/                     # scalar arrays, shape (n_pixels,) — no CI in v1
//!   .q4r/run.json                          # sidecar with RunSummary
//! ```
//!
//! The `lat` / `lon` / `gpi` arrays are copied from the reference
//! dataset so `analysis-reader` can attach them as auxiliary
//! coordinates without re-opening the input store
//! (SPEC-analysis-reader.md § Resolved Decisions OQ3 = A: "The
//! result zarr already carries `lat` and `lon` 1-D arrays of
//! length N_pixels; the reader attaches them as auxiliary
//! coords").
//!
//! For sparse-form references (`.q4r/land_mask.json` present), the
//! `gpi` array carries the full-grid `land_pixel_id` values rather
//! than the 0..N-1 sparse positions (ADR-0031 / SPEC-rust-core.md §
//! Sparse land-pixel form); `lat` / `lon` stay the per-sparse-pixel
//! coordinates of the same N entries. See [`write_aux_arrays`].
//!
//! CI arrays follow the "tuple for metrics with CI" convention
//! agreed at the Phase 2 checkpoint: each metric's output gains a
//! trailing length-2 axis `(lower, upper)` when bootstrap is
//! configured. The `(lower, upper)` tuple is indexed as `[..., 0] =
//! lower`, `[..., 1] = upper`. Stability CIs are not emitted in v1.
//!
//! # Atomicity (per SPEC-rust-core.md § Always: ... atomic output)
//!
//! The writer stages everything in `<output_path>.tmp-<run_id>/`,
//! then atomically renames the staged directory to `<output_path>/`
//! on success. A mid-write crash leaves no half-written output store;
//! the next run will treat `<output_path>/` as absent and overwrite
//! from scratch (the path is a fresh directory either way).
//!
//! # Chunking
//!
//! Each output array is a **single chunk** (chunk shape = full pixel
//! axis). This matches the result-buffer layout (one contiguous
//! `Vec<f64>` per metric) and means the writer issues exactly one
//! `store_chunk` call per array. Larger N_pixels would benefit from
//! chunking for downstream reader performance; that is a follow-up
//! optimisation, not a correctness requirement.

use std::path::{Path, PathBuf};
use std::sync::Arc;

use zarrs::array::{data_type, ArrayBuilder, FillValue};
use zarrs::filesystem::FilesystemStore;
use zarrs::group::{Group, GroupMetadata, GroupMetadataV3};
use zarrs::storage::WritableStorageTraits;

use crate::api::{MetricSpec, ValidationConfig};
use crate::dataset::schema::{PairwiseMetric, TcolMetric};
use crate::error::{CoreError, CoreResult};
use crate::stream::RunOutputs;

/// Write `outputs` to `output_path` (a zarr v3 group). On success,
/// returns the path to the freshly-written store; on error, the
/// staged temp directory is removed before returning.
///
/// # Atomicity
///
/// Output is staged to a sibling temp directory and atomically renamed
/// on success. See module docs.
pub fn write(
    output_path: &Path,
    outputs: &RunOutputs,
    config: &ValidationConfig,
) -> CoreResult<PathBuf> {
    if output_path.exists() {
        return Err(CoreError::OutputDir {
            path: output_path.to_path_buf(),
            source: std::io::Error::new(
                std::io::ErrorKind::AlreadyExists,
                "output path already exists; remove it or pick a different path",
            ),
        });
    }

    // Stage directory: sibling of `output_path`, suffixed with the
    // run id (cheap uniqueness; no cross-process coordination needed
    // because `api::run` is invoked serially from the binding).
    let stage_path = sibling_stage_path(output_path, &outputs.summary.run_id);
    if let Err(source) = std::fs::create_dir_all(&stage_path) {
        return Err(CoreError::OutputDir {
            path: stage_path,
            source,
        });
    }

    // Build a filesystem store on the stage directory.
    let store: Arc<dyn WritableStorageTraits> = Arc::new(
        FilesystemStore::new(&stage_path).map_err(|e| CoreError::ZarrWrite {
            path: stage_path.clone(),
            source: format!("create output filesystem store: {e}").into(),
        })?,
    );

    // Write the root group metadata (`zarr.json`). Without it the
    // result store is a bare directory of array nodes that
    // neither `zarr-python` nor `zarrs` can open as a group (both
    // require a root `zarr.json`); SPEC-rust-core.md § Success
    // Criteria 5 has the output store opened by
    // `analysis-reader`. Caught by the ref-tests schema
    // compatibility test (Task 15).
    let root_group = Group::new_with_metadata(
        store.clone(),
        "/",
        GroupMetadata::V3(GroupMetadataV3::default()),
    )
    .map_err(|e| CoreError::ZarrWrite {
        path: stage_path.clone(),
        source: format!("create root group metadata: {e}").into(),
    })?;
    root_group
        .store_metadata()
        .map_err(|e| CoreError::ZarrWrite {
            path: stage_path.clone(),
            source: format!("store root group metadata: {e}").into(),
        })?;

    // Write each requested metric family.
    let write_result: CoreResult<()> = (|| {
        write_aux_arrays(&store, outputs)?;
        write_pairwise_arrays(&store, outputs, config)?;
        write_pairwise_ci_arrays(&store, outputs, config)?;
        write_tcol_arrays(&store, outputs, config)?;
        write_tcol_ci_arrays(&store, outputs, config)?;
        write_stability_arrays(&store, outputs, config)?;
        write_run_sidecar(&stage_path, outputs)?;
        Ok(())
    })();

    if let Err(err) = write_result {
        // Best-effort cleanup of the stage directory on failure.
        let _ = std::fs::remove_dir_all(&stage_path);
        return Err(err);
    }

    // Atomic rename. On failure, clean up the stage.
    if let Err(source) = std::fs::rename(&stage_path, output_path) {
        let _ = std::fs::remove_dir_all(&stage_path);
        return Err(CoreError::OutputDir {
            path: output_path.to_path_buf(),
            source,
        });
    }

    Ok(output_path.to_path_buf())
}

/// Compute the stage directory path: `<output_path>.tmp-<run_id>/`.
fn sibling_stage_path(output_path: &Path, run_id: &str) -> PathBuf {
    let parent = output_path.parent().unwrap_or_else(|| Path::new("."));
    let file_name = output_path
        .file_name()
        .map(|s| s.to_string_lossy().into_owned())
        .unwrap_or_else(|| "output".to_string());
    parent.join(format!("{file_name}.tmp-{run_id}"))
}

// ---------------------------------------------------------------------------
// Auxiliary coordinate arrays (lat / lon / gpi)
// ---------------------------------------------------------------------------

/// Write the `lat` / `lon` / `gpi` auxiliary coordinate arrays
/// copied from the reference dataset (see `RunOutputs` field docs).
/// `analysis-reader` attaches these as xarray coords
/// (SPEC-analysis-reader.md § Resolved Decisions OQ3 = A).
///
/// # Sparse-form coordinates (ADR-0031 / SPEC-rust-core.md § Sparse
/// land-pixel form)
///
/// When the reference carried a `.q4r/land_mask.json` sidecar,
/// `outputs.land_pixel_id` is non-empty (length `N`) and the sparse
/// position `k` corresponds to full-grid pixel `land_pixel_id[k]`.
/// The writer then emits that full-grid index list as the `gpi`
/// array instead of the 0..N-1 sparse positions.
///
/// `lat` / `lon` are left as read from the reference: for sparse-form
/// inputs those are the land pixels' own coordinates, already ordered
/// parallel to `land_pixel_id` (SPEC-convert.md § Sparse land-pixel
/// layout). The sidecar carries no full-grid lat/lon to expand them
/// from, so `lat[k]` / `lon[k]` remain the coordinates of
/// `gpi[k] = land_pixel_id[k]`.
fn write_aux_arrays(
    store: &Arc<dyn WritableStorageTraits>,
    outputs: &RunOutputs,
) -> CoreResult<()> {
    let n_pixels = outputs.summary.n_pixels;
    debug_assert_eq!(outputs.lat.len(), n_pixels);
    debug_assert_eq!(outputs.lon.len(), n_pixels);
    debug_assert_eq!(outputs.gpi.len(), n_pixels);
    debug_assert!(
        outputs.land_pixel_id.is_empty() || outputs.land_pixel_id.len() == n_pixels,
        "land_pixel_id must be empty (dense) or length N (sparse)"
    );

    // Dense form: `gpi` as read from the reference (identity mapping).
    // Sparse form: the full-grid `land_pixel_id` values.
    let gpi: &[i64] = if outputs.land_pixel_id.is_empty() {
        &outputs.gpi
    } else {
        &outputs.land_pixel_id
    };

    write_scalar_array(store, "lat", n_pixels, &outputs.lat)?;
    write_scalar_array(store, "lon", n_pixels, &outputs.lon)?;
    write_scalar_array_i64(store, "gpi", n_pixels, gpi)?;
    Ok(())
}

// ---------------------------------------------------------------------------
// Pairwise
// ---------------------------------------------------------------------------

fn write_pairwise_arrays(
    store: &Arc<dyn WritableStorageTraits>,
    outputs: &RunOutputs,
    config: &ValidationConfig,
) -> CoreResult<()> {
    let metrics: Vec<PairwiseMetric> = match &config.metrics {
        MetricSpec::Pairwise(v) => v.clone(),
        MetricSpec::All => PairwiseMetric::all().to_vec(),
        _ => return Ok(()),
    };
    if metrics.is_empty() || config.comparisons.is_empty() {
        return Ok(());
    }
    let n_pixels = outputs.summary.n_pixels;
    let n_pairwise_per_pixel = outputs.n_pairwise_per_pixel;
    if n_pairwise_per_pixel == 0 {
        return Ok(());
    }

    for ci in 0..config.comparisons.len() {
        let cmp_label = format!("cmp{ci}");
        for (mi, m) in metrics.iter().enumerate() {
            let array_name = format!("pairwise_{cmp_label}_{}", m.metric_name());
            let col: Vec<f64> = (0..n_pixels)
                .map(|p| outputs.pairwise[p * n_pairwise_per_pixel + ci * metrics.len() + mi])
                .collect();
            write_scalar_array(store, &array_name, n_pixels, &col)?;
        }
    }
    Ok(())
}

fn write_pairwise_ci_arrays(
    store: &Arc<dyn WritableStorageTraits>,
    outputs: &RunOutputs,
    config: &ValidationConfig,
) -> CoreResult<()> {
    let n_pairwise_ci_per_pixel = outputs.n_pairwise_ci_per_pixel;
    if n_pairwise_ci_per_pixel == 0 {
        return Ok(());
    }
    let metrics: Vec<PairwiseMetric> = match &config.metrics {
        MetricSpec::Pairwise(v) => v.clone(),
        MetricSpec::All => PairwiseMetric::all().to_vec(),
        _ => return Ok(()),
    };
    if metrics.is_empty() || config.comparisons.is_empty() {
        return Ok(());
    }
    let n_pixels = outputs.summary.n_pixels;
    for ci in 0..config.comparisons.len() {
        let cmp_label = format!("cmp{ci}");
        for (mi, m) in metrics.iter().enumerate() {
            let array_name = format!("pairwise_{cmp_label}_{}_ci", m.metric_name());
            let col: Vec<f64> = (0..n_pixels)
                .flat_map(|p| {
                    let base = p * n_pairwise_ci_per_pixel + ci * metrics.len() * 2 + mi * 2;
                    outputs.pairwise_ci[base..base + 2].to_vec()
                })
                .collect();
            write_scalar_ci_array(store, &array_name, n_pixels, &col)?;
        }
    }
    Ok(())
}

// ---------------------------------------------------------------------------
// TCol
// ---------------------------------------------------------------------------

fn write_tcol_arrays(
    store: &Arc<dyn WritableStorageTraits>,
    outputs: &RunOutputs,
    config: &ValidationConfig,
) -> CoreResult<()> {
    let wants_tcol = matches!(config.metrics, MetricSpec::TCol | MetricSpec::All)
        && config.comparisons.len() >= 2;
    if !wants_tcol {
        return Ok(());
    }
    let n_pixels = outputs.summary.n_pixels;
    let n_tcol_per_pixel = outputs.n_tcol_per_pixel;
    if n_tcol_per_pixel == 0 {
        return Ok(());
    }

    for m in TcolMetric::all() {
        let array_name = format!("tcol_{}", m.metric_name());
        let src = match m {
            TcolMetric::Snr => &outputs.tcol_snr,
            TcolMetric::ErrStd => &outputs.tcol_err,
            TcolMetric::Beta => &outputs.tcol_beta,
        };
        let col: Vec<f64> = (0..n_pixels)
            .flat_map(|p| {
                let base = p * n_tcol_per_pixel;
                src[base..base + 3].to_vec()
            })
            .collect();
        write_vec3_array(store, &array_name, n_pixels, &col)?;
    }
    Ok(())
}

fn write_tcol_ci_arrays(
    store: &Arc<dyn WritableStorageTraits>,
    outputs: &RunOutputs,
    config: &ValidationConfig,
) -> CoreResult<()> {
    let n_tcol_ci_per_pixel = outputs.n_tcol_ci_per_pixel;
    if n_tcol_ci_per_pixel == 0 {
        return Ok(());
    }
    let wants_tcol = matches!(config.metrics, MetricSpec::TCol | MetricSpec::All)
        && config.comparisons.len() >= 2;
    if !wants_tcol {
        return Ok(());
    }
    let n_pixels = outputs.summary.n_pixels;
    for m in TcolMetric::all() {
        let array_name = format!("tcol_{}_ci", m.metric_name());
        let src = match m {
            TcolMetric::Snr => &outputs.tcol_snr_ci,
            TcolMetric::ErrStd => &outputs.tcol_err_ci,
            TcolMetric::Beta => &outputs.tcol_beta_ci,
        };
        let col: Vec<f64> = (0..n_pixels)
            .flat_map(|p| {
                let base = p * n_tcol_ci_per_pixel;
                // (3 datasets, 2) per pixel = 6 floats
                src[base..base + 6].to_vec()
            })
            .collect();
        write_vec3_ci_array(store, &array_name, n_pixels, &col)?;
    }
    Ok(())
}

// ---------------------------------------------------------------------------
// Stability
// ---------------------------------------------------------------------------

fn write_stability_arrays(
    store: &Arc<dyn WritableStorageTraits>,
    outputs: &RunOutputs,
    config: &ValidationConfig,
) -> CoreResult<()> {
    let wants_stability = matches!(config.metrics, MetricSpec::Stability | MetricSpec::All);
    if !wants_stability || outputs.stability.is_empty() {
        return Ok(());
    }
    let n_pixels = outputs.summary.n_pixels;
    let stability_keys = ["bulk|slopeR", "bulk|slopeBIAS", "bulk|slopeurmsd"];
    for (k, key) in stability_keys.iter().enumerate() {
        let array_name = format!("stability_{}", key.replace('|', "_"));
        let col: Vec<f64> = (0..n_pixels)
            .map(|p| outputs.stability[p * 3 + k])
            .collect();
        write_scalar_array(store, &array_name, n_pixels, &col)?;
    }
    Ok(())
}

// ---------------------------------------------------------------------------
// Low-level array writers
// ---------------------------------------------------------------------------

fn write_scalar_array(
    store: &Arc<dyn WritableStorageTraits>,
    array_name: &str,
    n_pixels: usize,
    col: &[f64],
) -> CoreResult<()> {
    debug_assert_eq!(col.len(), n_pixels);
    let path_str = format!("/{array_name}");
    let path_ref: &str = &path_str;
    let n = u64::try_from(n_pixels)
        .map_err(|e| CoreError::Internal(format!("n_pixels {n_pixels} overflows u64: {e}")))?;
    let array = ArrayBuilder::new(
        vec![n],
        vec![n],
        data_type::float64(),
        FillValue::from(f64::NAN),
    )
    .build(store.clone(), path_ref)
    .map_err(|e| CoreError::ZarrWrite {
        path: array_name.to_string().into(),
        source: format!("create scalar array: {e}").into(),
    })?;
    array.store_metadata().map_err(|e| CoreError::ZarrWrite {
        path: array_name.to_string().into(),
        source: format!("store scalar array metadata: {e}").into(),
    })?;
    array
        .store_chunk(&[0], col.to_vec())
        .map_err(|e| CoreError::ZarrWrite {
            path: array_name.to_string().into(),
            source: format!("store scalar chunk: {e}").into(),
        })?;
    Ok(())
}

fn write_vec3_array(
    store: &Arc<dyn WritableStorageTraits>,
    array_name: &str,
    n_pixels: usize,
    col: &[f64],
) -> CoreResult<()> {
    debug_assert_eq!(col.len(), n_pixels * 3);
    let path_str = format!("/{array_name}");
    let path_ref: &str = &path_str;
    let n = u64::try_from(n_pixels)
        .map_err(|e| CoreError::Internal(format!("n_pixels {n_pixels} overflows u64: {e}")))?;
    let array = ArrayBuilder::new(
        vec![n, 3],
        vec![n, 3],
        data_type::float64(),
        FillValue::from(f64::NAN),
    )
    .build(store.clone(), path_ref)
    .map_err(|e| CoreError::ZarrWrite {
        path: array_name.to_string().into(),
        source: format!("create vec3 array: {e}").into(),
    })?;
    array.store_metadata().map_err(|e| CoreError::ZarrWrite {
        path: array_name.to_string().into(),
        source: format!("store vec3 array metadata: {e}").into(),
    })?;
    array
        .store_chunk(&[0, 0], col.to_vec())
        .map_err(|e| CoreError::ZarrWrite {
            path: array_name.to_string().into(),
            source: format!("store vec3 chunk: {e}").into(),
        })?;
    Ok(())
}

/// 3-D array `(n_pixels, 3, 2)`: per-pixel vec3 metric with a
/// `(lower, upper)` trailing axis. Used for tcol CI outputs.
fn write_vec3_ci_array(
    store: &Arc<dyn WritableStorageTraits>,
    array_name: &str,
    n_pixels: usize,
    col: &[f64],
) -> CoreResult<()> {
    debug_assert_eq!(col.len(), n_pixels * 3 * 2);
    let path_str = format!("/{array_name}");
    let path_ref: &str = &path_str;
    let n = u64::try_from(n_pixels)
        .map_err(|e| CoreError::Internal(format!("n_pixels {n_pixels} overflows u64: {e}")))?;
    let array = ArrayBuilder::new(
        vec![n, 3, 2],
        vec![n, 3, 2],
        data_type::float64(),
        FillValue::from(f64::NAN),
    )
    .build(store.clone(), path_ref)
    .map_err(|e| CoreError::ZarrWrite {
        path: array_name.to_string().into(),
        source: format!("create vec3_ci array: {e}").into(),
    })?;
    array.store_metadata().map_err(|e| CoreError::ZarrWrite {
        path: array_name.to_string().into(),
        source: format!("store vec3_ci array metadata: {e}").into(),
    })?;
    array
        .store_chunk(&[0, 0, 0], col.to_vec())
        .map_err(|e| CoreError::ZarrWrite {
            path: array_name.to_string().into(),
            source: format!("store vec3_ci chunk: {e}").into(),
        })?;
    Ok(())
}

/// 2-D array `(n_pixels, 2)`: per-pixel scalar metric with a
/// `(lower, upper)` trailing axis. Used for pairwise CI outputs.
fn write_scalar_ci_array(
    store: &Arc<dyn WritableStorageTraits>,
    array_name: &str,
    n_pixels: usize,
    col: &[f64],
) -> CoreResult<()> {
    debug_assert_eq!(col.len(), n_pixels * 2);
    let path_str = format!("/{array_name}");
    let path_ref: &str = &path_str;
    let n = u64::try_from(n_pixels)
        .map_err(|e| CoreError::Internal(format!("n_pixels {n_pixels} overflows u64: {e}")))?;
    let array = ArrayBuilder::new(
        vec![n, 2],
        vec![n, 2],
        data_type::float64(),
        FillValue::from(f64::NAN),
    )
    .build(store.clone(), path_ref)
    .map_err(|e| CoreError::ZarrWrite {
        path: array_name.to_string().into(),
        source: format!("create scalar_ci array: {e}").into(),
    })?;
    array.store_metadata().map_err(|e| CoreError::ZarrWrite {
        path: array_name.to_string().into(),
        source: format!("store scalar_ci array metadata: {e}").into(),
    })?;
    array
        .store_chunk(&[0, 0], col.to_vec())
        .map_err(|e| CoreError::ZarrWrite {
            path: array_name.to_string().into(),
            source: format!("store scalar_ci chunk: {e}").into(),
        })?;
    Ok(())
}

/// 1-D int64 array writer for the `gpi` auxiliary coordinate.
/// Mirrors [`write_scalar_array`] with the int64 dtype and a `0`
/// fill value (gpi ids are never NaN-able).
fn write_scalar_array_i64(
    store: &Arc<dyn WritableStorageTraits>,
    array_name: &str,
    n_pixels: usize,
    col: &[i64],
) -> CoreResult<()> {
    debug_assert_eq!(col.len(), n_pixels);
    let path_str = format!("/{array_name}");
    let path_ref: &str = &path_str;
    let n = u64::try_from(n_pixels)
        .map_err(|e| CoreError::Internal(format!("n_pixels {n_pixels} overflows u64: {e}")))?;
    let array = ArrayBuilder::new(vec![n], vec![n], data_type::int64(), FillValue::from(0_i64))
        .build(store.clone(), path_ref)
        .map_err(|e| CoreError::ZarrWrite {
            path: array_name.to_string().into(),
            source: format!("create scalar i64 array: {e}").into(),
        })?;
    array.store_metadata().map_err(|e| CoreError::ZarrWrite {
        path: array_name.to_string().into(),
        source: format!("store scalar i64 array metadata: {e}").into(),
    })?;
    array
        .store_chunk(&[0], col.to_vec())
        .map_err(|e| CoreError::ZarrWrite {
            path: array_name.to_string().into(),
            source: format!("store scalar i64 chunk: {e}").into(),
        })?;
    Ok(())
}

// ---------------------------------------------------------------------------
// Sidecar manifest
// ---------------------------------------------------------------------------

fn write_run_sidecar(stage_path: &Path, outputs: &RunOutputs) -> CoreResult<()> {
    let sidecar_dir = stage_path.join(".q4r");
    if let Err(source) = std::fs::create_dir_all(&sidecar_dir) {
        return Err(CoreError::OutputDir {
            path: sidecar_dir,
            source,
        });
    }
    // Task 69: `n_pixels_with_any_metric` is additive, and is what makes a
    // sparse-but-healthy run distinguishable from a broken one.
    // `ok_pixels` / `error_pixels` are a partition of `n_pixels` (`ok` =
    // every requested metric finite, `error` = not), so on gappy real data
    // `ok_pixels` is legitimately 0 and `error_pixels` legitimately all of
    // them — neither by itself implies failure.
    let body = format!(
        "{{\n  \"run_id\": \"{}\",\n  \"n_pixels\": {},\n  \"ok_pixels\": {},\n  \"error_pixels\": {},\n  \"n_pixels_with_any_metric\": {},\n  \"duration_seconds\": {}\n}}\n",
        outputs.summary.run_id,
        outputs.summary.n_pixels,
        outputs.summary.ok_pixels,
        outputs.summary.error_pixels,
        outputs.n_pixels_with_any_metric,
        outputs.summary.duration_seconds,
    );
    std::fs::write(sidecar_dir.join("run.json"), body).map_err(|source| CoreError::OutputDir {
        path: sidecar_dir.join("run.json"),
        source,
    })?;
    Ok(())
}
