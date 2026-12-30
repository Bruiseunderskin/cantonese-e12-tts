set(VENDOR_DIR "${CMAKE_CURRENT_LIST_DIR}/../vendor/sanotts")

set(VENDOR_SRCS
    "${VENDOR_DIR}/snt_nano.c"
    "${VENDOR_DIR}/snt_kernels_esp32s3.c"
    "${VENDOR_DIR}/snt_kernels_ref.c"
    "${VENDOR_DIR}/snt_matvec_esp32s3_asm.c"
    "${VENDOR_DIR}/sanotts_model_data.c"
    "${VENDOR_DIR}/sanotts_golden.c"
)

set(APP_SRCS
    "app_main.c"
    "snt_port_idf.c"
    "model_partition.c"
    "wifi_m0.c"
    "m0_bench.c"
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
)

# Runtime-specific fast-math macro (never a global -ffast-math).
target_compile_definitions(${COMPONENT_LIB} PRIVATE SNT_NANO_FAST_MATH=1)
if(M0_PROF)
    target_compile_definitions(${COMPONENT_LIB} PRIVATE SNT_NANO_PROF=1 M0_BUILD_PROF=1)
else()
    target_compile_definitions(${COMPONENT_LIB} PRIVATE M0_BUILD_PROF=0)
endif()
