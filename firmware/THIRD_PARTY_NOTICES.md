# Stage 2 firmware third-party notices

## Pinned upstream runtime (`firmware/vendor/sanotts/`)

- Repository: <https://github.com/Ampixa/sanoTTS>
- Commit: `fda16d2e12deff2bafa9214db26bcff4329b3d5a`
- Staged by: `scripts/bootstrap.py --vendor` (gitignored directory)
- Files: `snt_nano.c`, `snt_nano.h`, `snt_port.h`, `snt_arch.h`,
  `snt_kernels_esp32s3.c`, `snt_kernels_ref.c`, `snt_matvec_esp32s3_asm.c`,
  plus generated `nano_q8_meta.h`, `sanotts_model_data.{c,h}`,
  `sanotts_golden.{c,h}`.
- Licence policy: the upstream repository defaults to GPL-3.0. The upstream
  `snt_nano.c` / `snt_nano.h` / `snt_port.h` carry MIT SPDX headers, but
  `snt_kernels_esp32s3.c` has no SPDX header and is absent from the upstream
  `LICENSE.MIT` file list. Under D2 this project treats the staged runtime as
  **GPL-3.0** for distribution until upstream clarifies; when sharing firmware
  built from this directory, provide the corresponding GPL source. The
  repository's own MIT `LICENSE` covers the scripts, docs and bench code.
- Manifest with per-file SHA-256: `firmware/vendor/sanotts/MANIFEST.json`.

## Model weights

- Cantonese E12 weighted5k int8 blobs from this repository's
  `release/cantonese-e12-weighted5k-int8/` (`front_q8.bin`, `model_q8.bin`,
  hashes in `MANIFEST.json` and `esp32-s3/stage/stage-manifest.json`).

## ESP-IDF

- Official ESP-IDF v6.1 (Apache-2.0), local checkout at
  `~/.espressif/v6.1/esp-idf`; not vendored in this repository.
