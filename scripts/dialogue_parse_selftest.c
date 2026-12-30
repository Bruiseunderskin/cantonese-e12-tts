/* Host test for firmware/main/dialogue/dialogue_parse.{h,c} (pure C). */
#include <stdio.h>
#include <string.h>
#include "dialogue_parse.h"

static char g_sent[32][512];
static int g_nsent;
static void on_sent(const char *s, void *user) {
    (void)user;
    if (g_nsent < 32) { strncpy(g_sent[g_nsent], s, 511); g_sent[g_nsent][511] = 0; g_nsent++; }
}
static int check(int cond, const char *what) {
    if (!cond) { fprintf(stderr, "FAIL: %s\n", what); return 1; }
    return 0;
}
int main(void) {
    int fails = 0;
    char esc[256], back[256], json[1024];
    dlg_json_escape(esc, sizeof(esc), "a\"b\\c\n\t");
    fails += check(strcmp(esc, "a\\\"b\\\\c\\n\\t") == 0, "json escape");
    snprintf(json, sizeof(json), "{\"x\":\"%s\"}", esc);
    fails += check(dlg_json_extract_string(json, "x", back, sizeof(back)) > 0 && strcmp(back, "a\"b\\c\n\t") == 0, "json roundtrip");

    const char *line = "data: {\"choices\":[{\"delta\":{\"content\":\"\\u4f60\\u597d\\ud83d\\ude00\\n\\\"x\\\"\"}}]}";
    int done = 0; char content[256];
    int r = dlg_sse_line(line, content, sizeof(content), &done);
    fails += check(r == 1 && !done && strcmp(content, "\xE4\xBD\xA0\xE5\xA5\xBD\xF0\x9F\x98\x80\n\"x\"") == 0, "sse extract + unicode/surrogate");
    r = dlg_sse_line("data: [DONE]", content, sizeof(content), &done);
    fails += check(r == 2 && done == 1, "sse done");
    r = dlg_sse_line(": keepalive", content, sizeof(content), &done);
    fails += check(r == 0 && done == 0, "sse ignore");
    r = dlg_sse_line("data: {\"choices\":[{\"delta\":{\"role\":\"assistant\"}}]}", content, sizeof(content), &done);
    fails += check(r == 0 && done == 0, "sse role-only ignored");

    char buf[256]; size_t len = 0; g_nsent = 0;
    dlg_sentence_feed(buf, &len, sizeof(buf), "\xE4\xBB\x8A\xE6\x97\xA5\xE5\xA4\xA9\xE6\xB0\xA3", on_sent, NULL);
    fails += check(g_nsent == 0, "no premature sentence");
    dlg_sentence_feed(buf, &len, sizeof(buf), "\xE5\xA5\xBD\xE5\xA5\xBD\xE3\x80\x82\xE6\x88\x91\xE5\x93\x8B", on_sent, NULL); /* 好好。我哋 */
    fails += check(g_nsent == 1 && strcmp(g_sent[0], "今日天氣好好。") == 0, "sentence split '。'");
    dlg_sentence_feed(buf, &len, sizeof(buf), "\xE5\x8E\xBB\xE9\xA3\xB2\xE8\x8C\xB6\xEF\xBC\x81""bye.", on_sent, NULL); /* 去飲茶！bye. */
    fails += check(g_nsent == 3 && strcmp(g_sent[1], "我哋去飲茶！") == 0 && strcmp(g_sent[2], "bye.") == 0, "sentence split '！' + ascii '.'");
    dlg_sentence_flush(buf, &len, on_sent, NULL);
    fails += check(g_nsent == 3 && len == 0, "flush empty");

    /* overflow without punctuation must flush, never drop */
    char sbuf[16]; size_t slen = 0; g_nsent = 0;
    char big[80]; memset(big, 'a', sizeof(big)); big[sizeof(big) - 1] = 0;
    dlg_sentence_feed(sbuf, &slen, sizeof(sbuf), big, on_sent, NULL);
    dlg_sentence_flush(sbuf, &slen, on_sent, NULL);
    size_t total = 0; for (int i = 0; i < g_nsent; i++) total += strlen(g_sent[i]);
    fails += check(g_nsent >= 4 && total == strlen(big), "overflow flushes without drop");

    if (fails) { printf("dialogue_parse_selftest failures=%d\n", fails); return 1; }
    printf("dialogue_parse_selftest_ok checks=12 sentences=%d overflow_chunks=%d\n", g_nsent, g_nsent);
    return 0;
}
