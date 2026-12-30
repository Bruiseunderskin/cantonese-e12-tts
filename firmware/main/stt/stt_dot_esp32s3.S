/* ESP32-S3 PIE int8 dot product kernel.
 * Adapted from Espressif esp-dsp dsps_dp_s8_aes3.S (Apache-2.0). */
	.text
	.align 4
	.global stt_dot_s8
	.type stt_dot_s8, @function
/* int32_t stt_dot_s8(const int8_t *w, const int8_t *x, int n); n % 16 == 0 */
stt_dot_s8:
	entry a1, 32
	movi.n a14, 0
	wur.accx_0 a14
	wur.accx_1 a14
	srli a4, a4, 4
	ee.vld.128.ip q0, a2, 16
	ee.vld.128.ip q1, a3, 16
	loopnez a4, .Lstt_dot_s8_loop
		ee.vmulas.s8.accx.ld.ip q1, a3, 16, q0, q1
		ee.vld.128.ip q0, a2, 16
.Lstt_dot_s8_loop:
	rur.accx_0 a2
	retw.n
	.size stt_dot_s8, .-stt_dot_s8
