#include "config.h"
#include "globals.h"
#include "logger.h"
#include "streaming.h"

#include <wups.h>
#include <wups/storage.h>

WUPS_PLUGIN_NAME("Screen Streaming");
WUPS_PLUGIN_DESCRIPTION("Streams the Gamepad/TV screen as JPEG over UDP to the Wii U Stream Client (PC).");
WUPS_PLUGIN_VERSION("v0.2-aroma");
WUPS_PLUGIN_AUTHOR("Maschell (Aroma port)");
WUPS_PLUGIN_LICENSE("GPL");

// Necessario para sockets (devoptab)
WUPS_USE_WUT_DEVOPTAB();

WUPS_USE_STORAGE("screenstreaming"); // id unico para o storage

INITIALIZE_PLUGIN() {
    LoadConfigFromStorage();

    WUPSConfigAPIOptionsV1 configOptions = {.name = "Screen Streaming"};
    if (WUPSConfigAPI_Init(configOptions, ConfigMenuOpenedCallback, ConfigMenuClosedCallback) != WUPSCONFIG_API_RESULT_SUCCESS) {
        LOG_ERR("Failed to init the config api");
    }
}

DEINITIALIZE_PLUGIN() {
    StreamingStop();
}

ON_APPLICATION_START() {
    gAppForeground = true;
    StreamingStart();
}

ON_ACQUIRED_FOREGROUND() {
    gAppForeground = true;
}

ON_RELEASE_FOREGROUND() {
    gAppForeground = false;
}

ON_APPLICATION_ENDS() {
    gAppForeground = false;
    StreamingStop();
}
