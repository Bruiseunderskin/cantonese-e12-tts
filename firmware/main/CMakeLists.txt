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
    "wifi_m0.c"
    "bench_fixtures.c"
    "speed_bench.c"
    "api_status.c"
)

idf_component_register(
    SRCS ${APP_SRCS} ${VENDOR_SRCS}
    INCLUDE_DIRS "." "${VENDOR_DIR}"
    REQUIRES
        esp_driver_i2s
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
)

# Fixed M0 flags: -O2 via sdkconfig; fast-math macro is per-TU, not global -ffast-math.
target_compile_definitions(${COMPONENT_LIB} PRIVATE SNT_NANO_FAST_MATH=1)
set(SPEED_BENCH_MODE 1 CACHE STRING "Speed bench mode: 1 null/c1/api, 2 null/c0/api, 3 null/wifi-off, 4 i2s whole, 5 i2s clause")
if(M0_PROF)
    target_compile_definitions(${COMPONENT_LIB} PRIVATE SNT_NANO_PROF=1 M0_BUILD_PROF=1 SPEED_BENCH_MODE=1)
else()
    target_compile_definitions(${COMPONENT_LIB} PRIVATE M0_BUILD_PROF=0 SPEED_BENCH_MODE=${SPEED_BENCH_MODE})
endif()
