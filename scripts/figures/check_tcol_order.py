"""Which tcol column is which dataset?

The kernel computes the triple as (reference, cmp_a, cmp_b), which for
`ismn_vs_nsmc_smap_*` means [ismn, nsmc, smap]. That is asserted, not
measured, and getting it wrong would silently mislabel every SNR in the
paper.

A ranking argument cannot settle it. ISMN comes out with the **lowest**
median SNR (3.35 dB, against 7.46 for NSMC and 9.08 for SMAP), which is
counter-intuitive if you assume an in-situ sensor is the accurate member
-- but it is the expected result, because a point sensor's tcol "error"
is dominated by representativeness error against a 9 km footprint. So
"ISMN should be highest" is false, and a check built on it would have
forced a wrong mapping.

This uses an identity instead, which is name-independent. With a common
signal variance S and independent errors, pairwise MSD(a, b) =
err_var(a) + err_var(b) and err_var(i) = S / snr_lin(i). So each pairwise
MSD gives one equation in S:

    S = MSD(nsmc, ismn) / (10^-snr_nsmc + 10^-snr_ismn)

and that S must then predict MSD(smap, ismn) with no free parameter left.
Only the correct assignment satisfies both equations on the same rows.
"""

from __future__ import annotations

import itertools
from pathlib import Path

import numpy as np
import zarr

RESULTS = Path(r"F:\DATA\zarr\results")
YEAR = 2017


def verify(year: int = YEAR) -> tuple[tuple[int, int, int], dict[tuple[int, int, int], float], int]:
    """Return (best assignment, median relative error per assignment, rows used).

    ``assignment`` is ``(col_ismn, col_nsmc, col_smap)``.
    """
    g = zarr.open_group(RESULTS / f"ismn_vs_nsmc_smap_{year}_qa.zarr", mode="r")
    snr_db = np.asarray(g["tcol_snr"][:], dtype=np.float64)  # (N, 3)
    msd0 = np.asarray(g["pairwise_cmp0_msd"][:], dtype=np.float64)  # nsmc vs ismn
    msd1 = np.asarray(g["pairwise_cmp1_msd"][:], dtype=np.float64)  # smap vs ismn

    ok = np.isfinite(snr_db).all(axis=1) & np.isfinite(msd0) & np.isfinite(msd1) & (msd0 > 0)
    snr_db, msd0, msd1 = snr_db[ok], msd0[ok], msd1[ok]
    w = 10.0 ** (-snr_db / 10.0)

    errors: dict[tuple[int, int, int], float] = {}
    for perm in itertools.permutations(range(3)):
        col_ismn, col_nsmc, col_smap = perm
        s = msd0 / (w[:, col_nsmc] + w[:, col_ismn])  # S from equation 1
        predicted = s * (w[:, col_smap] + w[:, col_ismn])  # equation 2
        errors[perm] = float(np.median(np.abs(predicted - msd1) / np.abs(msd1)))

    best = min(errors, key=lambda k: errors[k])
    return best, errors, int(snr_db.shape[0])


def main() -> int:
    best_perm, errors, n_used = verify()
    print(f"rows usable for the test: {n_used:,} of the store's rows\n")

    print(f"{'assignment':>28}  {'median relative error':>22}")
    for perm in sorted(errors, key=lambda k: errors[k]):
        name = f"[{perm[0]}=ismn,{perm[1]}=nsmc,{perm[2]}=smap]"
        print(f"{name:>28}  {errors[perm]:>21.4f}")

    runner_up = sorted(errors.values())[1]
    print(f"\nbest assignment: {best_perm}   median relative error {errors[best_perm]:.4f}")
    print(
        f"runner-up      : median relative error {runner_up:.4f} "
        f"({runner_up / errors[best_perm]:.2f}x worse)"
    )

    if best_perm == (0, 1, 2):
        g = zarr.open_group(RESULTS / f"ismn_vs_nsmc_smap_{YEAR}_qa.zarr", mode="r")
        snr = np.asarray(g["tcol_snr"][:], dtype=np.float64)
        print(
            "\nCONFIRMED: tcol columns are (ismn, nsmc, smap), "
            "matching the kernel's (reference, cmp_a, cmp_b)."
        )
        print(
            f"median SNR by dataset: ismn {np.median(snr[:, 0]):.2f} dB   "
            f"nsmc {np.median(snr[:, 1]):.2f} dB   smap {np.median(snr[:, 2]):.2f} dB"
        )
        print("ISMN lowest is the footprint-mismatch effect, not a mapping error.")
        return 0
    print(
        f"\nWARNING: best fit is {best_perm}, not (0,1,2). "
        "Re-check the config before trusting any tcol figure."
    )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
