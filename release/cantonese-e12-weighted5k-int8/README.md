# Cantonese E12 weighted 5k

## Modes

- `student-e12`: 299,472-parameter Cantonese model used for ESP32-S3 export.
  Decoder output is low-passed at 10 kHz and the band above 6 kHz is reduced
  to 45% to suppress residual decoder harshness.
- `student-e12-vocos`: same distilled acoustic front, decoded with full Vocos.
  This is the clean quality ceiling and is not an on-device model.
- `student-e12-mixed`: Cantonese and English spans use separate E12 fronts
  (Cantonese 299,472 parameters; public en_US 294,642 parameters) and decode
  through the same Vocos decoder. Complete English phrases are much more
  reliable than isolated English words.

## Measured quality

- 80 Cantonese short-sentence dev rows: 44 exact, mean CER 10.41%.
- 34 Cantonese punctuation dev rows: 11 exact, mean CER 15.13%.
- Mixed example `check my email，send the file。`: Whisper transcript is
  `Check my email，send the file.`

## Host latency

The Sound Lab keeps renderer processes warm. Typical request latency is about
0.1-0.7 seconds, including job polling, instead of restarting Python and
loading the models for every request.

## Binary artifacts

- `front_q8.bin`: 194,784 bytes
- `model_q8.bin`: 164,224 bytes
- `nano_q8_meta.h`: fixed offsets and shapes
- `export-report.json`: reload and quantisation parity evidence
