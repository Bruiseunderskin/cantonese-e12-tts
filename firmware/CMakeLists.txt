# Stage 2 ESP-IDF project (official ESP-IDF v6.1, target esp32s3)
cmake_minimum_required(VERSION 3.16)

set(M0_PROF 0 CACHE BOOL "Build snt_nano.c with SNT_NANO_PROF=1 (profiling build only)")

include($ENV{IDF_PATH}/tools/cmake/project.cmake)
project(cantonese-e12-s3)
