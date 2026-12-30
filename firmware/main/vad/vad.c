/* Stage 3 energy VAD + endpointing (pure C). */
#include "vad.h"
#include <math.h>
#include <string.h>

void vad_init(vad_t *v, int sample_rate, int silence_ms, int max_ms) {
    memset(v, 0, sizeof(*v));
    v->sample_rate = sample_rate;
    v->frame_ms = VAD_FRAME_SAMPLES * 1000 / sample_rate;
    v->silence_ms = silence_ms > 0 ? silence_ms : 600;
    v->max_ms = max_ms > 0 ? max_ms : 12000;
    v->start_margin_db = 9.0f;
    v->end_margin_db = 5.0f;
    v->noise_db = -50.0f;
    v->peak_db = -120.0f;
}

void vad_reset(vad_t *v) {
    v->fill = 0;
    v->speech = 0;
    v->onset_count = 0;
    v->silence_acc = 0;
    v->utterance_ms = 0;
    v->frames_since_end = 0;
    v->noise_db = -50.0f;
    v->peak_db = -120.0f;
    v->last_db = -120.0f;
}

bool vad_in_speech(const vad_t *v) { return v->speech != 0; }
float vad_last_db(const vad_t *v) { return v->last_db; }

static vad_event_t process_frame(vad_t *v, const int16_t *frame) {
    double acc = 0.0;
    for (int i = 0; i < VAD_FRAME_SAMPLES; i++) {
        double x = (double)frame[i] / 32768.0;
        acc += x * x;
    }
    float rms = (float)sqrt(acc / VAD_FRAME_SAMPLES);
    float db = 20.0f * log10f(rms + 1e-6f);
    v->last_db = db;
    if (db > v->peak_db) v->peak_db = db;
    float start_thr = v->noise_db + v->start_margin_db;
    if (start_thr < -45.0f) start_thr = -45.0f;
    float end_thr = v->noise_db + v->end_margin_db;
    if (end_thr < -48.0f) end_thr = -48.0f;
    if (!v->speech) {
        if (db < v->noise_db + 12.0f) {
            v->noise_db = 0.97f * v->noise_db + 0.03f * db;
            if (v->noise_db < -75.0f) v->noise_db = -75.0f;
            if (v->noise_db > -25.0f) v->noise_db = -25.0f;
        }
        if (db > start_thr) {
            v->onset_count++;
        } else {
            v->onset_count = 0;
        }
        if (v->onset_count >= 2) {
            v->speech = 1;
            v->onset_count = 0;
            v->silence_acc = 0;
            v->utterance_ms = v->frame_ms;
            v->frames_since_end = 0;
            v->peak_db = db;
            return VAD_EV_SPEECH_START;
        }
        return VAD_EV_NONE;
    }
    v->utterance_ms += v->frame_ms;
    if (db < end_thr) v->silence_acc += v->frame_ms;
    else v->silence_acc = 0;
    if (v->silence_acc >= v->silence_ms || v->utterance_ms >= v->max_ms) {
        v->speech = 0;
        v->onset_count = 0;
        v->silence_acc = 0;
        v->frames_since_end = 0;
        v->utterances++;
        return VAD_EV_SPEECH_END;
    }
    return VAD_EV_SPEECH;
}

vad_event_t vad_push(vad_t *v, const int16_t *samples, int n, float *db_out) {
    vad_event_t ev = VAD_EV_NONE;
    int pos = 0;
    while (pos < n) {
        int space = VAD_FRAME_SAMPLES - v->fill;
        int take = n - pos; if (take > space) take = space;
        memcpy(v->frame + v->fill, samples + pos, (size_t)take * sizeof(int16_t));
        v->fill += take; pos += take;
        if (v->fill == VAD_FRAME_SAMPLES) {
            ev = process_frame(v, v->frame);
            v->fill = 0;
        }
    }
    if (db_out) *db_out = v->last_db;
    return ev;
}
