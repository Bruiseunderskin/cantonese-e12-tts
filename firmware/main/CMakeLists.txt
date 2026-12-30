set(VENDOR_DIR "${CMAKE_CURRENT_LIST_DIR}/../vendor/sanotts")
set(VENDOR_SRCS
    "${VENDOR_DIR}/snt_nano.c"
    "${VENDOR_DIR}/snt_kernels_esp32s3.c"
    "${VENDOR_DIR}/snt_kernels_ref.c"
    "${VENDOR_DIR}/snt_matvec_esp32s3_asm.c"
)
set(APP_SRCS
    "app_main.c"
    "snt_port_idf.c"
    "model_partition.c"
    "wifi_ctrl.c"
    "log_ring.c"
    "normalize.c"
    "dict.c"
    "g2p.c"
    "pcm_ring.c"
    "audio_out.c"
    "tts.c"
    "control.c"
    "bench.c"
    "m0_stt_probe.c"
    "web.c"
)
idf_component_register(
    SRCS ${APP_SRCS} ${VENDOR_SRCS}
    INCLUDE_DIRS "." "${VENDOR_DIR}"
    REQUIRES
        esp_driver_i2s
        esp_driver_usb_serial_jtag
        esp_http_server
        esp_wifi
        esp_netif
        esp_event
        nvs_flash
        esp_psram
        esp_partition
        spi_flash
        mbedtls
        esp_timer
        esp_hw_support
        esp_system
        lwip
        bootloader_support
        app_update
)
target_compile_definitions(${COMPONENT_LIB} PRIVATE SNT_NANO_FAST_MATH=1)
