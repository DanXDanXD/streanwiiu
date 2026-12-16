#pragma once

#include <coreinit/debug.h>

// Logs vao para o OSReport (visiveis com um leitor de logs UDP/serial).
// LOG_ERR sempre imprime; LOG_INFO so quando compilado com DEBUG=1.
#define LOG_TAG "[ScreenStreaming] "

#define LOG_ERR(FMT, ...) OSReport(LOG_TAG "ERROR: " FMT "\n", ##__VA_ARGS__)

#ifdef DEBUG
#define LOG_INFO(FMT, ...) OSReport(LOG_TAG FMT "\n", ##__VA_ARGS__)
#else
#define LOG_INFO(FMT, ...) \
    do {                   \
    } while (0)
#endif
