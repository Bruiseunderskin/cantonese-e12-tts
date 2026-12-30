# Stage 3 STT debug: Listen early idle, dynamic reload, PCM/VAD test — 2026-12-31

Host: Windows desktop; board COM6 (ESP32-S3 rev v0.2, 16MB flash/8MB PSRAM, AP
`cantonese-e12-s3` at 192.168.4.1); IDF v5.5.3 test build with temporary gitignored
vendor stub (no TTS sound; stub returns -1). App flashed at 0x20000 only; `stt` model
partition @0xC70000 and `stt_lm` @0xE70000 preserved.

## 1. Reproduction of user report (click Listen -> idle after 1-2s, conf 0.000 / tokens 0 / final 36 ms)

Serial log during POST /api/listen before fix:
```
[STT] listen start (explicit trigger, raw audio stays on device)
[STT] speech_start db=-11.8 preroll=480
[STT] result dur_ms=965 encode_ms=774.4 rtf=0.802 decode_us=408 tokens=0 conf=0.0000 cov=1.0000 unknown=0 overflow=0 first_partial_ms=-1 final_ms=0 command=- text=""
[STT] mic off (ring cleared)
```
Cause: I2S enable produces a startup full-scale transient (db=-11.8 at +26ms); energy VAD
with initial noise floor -50 dB treats it as speech, then 600 ms silence ends Listen before
the user speaks.

## 2. Fix and verification

- `firmware/main/config.h`: `CFG_STT_LISTEN_TIMEOUT_MS` 6000 -> 12000; add
  `CFG_STT_WARMUP_MS 600`.
- `firmware/main/stt/stt.c`: discard warm-up frames after mic start; calibrate VAD noise
  floor from median of the second half (`mic warmup_ms=600 noise_db=-32.0 frames=15
  min=-42.9 max=-25.7`); move listen timeout start to after warm-up.
- `firmware/main/audio_in/audio_in.c`: guard `audio_in_stop()` when already stopped
  (eliminates double `i2s_channel_disable(1262)` error).
- Hardware retest: POST /api/listen -> GET /api/stt after 4.5 s: `state=listening`,
  `mic=true`, `duration_ms=0.0`; stop works.

## 3. Dynamic model loading + reload

Model is not compiled into app: at boot firmware maps `stt` flash partition, validates
SHA-256, copies 1,813,496 B blob to PSRAM, binds model/LM:
```
[STT] model partition=stt addr=0xc70000 part=2097152 bytes=1813496 params=1775360 format=1 model=1 tokens=1 sha256_ok=1 load_us=122178
[STT] lm partition=stt_lm bytes=492036 syllables=1891 chars=7919 phrases=7000 bigrams=8329 sha256_ok=1 load_us=33070
[STT] stt init ok model_blob=1813496 model_src=psram ...
```
Added `stt_reload_model()` + POST `/api/stt/reload` + webpage button「重新載入模型」:
- Hardware: `curl -X POST -H "Origin: http://192.168.4.1" http://192.168.4.1/api/stt/reload`
  -> `{"ok":true,"reloaded":true}`; GET `/api/stt` -> `available=true state=idle model_version=1`.
- Serial: `model reload ok bytes=1813496 params=1775360 model_version=1`.
- Reload unmaps old partitions before remapping (avoids double map); if new partition
  invalid service marks unavailable until reboot.
- `curl http://192.168.4.1/` contains `語音輸入（STT · 本地）` and `重新載入模型`.

## 4. Hardware STT decode without sound (real FLEURS Cantonese clip via PCM injection)

Added POST `/api/stt/pcm` (raw s16le 16 kHz mono body, <=160000 samples / 10 s) feeding
through the VAD path into the STT task. Clip:
`D:/stt-data/fleurs-yue/prepared/audio/validation_001569.wav` (ref:
`此報告開頭先請求美國針對中東政策進行公開辯論並形成共識。`), converted to int16 raw PCM
(`D:/stt-data/pcm_test_clip.raw`).

3 s slice (48000 samples):
```
POST /api/stt/pcm -> {"ok":true,"samples":48000,"dur_ms":3000}
poll: t+1 state=stt; t+3 state=idle duration_ms=2680 tokens=8 rtf=0.811
text: 詞布個開頭線青球
```
Full 8 s clip on earlier build (direct feed):
```
POST -> samples=127680 dur_ms=7980
idle duration_ms=7980 tokens=27 conf=0.7304 rtf=0.8108
text: 詞布個開頭線青球尾個真隊中東正七進行公開邊輪定應聲公色
```
This proves mic-independent hardware pipeline + VAD + model + decoder work end-to-end;
recognition accuracy is still the known experimental R3 quality (Han CER ~0.72 FLEURS /
0.58 CV300), not production/daily HK mixed-language quality.

## 5. Build and checks

- IDF v5.5.3 `idf.py -B build_check build` with temporary vendor stub: exit 0,
  `cantonese-e12-s3.bin` = 0xe4200 (934,400 B), routes=12.
- Flashed app only at 0x20000 to COM6; model partition unchanged; AP netif/DHCP working;
  PC 192.168.4.2.
- Working tree cleaned (stubs/build/secrets removed); model blob unchanged.
