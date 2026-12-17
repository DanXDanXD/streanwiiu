#include "config.h"
#include "globals.h"
#include "logger.h"

#include <wups/config/WUPSConfigItemBoolean.h>
#include <wups/config/WUPSConfigItemMultipleValues.h>
#include <wups/storage.h>

#include <string_view>

static void boolItemChanged(ConfigItemBoolean *item, bool newValue) {
    if (!item || !item->identifier) {
        return;
    }
    if (std::string_view(ENABLED_CONFIG_STRING) == item->identifier) {
        gEnabled = newValue;
    } else {
        return;
    }
    WUPSStorageError err;
    if ((err = WUPSStorageAPI::Store(item->identifier, newValue)) != WUPS_STORAGE_ERROR_SUCCESS) {
        LOG_ERR("Failed to store \"%s\": %s (%d)", item->identifier, WUPSStorageAPI_GetStatusStr(err), err);
    }
}

static void multiItemChanged(ConfigItemMultipleValues *item, uint32_t newValue) {
    if (!item || !item->identifier) {
        return;
    }
    if (std::string_view(SCREEN_CONFIG_STRING) == item->identifier) {
        gScreen = newValue;
    } else if (std::string_view(RESOLUTION_CONFIG_STRING) == item->identifier) {
        gResolution = newValue;
    } else if (std::string_view(ENCODERS_CONFIG_STRING) == item->identifier) {
        gEncoderThreads = newValue;
    } else if (std::string_view(PRIORITY_CONFIG_STRING) == item->identifier) {
        gEncoderPriority = newValue;
    } else {
        return;
    }
    WUPSStorageError err;
    if ((err = WUPSStorageAPI::Store(item->identifier, newValue)) != WUPS_STORAGE_ERROR_SUCCESS) {
        LOG_ERR("Failed to store \"%s\": %s (%d)", item->identifier, WUPSStorageAPI_GetStatusStr(err), err);
    }
}

WUPSConfigAPICallbackStatus ConfigMenuOpenedCallback(WUPSConfigCategoryHandle rootHandle) {
    try {
        WUPSConfigCategory root = WUPSConfigCategory(rootHandle);

        root.add(WUPSConfigItemBoolean::Create(ENABLED_CONFIG_STRING,
                                               "Streaming enabled",
                                               DEFAULT_ENABLED, gEnabled,
                                               &boolItemChanged));

        constexpr WUPSConfigItemMultipleValues::ValuePair screenMap[] = {
                {STREAMING_SCREEN_DRC, "Gamepad"},
                {STREAMING_SCREEN_TV, "TV"},
                {STREAMING_SCREEN_AUTO, "Auto (Gamepad, else TV)"},
        };
        root.add(WUPSConfigItemMultipleValues::CreateFromValue(SCREEN_CONFIG_STRING,
                                                               "Screen to stream",
                                                               DEFAULT_SCREEN, gScreen,
                                                               screenMap,
                                                               &multiItemChanged));

        constexpr WUPSConfigItemMultipleValues::ValuePair resolutionMap[] = {
                {STREAMING_RESOLUTION_240P, "240p (320x180)"},
                {STREAMING_RESOLUTION_360P, "360p (640x360)"},
                {STREAMING_RESOLUTION_480P, "480p (854x480)"},
        };
        root.add(WUPSConfigItemMultipleValues::CreateFromValue(RESOLUTION_CONFIG_STRING,
                                                               "Streaming resolution",
                                                               DEFAULT_RESOLUTION, gResolution,
                                                               resolutionMap,
                                                               &multiItemChanged));

        constexpr WUPSConfigItemMultipleValues::ValuePair encodersMap[] = {
                {1, "1 (game first)"},
                {2, "2 (faster stream)"},
        };
        root.add(WUPSConfigItemMultipleValues::CreateFromValue(ENCODERS_CONFIG_STRING,
                                                               "Encoder threads (next app start)",
                                                               DEFAULT_ENCODER_THREADS, gEncoderThreads,
                                                               encodersMap,
                                                               &multiItemChanged));

        constexpr WUPSConfigItemMultipleValues::ValuePair priorityMap[] = {
                {STREAMING_PRIORITY_GAME_FIRST, "Game first (low FPS in heavy games)"},
                {STREAMING_PRIORITY_BALANCED, "Balanced"},
                {STREAMING_PRIORITY_STREAM_FIRST, "Stream first (may slow the game)"},
        };
        root.add(WUPSConfigItemMultipleValues::CreateFromValue(PRIORITY_CONFIG_STRING,
                                                               "Encoder priority (next app start)",
                                                               DEFAULT_ENCODER_PRIORITY, gEncoderPriority,
                                                               priorityMap,
                                                               &multiItemChanged));
    } catch (std::exception &e) {
        OSReport("[ScreenStreaming] Exception: %s\n", e.what());
        return WUPSCONFIG_API_CALLBACK_RESULT_ERROR;
    }
    return WUPSCONFIG_API_CALLBACK_RESULT_SUCCESS;
}

void ConfigMenuClosedCallback() {
    WUPSStorageError err;
    if ((err = WUPSStorageAPI::SaveStorage()) != WUPS_STORAGE_ERROR_SUCCESS) {
        LOG_ERR("Failed to save storage: %s (%d)", WUPSStorageAPI_GetStatusStr(err), err);
    }
}

void LoadConfigFromStorage() {
    WUPSStorageError err;
    if ((err = WUPSStorageAPI::GetOrStoreDefault(ENABLED_CONFIG_STRING, gEnabled, static_cast<bool>(DEFAULT_ENABLED))) != WUPS_STORAGE_ERROR_SUCCESS) {
        LOG_ERR("Failed to get or create \"%s\": %s (%d)", ENABLED_CONFIG_STRING, WUPSStorageAPI_GetStatusStr(err), err);
    }
    if ((err = WUPSStorageAPI::GetOrStoreDefault(SCREEN_CONFIG_STRING, gScreen, static_cast<uint32_t>(DEFAULT_SCREEN))) != WUPS_STORAGE_ERROR_SUCCESS) {
        LOG_ERR("Failed to get or create \"%s\": %s (%d)", SCREEN_CONFIG_STRING, WUPSStorageAPI_GetStatusStr(err), err);
    }
    if ((err = WUPSStorageAPI::GetOrStoreDefault(RESOLUTION_CONFIG_STRING, gResolution, static_cast<uint32_t>(DEFAULT_RESOLUTION))) != WUPS_STORAGE_ERROR_SUCCESS) {
        LOG_ERR("Failed to get or create \"%s\": %s (%d)", RESOLUTION_CONFIG_STRING, WUPSStorageAPI_GetStatusStr(err), err);
    }
    if ((err = WUPSStorageAPI::GetOrStoreDefault(ENCODERS_CONFIG_STRING, gEncoderThreads, static_cast<uint32_t>(DEFAULT_ENCODER_THREADS))) != WUPS_STORAGE_ERROR_SUCCESS) {
        LOG_ERR("Failed to get or create \"%s\": %s (%d)", ENCODERS_CONFIG_STRING, WUPSStorageAPI_GetStatusStr(err), err);
    }
    if ((err = WUPSStorageAPI::GetOrStoreDefault(PRIORITY_CONFIG_STRING, gEncoderPriority, static_cast<uint32_t>(DEFAULT_ENCODER_PRIORITY))) != WUPS_STORAGE_ERROR_SUCCESS) {
        LOG_ERR("Failed to get or create \"%s\": %s (%d)", PRIORITY_CONFIG_STRING, WUPSStorageAPI_GetStatusStr(err), err);
    }
    if ((err = WUPSStorageAPI::SaveStorage()) != WUPS_STORAGE_ERROR_SUCCESS) {
        LOG_ERR("Failed to save storage: %s (%d)", WUPSStorageAPI_GetStatusStr(err), err);
    }

    // Valores invalidos no arquivo de storage -> volta ao padrao.
    if (gScreen > STREAMING_SCREEN_AUTO) {
        gScreen = DEFAULT_SCREEN;
    }
    if (gEncoderPriority > STREAMING_PRIORITY_STREAM_FIRST) {
        gEncoderPriority = DEFAULT_ENCODER_PRIORITY;
    }
    if (gEncoderThreads < 1 || gEncoderThreads > MAX_ENCODER_THREADS) {
        gEncoderThreads = DEFAULT_ENCODER_THREADS;
    }
    if (gResolution < STREAMING_RESOLUTION_240P || gResolution > STREAMING_RESOLUTION_480P) {
        gResolution = DEFAULT_RESOLUTION;
    }
}
