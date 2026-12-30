/* Stage 2 full firmware: on-device G2P, Core0/Core1 split, serial/API/web, clause streaming. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "audio_out.h"
#include "bench.h"
#include "config.h"
#include "control.h"
#include "dialogue.h"
#include "dict.h"
#include "driver/usb_serial_jtag.h"
#include "esp_chip_info.h"
#include "esp_flash.h"
#include "esp_heap_caps.h"
#include "esp_idf_version.h"
#include "esp_log.h"
#include "esp_ota_ops.h"
#include "esp_partition.h"
#include "esp_psram.h"
#include "esp_system.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "g2p.h"
#include "log_ring.h"
#include "m0_stt_probe.h"
#include "model_format.h"
#include "model_partition.h"
#include "secrets_wifi.h"
#include "stt.h"
#include "stt_vocab_v1.h"
#include "tts.h"
#include "wifi_ctrl.h"
#include "web.h"

static const char *TAG = "[BOOT]";
static const char *TAG_ERR = "[ERROR]";
static model_blob_t s_model;
static bool s_serial_driver;

typedef struct { uint32_t magic, version, model_version, token_version, dict_format, dict_version, flags; uint8_t dict_sha[16]; uint8_t reserved[12]; } meta_rec_t;
#define META_MAGIC 0x4D455441u

static void log_hw(void) {
    esp_chip_info_t chip; esp_chip_info(&chip);
    uint32_t flash = 0; esp_flash_get_size(NULL, &flash);
    size_t psram = esp_psram_is_initialized() ? esp_psram_get_size() : 0;
    log_emit(TAG, LOG_INFO, "idf=%s target=%s reset_reason=%d heap_free=%u heap_largest=%u psram=%u",
             esp_get_idf_version(), CONFIG_IDF_TARGET, (int)esp_reset_reason(),
             (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT),
             (unsigned)heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT), (unsigned)psram);
    log_emit(TAG, LOG_INFO, "chip=esp32s3 cores=%d rev=%d cpu=%dMHz flash=%luMB pins bclk=%d ws=%d dout=%d volume=%d",
             chip.cores, chip.revision, 240, (unsigned long)(flash >> 20), CFG_I2S_BCLK, CFG_I2S_LRC, CFG_I2S_DOUT, CFG_VOLUME_DEFAULT);
}

static void meta_check(void) {
    const esp_partition_t *p = esp_partition_find_first(ESP_PARTITION_TYPE_DATA, 0x40, "meta");
    if (!p) { log_emit(TAG_ERR, LOG_ERROR, "meta partition missing"); return; }
    meta_rec_t rec; memset(&rec, 0, sizeof(rec));
    esp_partition_read(p, 0, &rec, sizeof(rec));
    const g2p_dict_header_t *dh = dict_header();
    bool match = rec.magic == META_MAGIC && rec.version == 1 && rec.model_version == s_model.model_version &&
                 rec.token_version == s_model.token_version && rec.dict_format == G2P_DICT_FORMAT_VERSION && dh;
    uint8_t sha[16] = {0};
    if (dh) memcpy(sha, dh->payload_sha256, 16);
    match = match && memcmp(rec.dict_sha, sha, 16) == 0;
    if (!match) {
        memset(&rec, 0, sizeof(rec));
        rec.magic = META_MAGIC; rec.version = 1; rec.model_version = s_model.model_version;
        rec.token_version = s_model.token_version; rec.dict_format = G2P_DICT_FORMAT_VERSION;
        rec.dict_version = G2P_DICT_FORMAT_VERSION; memcpy(rec.dict_sha, sha, 16);
        esp_err_t e = esp_partition_erase_range(p, 0, p->size);
        if (e == ESP_OK) e = esp_partition_write(p, 0, &rec, sizeof(rec));
        log_emit("[MEM]", LOG_INFO, "meta write=%s model_v=%lu dict_fmt=%u sha_pref_ok=1",
                 e == ESP_OK ? "ok" : "fail", (unsigned long)rec.model_version, (unsigned)rec.dict_format);
    } else {
        log_emit("[MEM]", LOG_INFO, "meta match=1 model_v=%lu dict_fmt=%u", (unsigned long)rec.model_version, (unsigned)rec.dict_format);
    }
}

static void ota_check(void) {
    const esp_partition_t *run = esp_ota_get_running_partition();
    esp_ota_img_states_t st = ESP_OTA_IMG_UNDEFINED;
    if (run && esp_ota_get_state_partition(run, &st) == ESP_OK) {
        if (st == ESP_OTA_IMG_PENDING_VERIFY) {
            esp_err_t e = esp_ota_mark_app_valid_cancel_rollback();
            log_emit(TAG, LOG_INFO, "ota rollback=validated partition=%s err=%s", run->label, esp_err_to_name(e));
        } else {
            log_emit(TAG, LOG_INFO, "ota rollback=enabled partition=%s state=%d", run->label, (int)st);
        }
    } else {
        log_emit(TAG, LOG_INFO, "ota rollback=enabled partition=%s state=unknown", run ? run->label : "?");
    }
}

static void print_g2p(const g2p_result_t *r) {
    printf("[G2P] chars=%d tokens=%d syllables=%d unknown=%d\n", r->input_codepoints, r->n_ids, r->syllables, r->unknown_total);
    printf("[G2P] jyutping=%s\n", r->jyutping);
    printf("[G2P] ids=");
    for (int i = 0; i < r->n_ids; i++) {
        printf("%ld%s", (long)r->ids[i], i + 1 == r->n_ids ? "" : ",");
        if ((i + 1) % 24 == 0 && i + 1 < r->n_ids) printf("\n       ");
    }
    printf("\n");
    if (r->unknown_unique) {
        printf("[G2P] unknown=");
        for (int i = 0; i < r->unknown_unique; i++) printf("%sU+%04lX", i ? "," : "", (unsigned long)r->unknown[i]);
        printf("\n");
    }
    fflush(stdout);
}

static void serial_handle(char *line) {
    char *arg = strchr(line, ' ');
    if (arg) { *arg++ = 0; while (*arg == ' ') arg++; }
    if (!strcmp(line, "help")) {
        printf("commands: help status mem sttprobe micprobe listen [stop] stt [status] chat <text> say <text> g2p <text> ids <id,id,...> stop volume [0-100] bench reset version model log level <error|warn|info|debug|none> wifi status|off\n");
    } else if (!strcmp(line, "status")) {
        control_log_status(); control_tick();
        printf("[BOOT] status_check wifi=%s ip=%s heap=%u psram=%u queue=%lu\n", wifi_ctrl_mode(), wifi_ctrl_ip(),
               (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT),
               (unsigned)heap_caps_get_free_size(MALLOC_CAP_SPIRAM), (unsigned long)control_queue_len());
    } else if (!strcmp(line, "sttprobe")) {
        if (control_is_busy()) printf("[STTPROBE] busy: stop playback/bench first\n");
        else m0_stt_probe_run();
    } else if (!strcmp(line, "micprobe")) {
        if (control_is_busy()) printf("[MICPROBE] busy: stop playback/bench first\n");
        else m0_mic_probe_run();
    } else if (!strcmp(line, "listen") || !strncmp(line, "listen ", 7)) {
        if (arg && !strcmp(arg, "stop")) { stt_stop_listen(); printf("[STT] stop requested\n"); }
        else if (stt_start_listen()) printf("[STT] listening (say something; VAD ends on silence; privacy: audio stays on device)\n");
        else printf("[STT] cannot listen: unavailable or busy (stop playback first)\n");
    } else if (!strcmp(line, "stt") || !strncmp(line, "stt ", 4)) {
        stt_log_status();
        char sbuf[1536]; stt_status_json(sbuf, sizeof(sbuf));
        printf("[STT] %s\n", sbuf);
    } else if ((!strcmp(line, "chat") || !strcmp(line, "dialogue")) && arg && *arg) {
        bool ok = dialogue_submit_text(arg);
        printf("[DLG] %s (configured=%d state=%s)\n", ok ? "submitted (text only)" : "rejected: busy/unconfigured",
               dialogue_llm_configured() ? 1 : 0, dialogue_state_name());
    } else if (!strcmp(line, "mem")) {
        control_log_mem();
        size_t ab = 0, ap = 0; tts_get_arena(&ab, &ap);
        printf("[MEM] heap_free=%u heap_min=%u psram_free=%u arena=%u peak=%u\n",
               (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT),
               (unsigned)heap_caps_get_minimum_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT),
               (unsigned)heap_caps_get_free_size(MALLOC_CAP_SPIRAM), (unsigned)ab, (unsigned)ap);
    } else if (!strcmp(line, "say") || !strncmp(line, "say ", 4)) {
        if (!arg || !*arg) { printf("usage: say <text>\n"); }
        else {
            uint32_t rid = 0; int c = 0, t = 0, u = 0;
            ctrl_err_t e = control_say_text(arg, CTRL_SRC_SERIAL, &rid, &c, &t, &u);
            if (e == CTRL_OK) printf("[TTS] accepted id=%lu clauses=%d tokens=%d unknown=%d\n", (unsigned long)rid, c, t, u);
            else if (e == CTRL_BUSY) printf("[TTS] busy: wait or run stop\n");
            else if (e == CTRL_TOO_LONG) printf("[TTS] too long for clause limits\n");
            else printf("[TTS] invalid input (UTF-8/empty/length)\n");
        }
    } else if (!strcmp(line, "g2p") || !strncmp(line, "g2p ", 4)) {
        if (!arg || !*arg) { printf("usage: g2p <text>\n"); }
        else {
            g2p_result_t *r = NULL; int rc = control_g2p_preview(arg, &r);
            if (rc == 0 && r) print_g2p(r); else printf("[G2P] error: %s\n", r && r->errmsg[0] ? r->errmsg : "invalid UTF-8/length");
            if (r) g2p_result_free(r);
        }
    } else if (!strcmp(line, "ids") || !strncmp(line, "ids ", 4)) {
        uint32_t rid = 0; int t = 0;
        if (!arg || !*arg) { printf("usage: ids 1,15,9,2\n"); }
        else {
            ctrl_err_t e = control_say_ids(arg, &rid, &t);
            if (e == CTRL_OK) printf("[TTS] ids accepted id=%lu tokens=%d\n", (unsigned long)rid, t);
            else if (e == CTRL_BUSY) printf("[TTS] busy\n");
            else printf("[TTS] invalid ids (0..130, max %d)\n", CFG_CLAUSE_MAX_IDS);
        }
    } else if (!strcmp(line, "stop")) {
        control_stop(); printf("[TTS] stopped\n");
    } else if (!strcmp(line, "volume") || !strncmp(line, "volume ", 7)) {
        if (!arg || !*arg) printf("[I2S] volume=%d\n", control_get_volume());
        else { int v = atoi(arg); if (v < 0 || v > 100) printf("usage: volume <0-100>\n"); else { control_set_volume(v); printf("[I2S] volume=%d\n", control_get_volume()); } }
    } else if (!strcmp(line, "bench")) {
        if (control_bench_start()) printf("[BENCH] started (5 sentences x %d runs, see log lines)\n", CFG_BENCH_RUNS);
        else printf("[BENCH] busy or already running\n");
    } else if (!strcmp(line, "reset")) {
        control_reset_stats(); printf("[BOOT] stats reset\n");
    } else if (!strcmp(line, "version")) {
        printf("[BOOT] fw=stage3-stt idf=%s model_v=%lu token_v=%lu dict_fmt=%u dict_bytes=%u stt_available=%d stt_vocab_v=%u llm_configured=%d\n",
               esp_get_idf_version(), (unsigned long)s_model.model_version, (unsigned long)s_model.token_version,
               G2P_DICT_FORMAT_VERSION, (unsigned)dict_bytes(), stt_available() ? 1 : 0,
               (unsigned)STT_VOCAB_VERSION, dialogue_llm_configured() ? 1 : 0);
    } else if (!strcmp(line, "model")) {
        printf("[MEM] model front=%u dec=%u hash_ok=%d format=%lu model=%lu tokens=%lu load_us=%lld\n",
               (unsigned)s_model.front_size, (unsigned)s_model.dec_size, s_model.hash_ok,
               (unsigned long)s_model.format_version, (unsigned long)s_model.model_version,
               (unsigned long)s_model.token_version, (long long)s_model.load_us);
        printf("[MEM] dict bytes=%u sha256_ok=1\n", (unsigned)dict_bytes());
    } else if (!strncmp(line, "log", 3)) {
        if (!strcmp(line, "log") || (arg && !strncmp(arg, "level", 5))) {
            char *v = arg && !strncmp(arg, "level", 5) ? arg + 5 : NULL; while (v && *v == ' ') v++;
            if (v && *v) { log_level_t l = log_parse_level(v); log_set_level(l); printf("[BOOT] log_level=%s\n", log_level_name(l)); }
            else printf("[BOOT] log_level=%s\n", log_level_name(LOG_INFO));
        } else printf("usage: log level <error|warn|info|debug|none>\n");
    } else if (!strncmp(line, "wifi", 4)) {
        if (arg && !strcmp(arg, "status")) printf("[BOOT] wifi mode=%s ip=%s\n", wifi_ctrl_mode(), wifi_ctrl_ip());
        else if (arg && !strcmp(arg, "off")) { wifi_ctrl_stop(); printf("[BOOT] wifi off\n"); }
        else printf("usage: wifi status | wifi off\n");
    } else if (*line) {
        printf("unknown command: %s (try help)\n", line);
    }
    fflush(stdout);
}

static void serial_loop(void) {
    usb_serial_jtag_driver_config_t cfg = USB_SERIAL_JTAG_DRIVER_CONFIG_DEFAULT();
    cfg.rx_buffer_size = 1024; cfg.tx_buffer_size = 1024;
    s_serial_driver = (usb_serial_jtag_driver_install(&cfg) == ESP_OK);
    log_emit(TAG, LOG_INFO, "serial driver=%d", s_serial_driver ? 1 : 0);
    printf("[BOOT] ready (type help)\n> "); fflush(stdout);
    static char line[CFG_MAX_INPUT_BYTES + 16]; size_t len = 0;
    uint8_t ch;
    for (;;) {
        control_tick();
        dialogue_tick();
        if (!s_serial_driver) { vTaskDelay(pdMS_TO_TICKS(20)); continue; }
        int n = usb_serial_jtag_read_bytes(&ch, 1, pdMS_TO_TICKS(20));
        if (n <= 0) continue;
        if (ch == '\r' || ch == '\n') {
            if (len > 0) { line[len] = 0; serial_handle(line); len = 0; printf("> "); fflush(stdout); }
            else { printf("\n> "); fflush(stdout); }
        } else if (ch == 0x08 || ch == 0x7F) {
            if (len > 0) len--;
        } else if (ch >= 0x20 && len + 1 < sizeof(line)) {
            line[len++] = (char)ch;
        }
    }
}

void app_main(void) {
    esp_log_level_set("*", ESP_LOG_INFO);
    esp_log_level_set("wifi", ESP_LOG_WARN); esp_log_level_set("wifi_init", ESP_LOG_WARN);
    esp_log_level_set("net80211", ESP_LOG_WARN); esp_log_level_set("pp", ESP_LOG_WARN);
    esp_log_level_set("esp_netif_handlers", ESP_LOG_WARN);
    log_init();
    printf("\n[BOOT] cantonese-e12-s3 stage2 m1-m5 firmware\n");
    fflush(stdout);
    log_hw();
    ota_check();
    if (model_partition_load(&s_model) != ESP_OK) { log_emit(TAG_ERR, LOG_ERROR, "model load failed; halted"); return; }
    if (g2p_init() != ESP_OK) { log_emit(TAG_ERR, LOG_ERROR, "dict load failed; halted"); return; }
    meta_check();
    char ip[32] = "0.0.0.0";
    if (!wifi_ctrl_start(BENCH_WIFI_SSID, BENCH_WIFI_PASSWORD, "cantonese-e12-s3", BENCH_AP_PASSWORD, ip, sizeof(ip))) {
        log_emit(TAG_ERR, LOG_ERROR, "wifi STA+AP fallback failed; continuing offline");
    }
    if (!tts_arena_alloc()) { log_emit(TAG_ERR, LOG_ERROR, "arena pool failed; halted"); return; }
    if (!audio_out_init()) { log_emit(TAG_ERR, LOG_ERROR, "audio init failed; halted"); return; }
    if (!tts_init()) { log_emit(TAG_ERR, LOG_ERROR, "tts init failed; halted"); return; }
    if (!stt_init()) log_emit(TAG_ERR, LOG_WARN, "stt unavailable (TTS unaffected; flash stt/stt_lm partitions to enable)");
    dialogue_init();
    web_start();
    log_emit(TAG, LOG_INFO, "boot complete wifi_mode=%s ip=%s heap_free=%u heap_min=%u psram_free=%u",
             wifi_ctrl_mode(), wifi_ctrl_ip(),
             (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT),
             (unsigned)heap_caps_get_minimum_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT),
             (unsigned)heap_caps_get_free_size(MALLOC_CAP_SPIRAM));
    serial_loop();
}
