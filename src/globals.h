#pragma once

#include <stdint.h>

#define STREAMING_SCREEN_DRC 0u
#define STREAMING_SCREEN_TV  1u
#define STREAMING_SCREEN_AUTO 2u // Gamepad se o jogo desenhar nele; senao, TV

#define STREAMING_RESOLUTION_240P 1u // 320x180 (padrao)
#define STREAMING_RESOLUTION_360P 2u // 640x360
#define STREAMING_RESOLUTION_480P 3u // 854x480

#define DEFAULT_ENABLED    true
#define DEFAULT_SCREEN     STREAMING_SCREEN_DRC
#define DEFAULT_RESOLUTION STREAMING_RESOLUTION_240P
#define DEFAULT_ENCODER_THREADS 2u
#define MAX_ENCODER_THREADS     2u

#define STREAMING_PRIORITY_GAME_FIRST   0u // prioridade 31 (so usa CPU que o jogo deixa livre)
#define STREAMING_PRIORITY_BALANCED     1u // prioridade 22
#define STREAMING_PRIORITY_STREAM_FIRST 2u // prioridade 16 (igual ao jogo)
#define DEFAULT_ENCODER_PRIORITY STREAMING_PRIORITY_BALANCED

#define HEARTBEAT_TCP_PORT 8092 // PC -> Wii U: ping 0x15, resposta 0x16
#define VIDEO_UDP_PORT     9445 // Wii U -> PC: frames JPEG

// Configuracoes (salvas no storage do WUPS e editaveis no menu L+D-Pad Down+Minus)
extern bool gEnabled;
extern uint32_t gScreen;
extern uint32_t gResolution;
extern uint32_t gEncoderPriority; // STREAMING_PRIORITY_* (vale a partir da proxima abertura de app)
extern uint32_t gEncoderThreads; // 1 ou 2 (vale a partir da proxima abertura de app)

// true quando o app atual esta em primeiro plano (nao e enviado video no HOME menu)
extern volatile bool gAppForeground;
