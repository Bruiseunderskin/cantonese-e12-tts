# Stage 3 speed, AP webpage, and English limits (COM6, 2026-12-31)

## Speed
- Root causes on hardware: flash-mapped model streamed 1.77MB per 25fps output
  frame (~131 ms/frame), then PSRAM copy still ~51 ms/frame, then pointwise
  weights reused 4x via batch-4 encoder frames.
- Changes:
  - `stt_dot_esp32s3.S`: ESP32-S3 PIE int8 dot kernel (adapted from Espressif
    esp-dsp `dsps_dp_s8_aes3.S`, Apache-2.0) with scalar host fallback.
  - `stt_model.c`: int8 per-vector activation quantization; batch-4 pointwise
    blocks/classifier reusing each weight row across 4 frames; flush API.
  - `stt.c`: copy 1.81MB model from flash mmap into PSRAM once at boot;
    flush remaining model logits before CTC finalize.
  - `wifi_ctrl.c`: create WIFI_AP_DEF netif + DHCP server on fallback AP.
- Hardware COM6 measurements (`POST /api/listen`, `GET /api/stt`, quiet room):
  - before: rtf 3.53, compute 5.52 s for 27 frames
  - PSRAM copy only: rtf 1.30, compute 1.38 s / 27 frames
  - final batch-4 + PSRAM + PIE: **rtf 0.7978**, compute 1.153 s / 36 frames
    for 1445 ms audio; enc_frames=36, tokens=0 (ambient), error="".
- Host parity (`stt_host_parity.py`, R3 int8 model): pass; mel max_abs 5.52e-5,
  main cosine 0.999994, tokens/text match (flush included).
- Remaining caveat: no spoken hardware recognition test possible from this
  desktop (no acoustic loopback); webpage/serial mic path works and user can
  speak.

## Webpage / AP
- Board AP: SSID `cantonese-e12-s3`, password `example-ap-password`
  (placeholder secrets; self-use staging firmware), IP `192.168.4.1`.
- Before fix: STA netif only; AP associated but DHCP never assigned 192.168.4.x
  and page timed out. After adding AP netif/DHCP server, PC got 192.168.4.2.
- Verified live from PC:
  - `GET http://192.168.4.1/` serves page titled "Cantonese TTS + STT" with
    `語音輸入（STT · 本地）`, Listen/停收音, Partial, Text (same page as TTS).
  - `GET http://192.168.4.1/api/stt` -> `{"ok":true,"stt":...}` available.
  - `POST http://192.168.4.1/api/listen` (same-host Origin) -> `{"ok":true,"state":"listening"}`.
  - Headless Chromium screenshot confirms STT section rendered.
- TTS remains the temporary no-sound compile stub; STT is local and functional.

## English
- FLEURS-en only: full 5.64h prepared (2038 rows after digits filter); previous
  training used 3.95h.
- English-only fine-tune R4/R5 (init R3; lr 3-4e-4; augmentation) reached
  validation char CER ~0.55, but **destroys Cantonese**: R5 best evaluated on
  Cantonese slices -> Han CER 1.00 / toneless SER 0.999. Not promoted.
- Weight merge (R3 encoder/head + R5 English rows, alphas 0..1) did not yield a
  usable bilingual model; English head needs matching encoder and blended
  encoders degrade Cantonese.
- Conclusion: 25fps char-CTC with fixed 38 graphemes is temporally tight for
  English (~2 frames/char). Fixing daily HK mixed English/Cantonese needs a
  model/architecture change (higher frame rate or word-level model), not just
  oversampling. TinyASR (host check) is 30-38MiB INT4 per model and does not fit
  the 2MiB STT partition. Current release model remains R3 Cantonese-focused
  (English still weak); English support is documented as unresolved.
