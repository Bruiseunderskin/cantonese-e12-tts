/* Host test for firmware/main/vad/vad.{h,c} (energy VAD + endpointing). */
#include <math.h>
#include <stdio.h>
#include <string.h>
#include "vad.h"

static void make_frame(int16_t *f, int amp) {
    for (int i = 0; i < VAD_FRAME_SAMPLES; i++) f[i] = (amp == 0) ? 0 : (int16_t)((i & 1) ? amp : -amp);
}
int main(void) {
    vad_t v; int16_t frame[VAD_FRAME_SAMPLES];
    vad_init(&v, 16000, 600, 12000);
    int fails = 0, starts = 0, ends = 0, speech = 0;
    make_frame(frame, 0);
    for (int i = 0; i < 10; i++) {
        vad_event_t e = vad_push(&v, frame, VAD_FRAME_SAMPLES, NULL);
        if (e != VAD_EV_NONE) fails++;
    }
    make_frame(frame, 8000); /* rms ~ -12 dBFS */
    int first_start = -1, first_speech = -1;
    for (int i = 0; i < 5; i++) {
        vad_event_t e = vad_push(&v, frame, VAD_FRAME_SAMPLES, NULL);
        if (e == VAD_EV_SPEECH_START) { starts++; if (first_start < 0) first_start = i; }
        if (e == VAD_EV_SPEECH) { speech++; if (first_speech < 0) first_speech = i; }
    }
    if (starts != 1 || first_start != 1 || speech < 1) fails++;
    make_frame(frame, 0);
    int end_at = -1;
    for (int i = 0; i < 40; i++) {
        vad_event_t e = vad_push(&v, frame, VAD_FRAME_SAMPLES, NULL);
        if (e == VAD_EV_SPEECH_END) { ends++; if (end_at < 0) end_at = i; break; }
    }
    if (ends != 1 || end_at < 29 || end_at > 32) fails++;

    /* Max duration: continuous speech must end at 600 frames (12 s) */
    vad_reset(&v); starts = ends = 0; make_frame(frame, 8000);
    int long_end_at = -1;
    for (int i = 0; i < 700; i++) {
        vad_event_t e = vad_push(&v, frame, VAD_FRAME_SAMPLES, NULL);
        if (e == VAD_EV_SPEECH_START) starts++;
        if (e == VAD_EV_SPEECH_END) { ends++; if (long_end_at < 0) long_end_at = i; break; }
    }
    if (starts != 1 || ends != 1 || long_end_at < 595 || long_end_at > 605) fails++;

    /* Low-level noise should not trigger. */
    vad_reset(&v); make_frame(frame, 30); int false_starts = 0;
    for (int i = 0; i < 100; i++) {
        if (vad_push(&v, frame, VAD_FRAME_SAMPLES, NULL) == VAD_EV_SPEECH_START) false_starts++;
    }
    if (false_starts != 0) fails++;

    printf("vad_selftest_%s fails=%d first_start=%d first_speech=%d end_at=%d long_end_at=%d noise_starts=%d\n",
           fails ? "FAIL" : "ok", fails, first_start, first_speech, end_at, long_end_at, false_starts);
    return fails ? 1 : 0;
}
