#include "StreamSink.h"
#include "MJPEGStreamServerUDP.h"
#include "globals.h"
#include "logger.h"

#include <coreinit/mutex.h>
#include <new>

namespace {
    OSMutex sMutex;
    MJPEGStreamServerUDP *sServer = nullptr;

    class Lock {
    public:
        Lock() { OSLockMutex(&sMutex); }
        ~Lock() { OSUnlockMutex(&sMutex); }
    };
} // namespace

namespace StreamSink {
    void Init() {
        OSInitMutex(&sMutex);
    }

    void Shutdown() {
        Disconnect();
    }

    bool Connect(const uint32_t ip) {
        Lock lock;
        delete sServer;
        sServer = new (std::nothrow) MJPEGStreamServerUDP(ip, VIDEO_UDP_PORT);
        if (sServer != nullptr && !sServer->isValid()) {
            delete sServer;
            sServer = nullptr;
        }
        return sServer != nullptr;
    }

    void Disconnect() {
        Lock lock;
        delete sServer;
        sServer = nullptr;
    }

    bool IsConnected() {
        Lock lock;
        return sServer != nullptr;
    }

    bool SendJPEG(const uint8_t *buffer, const uint64_t size) {
        Lock lock;
        if (sServer == nullptr) {
            return false;
        }
        return sServer->sendJPEG(buffer, size);
    }
} // namespace StreamSink
