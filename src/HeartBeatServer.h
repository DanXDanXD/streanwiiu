#pragma once

#include "CThread.h"

#include <cstdint>

#define HEARTBEAT_PING       0x15
#define HEARTBEAT_PONG       0x16
#define HEARTBEAT_STATUS     0x17 // pedido de diagnostico (so o app novo envia)
#define HEARTBEAT_STATUS_ACK 0x18 // resposta: 0x18 + DIAG_WORDS palavras de 32 bits
// Prioridade 16 (igual a dos jogos): com 31 a thread nao roda em jogos pesados e a conexao cai.
// Sem nenhum byte do cliente por este tempo, a conexao e encerrada (libera o slot).
#define HEARTBEAT_TIMEOUT_MS 20000

// Servidor TCP de um cliente por vez. O cliente (PC) envia 0x15 periodicamente e
// recebe 0x16. Enquanto conectado, o video e enviado por UDP para o IP do cliente.
class HeartBeatServer final : public CThread {
public:
    explicit HeartBeatServer(uint16_t port);
    ~HeartBeatServer();

    bool isConnected() const {
        return mConnected;
    }

private:
    void executeThread() override;

    bool createSocket();
    void cleanupSocket();
    void serveClient(int clientSocket, uint32_t clientIp);

    uint16_t mPort;
    volatile bool mExitRequested = false;
    volatile bool mConnected     = false;
    volatile int mServerSocket   = -1;
};
