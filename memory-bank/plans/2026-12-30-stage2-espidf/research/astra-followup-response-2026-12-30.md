# Astra follow-up — IDF 6.1.0 change (Poe GPT-6.3-Astra, 2026-12-30)

Verdict: APPROVE WITH FIXES
Proceed with official ESP-IDF v6.1.0 for M0. No architectural or ADR changes are necessary. There is no compelling reason to retain v5.5.4 solely for historical benchmark compatibility.

Espressif officially released v6.1 on August 27, 2026. XiaoZhi recommends release/v6.1, although its documented release-tag Wi-Fi concern relates to ESP32-C3, not ESP32-S3. (github.com)

1. Mandatory additions before M0
Area	Required fix
D10 — SDK pin	Pin official tag v6.1 (commit prefix fff9895), not the moving release branch. Record full SHA, submodule state, Xtensa GCC version and Python version.
Compiler	CONFIG_COMPILER_OPTIMIZATION_PERF=y correctly selects -O2. Verify effective flags through compile_commands.json, including vendor translation units. (raw.githubusercontent.com)
SIMD kernel	IDF 6.0 introduced GCC 15. Audit inline assembly constraints, alignment, aliasing and new warnings. Confirm SIMD execution, not merely successful linkage. (docs.espressif.com)
Fast math	Preserve SNT_NANO_FAST_MATH as a runtime-specific definition. Do not silently introduce global -ffast-math.
snt_port	Implement native IDF adapter; retain serial snt_par_run, aligned allocation and esp_timer_get_time() timing. No ESPHome dependencies.
Hardware	Verify actual 16 MB flash, 8 MB octal PSRAM, CPU frequency, PSRAM frequency and arena placement at boot.
Wi-Fi	Define ON as successfully started and associated STA or operational AP. Record power-save mode. Failed initialization invalidates the run.
Python 3.14 is not itself a blocker given the successful target build. Record the environment and verify flashing and monitoring.

2. IDF migration risks — M1 onward
I2S: Use driver/i2s_std.h and explicit esp_driver_i2s dependency. IDF 6 removed legacy umbrella-driver dependencies and implicit FreeRTOS header inclusion. (docs.espressif.com)
Partition table: Generate a fresh Stage 2 configuration. Verify flash offsets and application/data partition sizes before flashing.
Flashing: IDF 6.1 defaults to incremental reflashing when cached binaries exist. Use idf.py flash --all for initial migration. (docs.espressif.com)
3. Gate decision
Retain all proposed D4 correctness thresholds, PROF separation, arena rule, licensing decision and RTF kill gate unchanged.

No mandatory v5.5.4 comparison build. No ADR re-decision. Authorize M0 only after incorporating the checklist above.

2:44 PM
