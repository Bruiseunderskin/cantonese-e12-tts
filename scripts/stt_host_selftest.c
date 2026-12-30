/* Host parity test for firmware STT C modules (features + model + decode).
 * Built with clang/gcc, not part of the ESP-IDF build.
 * Usage: stt_host_selftest wave.f32 model.bin stt_lm.bin out_prefix */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "stt_features.h"
#include "stt_model.h"
#include "stt_decode.h"

static unsigned char *read_file(const char *path, size_t *len) {
    FILE *f = fopen(path, "rb");
    if (!f) { fprintf(stderr, "open failed: %s\n", path); return NULL; }
    fseek(f, 0, SEEK_END); long n = ftell(f); fseek(f, 0, SEEK_SET);
    unsigned char *b = (unsigned char *)malloc((size_t)n);
    if (!b) { fclose(f); return NULL; }
    if (fread(b, 1, (size_t)n, f) != (size_t)n) { fclose(f); free(b); return NULL; }
    fclose(f); *len = (size_t)n; return b;
}

int main(int argc, char **argv) {
    if (argc != 5) { fprintf(stderr, "usage: %s wave.f32 model.bin lm.bin out_prefix\n", argv[0]); return 2; }
    size_t wlen = 0, mlen = 0, lmlen = 0;
    float *wave = (float *)read_file(argv[1], &wlen);
    unsigned char *model_blob = read_file(argv[2], &mlen);
    unsigned char *lm_blob = read_file(argv[3], &lmlen);
    if (!wave || !model_blob || !lm_blob) return 2;
    int nsamp = (int)(wlen / sizeof(float));
    const stt_model_header_t *h = (const stt_model_header_t *)model_blob;
    float mean, std;
    memcpy(&mean, &h->input_mean_bits, sizeof(float));
    memcpy(&std, &h->input_std_bits, sizeof(float));
    printf("header magic=0x%08x params=%u mean=%.4f std=%.4f\n", h->magic, h->total_params, mean, std);

    size_t ws_bytes = stt_model_workspace_bytes();
    void *ws = malloc(ws_bytes);
    stt_model_t *model = stt_model_create(ws, ws_bytes);
    int rc = stt_model_bind(model, model_blob, mlen);
    printf("model_bind rc=%d workspace=%zu\n", rc, ws_bytes);
    if (rc != 0) return 3;
    stt_lm_t lm;
    rc = stt_lm_bind(&lm, lm_blob, lmlen);
    printf("lm_bind rc=%d syllables=%u phrases=%u bigrams=%u\n", rc, lm.h->n_syllables, lm.h->n_phrases, lm.h->n_bigrams);
    if (rc != 0) return 4;

    stt_features_t *feat = (stt_features_t *)calloc(1, sizeof(stt_features_t));
    stt_features_init(feat, mean, std);
    const int max_frames = nsamp / STT_FEAT_HOP + 8;
    float *mels = (float *)malloc((size_t)max_frames * STT_FEAT_MELS * sizeof(float));
    int nmel = 0;
    stt_ctc_state_t ctc; stt_ctc_reset(&ctc);
    char logits_path[512], mel_path[512], tok_path[512], text_path[512];
    snprintf(logits_path, sizeof(logits_path), "%s_logits.bin", argv[4]);
    snprintf(mel_path, sizeof(mel_path), "%s_mel.bin", argv[4]);
    snprintf(tok_path, sizeof(tok_path), "%s_tokens.txt", argv[4]);
    snprintf(text_path, sizeof(text_path), "%s_text.txt", argv[4]);
    FILE *fl = fopen(logits_path, "wb"), *ft = fopen(tok_path, "w");
    int n_enc_frames = 0;
    float frames[4 * STT_FEAT_MELS];
    for (int off = 0; off < nsamp; off += 160) {
        int n = nsamp - off; if (n > 160) n = 160;
        int got = stt_features_push(feat, wave + off, n, frames, 4);
        for (int g = 0; g < got; g++) {
            memcpy(mels + (size_t)nmel * STT_FEAT_MELS, frames + (size_t)g * STT_FEAT_MELS,
                   STT_FEAT_MELS * sizeof(float));
            stt_logits_t lg;
            if (stt_model_push_mel(model, mels + (size_t)nmel * STT_FEAT_MELS, &lg)) {
                fwrite(&lg, sizeof(lg), 1, fl);
                stt_ctc_push_frame(&ctc, &lg);
                n_enc_frames++;
            }
            nmel++;
        }
    }
    {
        stt_logits_t lg;
        while (stt_model_flush(model, &lg)) {
            fwrite(&lg, sizeof(lg), 1, fl);
            stt_ctc_push_frame(&ctc, &lg);
            n_enc_frames++;
        }
    }
    fclose(fl);
    FILE *fm = fopen(mel_path, "wb");
    fwrite(mels, sizeof(float), (size_t)nmel * STT_FEAT_MELS, fm); fclose(fm);
    stt_ctc_finalize(&ctc);
    printf("mels=%d enc_frames=%d tokens=%d overflow=%d\n", nmel, n_enc_frames, ctc.n, ctc.overflow);
    for (int i = 0; i < ctc.n; i++) {
        fprintf(ft, "%c %s %.6f %d\n", ctc.toks[i].type == STT_TOKEN_SYLLABLE ? 'S' : 'E',
                ctc.toks[i].value, ctc.toks[i].conf, ctc.toks[i].aux_agree);
    }
    fclose(ft);

    size_t dws = stt_decode_workspace_bytes();
    void *dws_buf = malloc(dws);
    stt_decode_result_t res;
    rc = stt_decode_tokens(&lm, ctc.toks, ctc.n, dws_buf, &res);
    printf("decode rc=%d text=\"%s\" english=\"%s\" cov=%.4f conf=%.4f unknown=%d\n",
           rc, res.text, res.english, res.lexical_coverage, res.confidence, res.unknown_count);
    FILE *fo = fopen(text_path, "w");
    fprintf(fo, "%s\n", res.text); fclose(fo);

    /* Fixed lexical decode check: nei5 hou2 -> 你好 */
    stt_token_t fixed[2]; memset(fixed, 0, sizeof(fixed));
    fixed[0].type = STT_TOKEN_SYLLABLE; strcpy(fixed[0].value, "nei5"); fixed[0].conf = 1.0f;
    fixed[1].type = STT_TOKEN_SYLLABLE; strcpy(fixed[1].value, "hou2"); fixed[1].conf = 1.0f;
    stt_decode_result_t fres;
    stt_decode_tokens(&lm, fixed, 2, dws_buf, &fres);
    printf("fixed_decode text=\"%s\" cov=%.4f\n", fres.text, fres.lexical_coverage);
    const char *cmd = stt_match_local_command(fres.text);
    printf("fixed_cmd=%s\n", cmd ? cmd : "none");
    const char *cmd2 = stt_match_local_command("停");
    printf("stop_cmd=%s\n", cmd2 ? cmd2 : "none");

    /* Ambiguous multi-syllable lexical decode parity (beam width 8 in both). */
    const char *amb[] = {"nei5","hou2","gam1","jat6","tin1","hei3","hou2","hou2",
                         "ngo5","dei6","heoi3","jam2","caa4"};
    int namb = (int)(sizeof(amb) / sizeof(amb[0]));
    stt_token_t ambig[16]; memset(ambig, 0, sizeof(ambig));
    for (int i = 0; i < namb; i++) {
        ambig[i].type = STT_TOKEN_SYLLABLE;
        strncpy(ambig[i].value, amb[i], sizeof(ambig[i].value) - 1);
        ambig[i].conf = 1.0f;
    }
    stt_decode_result_t ares; memset(&ares, 0, sizeof(ares));
    stt_decode_tokens(&lm, ambig, namb, dws_buf, &ares);
    printf("ambig_decode text=\"%s\" cov=%.4f score=%.6f\n", ares.text, ares.lexical_coverage, ares.score);

    /* Long run (80 syllables) exercises STT_MAX_SYLLABLES=96 (no silent drop). */
    stt_token_t longt[80]; memset(longt, 0, sizeof(longt));
    for (int i = 0; i < 80; i++) {
        longt[i].type = STT_TOKEN_SYLLABLE;
        strcpy(longt[i].value, "ai3");
        longt[i].conf = 1.0f;
    }
    stt_decode_result_t lres; memset(&lres, 0, sizeof(lres));
    rc = stt_decode_tokens(&lm, longt, 80, dws_buf, &lres);
    printf("long_decode rc=%d text_len=%zu syllables=%d\n", rc, strlen(lres.text), lres.n_syllables);

    free(dws_buf); free(mels); free(feat); free(ws); free(wave); free(model_blob); free(lm_blob);
    return 0;
}
