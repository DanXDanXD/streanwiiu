#include "HeartBeatServer.h"
#include "StreamSink.h"
#include "diag.h"
#include "logger.h"
#include "net_utils.h"
#include "streaming.h"

#include <sys/types.h>
#include <arpa/inet.h>
#include <cerrno>
#include <coreinit/cache.h>
#include <coreinit/thread.h>
#include <coreinit/time.h>
#include <cstring>
#include <netinet/in.h>
#include <sys/socket.h>
#include <unistd.h>

HeartBeatServer::HeartBeatServer(const uint16_t port)
    : CThread(CThread::eAttributeNone, 16, 0x10000, nullptr, nullptr, "ScreenStreaming-Heartbeat"),
      mPort(port) {
    resumeThread();
}

HeartBeatServer::~HeartBeatServer() {
    mExitRequested = true;
    OSMemoryBarrier();
    cleanupSocket(); // desbloqueia o accept()
    shutdownThread(); // espera a thread terminar (ela observa mExitRequested)
}

bool HeartBeatServer::createSocket() {
    const int sock = socket(AF_INET, SOCK_STREAM, IPPROTO_IP);
    if (sock < 0) {
        return false;
    }
    mServerSocket = sock;

    uint32_t enable = 1;
    setsockopt(sock, SOL_SOCKET, SO_REUSEADDR, &enable, sizeof(enable));

    struct sockaddr_in bindAddress;
    memset(&bindAddress, 0, sizeof(bindAddress));
    bindAddress.sin_family      = AF_INET;
    bindAddress.sin_port        = htons(mPort);
    bindAddress.sin_addr.s_addr = INADDR_ANY;

    if (bind(sock, reinterpret_cast<struct sockaddr *>(&bindAddress), sizeof(bindAddress)) < 0) {
        LOG_INFO("Failed to bind port %d (errno %d)", mPort, errno);
        cleanupSocket();
        return false;
    }
    if (listen(sock, 1) < 0) {
        LOG_INFO("Failed to listen on port %d (errno %d)", mPort, errno);
        cleanupSocket();
        return false;
    }
    LOG_INFO("Listening on TCP port %d", mPort);
    return true;
}

void HeartBeatServer::cleanupSocket() {
    const int sock = mServerSocket;
    if (sock >= 0) {
        mServerSocket = -1;
        shutdown(sock, SHUT_RDWR);
        close(sock);
    }
}

void HeartBeatServer::executeThread() {
    while (!mExitRequested) {
        if (mServerSocket < 0) {
            // A rede pode ainda nao estar pronta; tenta de novo ate conseguir.
            if (!createSocket() && !mExitRequested) {
                OSSleepTicks(OSMillisecondsToTicks(500));
            }
            continue;
        }

        struct sockaddr_in clientAddr;
        memset(&clientAddr, 0, sizeof(clientAddr));
        socklen_t len = sizeof(clientAddr);

        const int clientSocket = accept(mServerSocket, reinterpret_cast<struct sockaddr *>(&clientAddr), &len);
        if (clientSocket >= 0) {
            serveClient(clientSocket, clientAddr.sin_addr.s_addr);
            shutdown(clientSocket, SHUT_RDWR);
            close(clientSocket);
        } else if (!mExitRequested) {
            if (errno != EBUSY) {
                LOG_INFO("accept failed (errno %d)", errno);
                cleanupSocket();
            }
            OSSleepTicks(OSMillisecondsToTicks(100));
        }
    }
    cleanupSocket();
}

void HeartBeatServer::serveClient(const int clientSocket, const uint32_t clientIp) {
    if (!StreamSink::Connect(clientIp)) {
        LOG_ERR("Failed to create the video stream for the client");
        return;
    }
    LOG_INFO("Client connected");
    mConnected = true;

    OSTime lastActivity = OSGetTime();
    while (!mExitRequested) {
        const int32_t value = netCheckByte(clientSocket);
        if (value == NET_CLOSED) {
            break;
        }
        if (value == NET_NO_DATA) {
            // Cliente sumiu sem fechar a conexao (PC travou, rede caiu...): libera o slot.
            if ((OSGetTime() - lastActivity) > static_cast<OSTime>(OSMillisecondsToTicks(HEARTBEAT_TIMEOUT_MS))) {
                LOG_INFO("No heartbeat for %d ms, closing connection", HEARTBEAT_TIMEOUT_MS);
                break;
            }
            OSSleepTicks(OSMillisecondsToTicks(100));
            continue;
        }
        lastActivity = OSGetTime();
        if (value == HEARTBEAT_PING) {
            if (!netSendByte(clientSocket, HEARTBEAT_PONG)) {
                break;
            }
        } else if (value == HEARTBEAT_STATUS) {
            uint32_t words[DIAG_WORDS];
            StreamingFillDiag(words);
            if (!netSendByte(clientSocket, HEARTBEAT_STATUS_ACK) ||
                !netSendAll(clientSocket, reinterpret_cast<const uint8_t *>(words), sizeof(words))) {
                break;
            }
        }
    }

    mConnected = false; // o hook para de enfileirar frames antes de fecharmos o UDP
    OSMemoryBarrier();
    StreamSink::Disconnect();
    LOG_INFO("Client disconnected");
}
