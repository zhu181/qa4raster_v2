//! zarr-rs read of a single dataset — Task 7d.
//!
//! Opens the zarr v2 store at [`crate::api::DatasetRef::path`] and
//! returns a [`crate::dataset::DatasetStore`] with typed accessors for
//! the per-pixel time series. The streaming runner (Task 7d) calls
//! `read_full_pixel(...)` per (reference, comparison) pair to feed the
//! metric kernels.
//!
//! Memory model: the **time** array is small (T values) and loaded
//! once. The **variable** array is read lazily, one chunk at a time,
//! so peak memory is `O(chunk_size * N)`, not `O(T * N)`. Per the
//! SPEC § Streaming runner contract: "without ever holding the full
//! (T_total, N_pixels) tensor in memory".

use std::path::{Path, PathBuf};
use std::sync::Arc;

use zarrs::array::{Array, ArrayBytes, ArraySubset};
use zarrs::filesystem::FilesystemStore;
use zarrs::storage::ReadableStorageTraits;

use crate::api::DatasetRef;
use crate::error::{CoreError, CoreResult};

/// Sidecar directory `convert` writes inside a dataset zarr group
/// (rev D, per `SPEC-convert.md` § Sparse land-pixel layout).
const Q4R_SIDECAR_DIR: &str = ".q4r";
/// Land-mask sidecar filename inside `.q4r/`.
const LAND_MASK_FILENAME: &str = "land_mask.json";

/// Convert a `zarrs::NodePath` to a `PathBuf` for error messages.
fn nodepath_to_buf(p: &zarrs::node::NodePath) -> PathBuf {
    p.as_path().to_path_buf()
}

/// Read the sparse→full-grid land-pixel mapping from
/// `<group_path>/.q4r/land_mask.json` (per ADR-0031 #7 /
/// `SPEC-convert.md` § ".q4r/land_mask.json").
///
/// - Sidecar **absent** (legacy dense-form fixture): `Ok(Vec::new())`
///   — this is the documented "no sparse mapping" state, not an error.
/// - Sidecar present but unreadable, unparseable, missing the
///   `land_pixel_ids` key, holding a non-array value, holding a
///   non-integer element, or holding a length that does not match the
///   variable array's `N` axis: [`CoreError::ZarrRead`].
///
/// The returned `Vec` is verbatim the sidecar's `land_pixel_ids`
/// (ascending full-grid SMAP indices), length `n_pixels`.
fn read_land_pixel_ids(group_path: &Path, n_pixels: u64) -> CoreResult<Vec<i64>> {
    let sidecar = group_path.join(Q4R_SIDECAR_DIR).join(LAND_MASK_FILENAME);
    if !sidecar.exists() {
        return Ok(Vec::new());
    }

    let raw = std::fs::read_to_string(&sidecar).map_err(|e| CoreError::ZarrRead {
        path: sidecar.clone(),
        source: format!("read {LAND_MASK_FILENAME}: {e}").into(),
    })?;
    let value: serde_json::Value = serde_json::from_str(&raw).map_err(|e| CoreError::ZarrRead {
        path: sidecar.clone(),
        source: format!("parse {LAND_MASK_FILENAME}: {e}").into(),
    })?;

    let raw_ids = value
        .get("land_pixel_ids")
        .ok_or_else(|| CoreError::ZarrRead {
            path: sidecar.clone(),
            source: format!("{LAND_MASK_FILENAME} has no `land_pixel_ids` key").into(),
        })?;
    let items = raw_ids.as_array().ok_or_else(|| CoreError::ZarrRead {
        path: sidecar.clone(),
        source: format!("`land_pixel_ids` must be a JSON array, got {raw_ids}").into(),
    })?;

    let mut ids: Vec<i64> = Vec::with_capacity(items.len());
    for (i, item) in items.iter().enumerate() {
        let id = item.as_i64().ok_or_else(|| CoreError::ZarrRead {
            path: sidecar.clone(),
            source: format!("`land_pixel_ids[{i}]` is not a 64-bit integer: {item}").into(),
        })?;
        ids.push(id);
    }

    if ids.len() != n_pixels as usize {
        return Err(CoreError::ZarrRead {
            path: sidecar.clone(),
            source: format!(
                "`land_pixel_ids` length {} != variable N axis {n_pixels}",
                ids.len()
            )
            .into(),
        });
    }

    Ok(ids)
}

/// Open a [`DatasetRef`] and return a [`DatasetStore`] ready for
/// per-pixel reads.
pub fn open_dataset(ref_: &DatasetRef) -> CoreResult<crate::dataset::DatasetStore> {
    let group_path = &ref_.path;
    if !group_path.is_dir() {
        return Err(CoreError::ZarrRead {
            path: group_path.clone(),
            source: format!("dataset path is not a directory: {}", group_path.display()).into(),
        });
    }

    let variable_dir = group_path.join(&ref_.variable);
    let (n_timesteps, n_pixels, var_array) = open_variable_array(&variable_dir)?;
    let time_array = open_scalar_array(group_path, "time", n_timesteps)?;
    let lat_array = open_scalar_array(group_path, "lat", n_pixels)?;
    let lon_array = open_scalar_array(group_path, "lon", n_pixels)?;
    let gpi_array = open_scalar_array(group_path, "gpi", n_pixels)?;

    let time_ns = read_int64(&time_array, n_timesteps, "time")?;
    let lat = read_f64(&lat_array, n_pixels, "lat")?;
    let lon = read_f64(&lon_array, n_pixels, "lon")?;
    let gpi = read_int64(&gpi_array, n_pixels, "gpi")?;
    let land_pixel_id = read_land_pixel_ids(group_path, n_pixels)?;

    Ok(crate::dataset::DatasetStore {
        variable: ref_.variable.clone(),
        n_timesteps,
        n_pixels,
        var_array,
        time_ns,
        lat,
        lon,
        gpi,
        land_pixel_id,
    })
}

fn open_variable_array(var_dir: &Path) -> CoreResult<(u64, u64, Array<dyn ReadableStorageTraits>)> {
    let store: Arc<dyn ReadableStorageTraits> = Arc::new(FilesystemStore::new(var_dir).map_err(
        |e| CoreError::ZarrRead {
            path: var_dir.to_path_buf(),
            source: format!("FilesystemStore::new failed: {e}").into(),
        },
    )?);
    let array = Array::open(store, "/").map_err(|e| CoreError::ZarrRead {
        path: var_dir.to_path_buf(),
        source: format!("open variable array: {e}").into(),
    })?;
    let shape = array.shape();
    if shape.len() != 2 {
        return Err(CoreError::MissingDatasetField {
            path: var_dir.to_path_buf(),
            field: format!("variable array must be 2-D (T, N), got shape {:?}", shape),
        });
    }
    Ok((shape[0], shape[1], array))
}

fn open_scalar_array(
    group_path: &Path,
    name: &'static str,
    expected_len: u64,
) -> CoreResult<Array<dyn ReadableStorageTraits>> {
    let arr_dir = group_path.join(name);
    let store: Arc<dyn ReadableStorageTraits> = Arc::new(FilesystemStore::new(&arr_dir).map_err(
        |e| CoreError::ZarrRead {
            path: arr_dir.clone(),
            source: format!("FilesystemStore::new({name}) failed: {e}").into(),
        },
    )?);
    let array = Array::open(store, "/").map_err(|e| CoreError::ZarrRead {
        path: arr_dir.clone(),
        source: format!("open {name} array: {e}").into(),
    })?;
    if array.shape() != [expected_len] {
        return Err(CoreError::MissingDatasetField {
            path: arr_dir,
            field: format!(
                "{name} array length {} != expected {expected_len}",
                array.shape().iter().product::<u64>()
            ),
        });
    }
    Ok(array)
}

fn full_subset(array: &Array<dyn ReadableStorageTraits>) -> ArraySubset {
    ArraySubset::new_with_shape(array.shape().to_vec())
}

fn read_int64(
    array: &Array<dyn ReadableStorageTraits>,
    n: u64,
    name: &str,
) -> CoreResult<Vec<i64>> {
    let bytes = array
        .retrieve_array_subset(&full_subset(array))
        .map_err(|e| CoreError::ZarrRead {
            path: nodepath_to_buf(array.path()),
            source: format!("retrieve {name}: {e}").into(),
        })?;
    let mut out = vec![0_i64; n as usize];
    copy_bytes(&bytes, &mut out)?;
    Ok(out)
}

fn read_f64(array: &Array<dyn ReadableStorageTraits>, n: u64, name: &str) -> CoreResult<Vec<f64>> {
    let bytes = array
        .retrieve_array_subset(&full_subset(array))
        .map_err(|e| CoreError::ZarrRead {
            path: nodepath_to_buf(array.path()),
            source: format!("retrieve {name}: {e}").into(),
        })?;
    let mut out = vec![0.0_f64; n as usize];
    copy_bytes(&bytes, &mut out)?;
    Ok(out)
}

/// Copy raw bytes from `bytes` into a typed slice, length-checked and
/// native-endian. Both `i64` and `f64` are 8 bytes; the fixtures use
/// little-endian (zarr-python `<i8` / `<f8`), so on little-endian
/// platforms (x86_64 Windows / Linux) `from_ne_bytes` matches what
/// `zarr-python` wrote. No `unsafe` — we go through `from_ne_bytes`
/// on a stack-allocated `[u8; N]`.
pub(crate) fn copy_bytes<T>(bytes: &ArrayBytes, out: &mut [T]) -> CoreResult<()>
where
    T: Copy + FromBytes,
{
    let needed = std::mem::size_of_val(out);
    // Variable-length arrays aren't supported by the fixture format.
    if bytes.offsets().is_some() {
        return Err(CoreError::Internal(
            "variable-length bytes not supported for scalar arrays".to_string(),
        ));
    }
    if bytes.size() < needed {
        return Err(CoreError::Internal(format!(
            "byte buffer too small: {} < {needed}",
            bytes.size()
        )));
    }
    // The Fixed variant holds `Cow<[u8]>`; borrow the slice directly
    // for the borrowed case. For the owned case we copy into a local
    // Vec so we have a stable `&[u8]` for `chunks_exact` without
    // touching unsafe. This is one copy per pixel column read —
    // negligible against the metric-compute cost.
    let raw: &[u8] = match bytes {
        ArrayBytes::Fixed(cow) => cow.as_ref(),
        _ => unreachable!("variable-length guard above"),
    };
    let elem_size = std::mem::size_of::<T>();
    for (slot, chunk) in out.iter_mut().zip(raw.chunks_exact(elem_size)) {
        *slot = T::from_ne_chunk(chunk);
    }
    Ok(())
}

/// Trait for converting a native-endian byte slice to a copy type.
pub(crate) trait FromBytes: Copy {
    fn from_ne_chunk(chunk: &[u8]) -> Self;
}

impl FromBytes for i64 {
    fn from_ne_chunk(chunk: &[u8]) -> Self {
        let buf: [u8; 8] = chunk[..8].try_into().expect("i64 chunk");
        i64::from_ne_bytes(buf)
    }
}

impl FromBytes for f64 {
    fn from_ne_chunk(chunk: &[u8]) -> Self {
        let buf: [u8; 8] = chunk[..8].try_into().expect("f64 chunk");
        f64::from_ne_bytes(buf)
    }
}
