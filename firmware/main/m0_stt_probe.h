#pragma once
/* Stage 3 M0 diagnostic only: allocate dummy STT-weight/arena buffers and
 * report internal SRAM/PSRAM headroom. Does not run STT or persist audio. */
void m0_stt_probe_run(void);
void m0_mic_probe_run(void);
