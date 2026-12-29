# ESP32-S3 friend test

## Hardware

Minimum recommended board:

- ESP32-S3-N16R8: 16 MB flash + 8 MB octal PSRAM
- MAX98357A I2S DAC
- 8 ohm speaker

Default YAML wiring:

| Signal | ESP32-S3 GPIO |
| --- | ---: |
| I2S BCLK | GPIO5 |
| I2S LRCLK | GPIO6 |
| I2S DOUT | GPIO7 |

## Build

```powershell
python scripts\bootstrap.py --no-vocos --esp32
Copy-Item esp32-s3\secrets.example.yaml esp32-s3\secrets.yaml
```

Edit `esp32-s3/secrets.yaml`, then:

```powershell
esphome compile esp32-s3\sanotts-cantonese-s3.yaml
esphome upload esp32-s3\sanotts-cantonese-s3.yaml --device COMx
esphome logs esp32-s3\sanotts-cantonese-s3.yaml --device COMx
```

## What should happen

1. ESPHome boots with WiFi, OTA, logger, and the external component.
2. The component's English lexicon self-check still runs, because the upstream
   component expects it.
3. After about 15 seconds, the Cantonese golden row runs with frozen token
   durations and the reference waveform.
4. The generated PCM is played through I2S.
5. The log reports `DEVICE: gate ... PASS` only if the on-chip waveform meets
   the upstream correlation and RMS thresholds.

The two dashboard buttons play pre-tokenized Cantonese phrases without frozen
duration overrides, so they exercise the learned duration student too.

## Arbitrary Cantonese text

There is no on-chip Cantonese G2P in this release. Tokenize on a computer:

```powershell
python scripts\tokenize_for_esp32.py --ids-only "你今日想去邊度？"
```

Send the printed `ids:...` string to the ESPHome API action `say`. The bootstrap
patch updates the component's `say()` method to parse this prefix and pass the
IDs directly to the int8 model.

## Measurements requested

Please capture the serial log and report:

- ESP32-S3 module, flash, PSRAM, and board revision
- gate correlation and RMS ratio
- arena bytes, internal heap, largest internal free block
- cycles or microseconds and RTF from the two preset buttons
- audible artifacts, gaps, clipping, or reboots
- whether WiFi/API association changes the arena result

These results are required before calling the port hardware-validated.
