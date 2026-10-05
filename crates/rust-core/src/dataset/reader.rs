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

impl FromBytes for f32 {
    fn from_ne_chunk(chunk: &[u8]) -> Self {
        let buf: [u8; 4] = chunk[..4].try_into().expect("f32 chunk");
        f32::from_ne_bytes(buf)
    }
}

/// Decode `n` elements of a **data** array into `Vec<f64>`,
/// dispatching on the array's declared dtype.
///
/// Per `SPEC-rust-core.md` rev per ADR-0046, `convert` writes data
/// arrays as `float32`; this function accepts `float32` and `float64`
/// and widens the former. The widening is **exact** — every IEEE-754
/// `binary32` is exactly representable as `binary64` — so a metric
/// cannot tell the two apart. That is what leaves the pytesmo-pinned
/// numerics untouched, and it is measured by
/// `tests/dtype_parity.rs`, not assumed.
///
/// Every other dtype is a [`CoreError::UnsupportedDtype`] naming the
/// offending dtype, rather than a best-effort read.
///
/// The dispatch lives here, at the read primitive, so that every caller
/// inherits it. `read_full`, `read_pixel_column`,
/// `for_each_pixel_chunk` and `read_pixel_column_chunk` all allocate
/// `Vec<f64>` and funnel through this function; none of them carries a
/// dtype branch of its own.
pub(crate) fn decode_numeric(
    dtype: Option<&zarrs::array::DataType>,
    bytes: &ArrayBytes,
    n: usize,
    array_path: PathBuf,
) -> CoreResult<Vec<f64>> {
    let declared = match dtype {
        Some(d) if *d == zarrs::array::data_type::float32() => {
            let mut out32 = vec![0.0_f32; n];
            copy_bytes(bytes, &mut out32)?;
            return Ok(out32.into_iter().map(f64::from).collect());
        }
        Some(d) if *d == zarrs::array::data_type::float64() => {
            let mut out = vec![0.0_f64; n];
            copy_bytes(bytes, &mut out)?;
            return Ok(out);
        }
        Some(d) => d.to_string(),
        None => "<none>".to_string(),
    };
    Err(CoreError::UnsupportedDtype {
        array: array_path,
        declared,
        buffer_bytes: bytes.size(),
    })
}

#[cfg(test)]
mod dtype_tests {
    //! Byte-level tests for the `float32` read path
    //! (`SPEC-rust-core.md` rev per ADR-0046, § Data-array dtype
    //! acceptance). The end-to-end parity proof lives in
    //! `tests/dtype_parity.rs`; these pin the byte layer in isolation so
    //! a failure points at the conversion rather than at a metric.

    use super::*;
    use std::borrow::Cow;
    use zarrs::array::DataType;
    use zarrs::array::data_type::{float32, float64, uint32};

    fn fixed(v: Vec<u8>) -> ArrayBytes<'static> {
        ArrayBytes::new_flen(Cow::Owned(v))
    }

    fn raw32(vals: &[f32]) -> Vec<u8> {
        vals.iter()
            .flat_map(|v| v.to_ne_bytes())
            .collect::<Vec<u8>>()
    }

    fn raw64(vals: &[f64]) -> Vec<u8> {
        vals.iter()
            .flat_map(|v| v.to_ne_bytes())
            .collect::<Vec<u8>>()
    }

    #[test]
    fn f32_buffer_decodes_to_the_exact_f64_values() {
        let vals = [0.25f32, -1.5, 0.0, 1234.5678, f32::MIN_POSITIVE];
        let out = decode_numeric(
            Some(&float32()),
            &fixed(raw32(&vals)),
            vals.len(),
            PathBuf::from("var"),
        )
        .expect("f32 decodes");
        let want: Vec<f64> = vals.iter().map(|v| f64::from(*v)).collect();
        assert_eq!(out, want);
    }

    /// The load-bearing property: widening `f32 -> f64` is **exact**, not
    /// rounded. This is the premise that lets a `float32` store leave
    /// the pinned pytesmo numerics untouched; if this test ever fails,
    /// ADR-0046's safety argument is void.
    #[test]
    fn f32_widening_is_bit_exact() {
        let mut seed = 0x5eed_1234_u32;
        let mut vals: Vec<f32> = Vec::with_capacity(2048);
        for _ in 0..2048 {
            // xorshift32 -> a wide spread of magnitudes and signs,
            // including subnormals and NaN/inf bit patterns.
            seed ^= seed << 13;
            seed ^= seed >> 17;
            seed ^= seed << 5;
            vals.push(f32::from_bits(seed));
        }
        let out = decode_numeric(
            Some(&float32()),
            &fixed(raw32(&vals)),
            vals.len(),
            PathBuf::from("var"),
        )
        .expect("f32 decodes");
        for (i, (got, src)) in out.iter().zip(&vals).enumerate() {
            assert_eq!(
                got.to_bits(),
                f64::from(*src).to_bits(),
                "element {i}: {src} widened to {got} is not exact"
            );
        }
    }

    #[test]
    fn f64_path_is_unchanged() {
        let vals = [0.25f64, -1.5, 1e-9, f64::MAX];
        let out = decode_numeric(
            Some(&float64()),
            &fixed(raw64(&vals)),
            vals.len(),
            PathBuf::from("var"),
        )
        .expect("f64 decodes");
        assert_eq!(out, vals.to_vec());
    }

    /// The negative control from `SPEC-rust-core.md` #12: a dtype the
    /// reader does not accept must be a `CoreError` that **names the
    /// dtype**, and the error must not be the old misleading
    /// "byte buffer too small" message. Without that third assertion
    /// the test would pass against the pre-ADR-0046 behaviour, which
    /// rejected the array but misdescribed why.
    #[test]
    fn integer_dtype_is_rejected_naming_the_dtype() {
        let dtype: DataType = uint32();
        let err = decode_numeric(Some(&dtype), &fixed(vec![0u8; 16]), 4, PathBuf::from("var"))
            .expect_err("uint32 must be rejected");
        let msg = err.to_string();
        assert!(
            msg.contains("float32") && msg.contains("float64"),
            "error must name both accepted dtypes, got: {msg}"
        );
        assert!(
            msg.contains("uint32"),
            "error must name the offending dtype, got: {msg}"
        );
        assert!(
            !msg.contains("byte buffer too small"),
            "error regressed to the old misleading size message: {msg}"
        );
    }

    #[test]
    fn null_dtype_is_rejected_naming_the_dtype() {
        let err = decode_numeric(None, &fixed(vec![0u8; 16]), 4, PathBuf::from("var"))
            .expect_err("null dtype must be rejected");
        let msg = err.to_string();
        assert!(!msg.contains("byte buffer too small"), "got: {msg}");
        assert!(msg.contains("float32"), "got: {msg}");
    }
}
