#pragma once

#include <wups/config.h>

#define ENABLED_CONFIG_STRING    "enabled"
#define SCREEN_CONFIG_STRING     "screen"
#define RESOLUTION_CONFIG_STRING "resolution"
#define ENCODERS_CONFIG_STRING   "encoders"
#define PRIORITY_CONFIG_STRING   "priority"

WUPSConfigAPICallbackStatus ConfigMenuOpenedCallback(WUPSConfigCategoryHandle rootHandle);

void ConfigMenuClosedCallback();

// Le (ou cria com o padrao) os valores salvos no storage. Chamar no INITIALIZE_PLUGIN.
void LoadConfigFromStorage();
