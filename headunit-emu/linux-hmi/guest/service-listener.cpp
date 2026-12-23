// Adapter for the US v14 service container's IEventListener<_UserEventType>.
// Only operation callbacks registered by the bench use this object.
struct UserEvent {
    const char *source;
    void *operation;
};

class Listener {
public:
    virtual ~Listener() = default;
    virtual void onMessage(UserEvent *) = 0;
};

using Callback = void (*)(const char *);

class ServiceListener final : public Listener {
public:
    explicit ServiceListener(Callback callback) : callback(callback) {}
    void onMessage(UserEvent *event) override { callback(event->source); }
private:
    Callback callback;
};

extern "C" bool addListener(void *, Listener *)
    asm("_ZN2sc13BaseOperation16AddEventListenerEPNS_14IEventListenerINS_14_UserEventTypeEEE");
extern "C" bool removeListener(void *, Listener *)
    asm("_ZN2sc13BaseOperation19RemoveEventListenerEPNS_14IEventListenerINS_14_UserEventTypeEEE");

extern "C" Listener *attach_service_listener(void *operation, Callback callback)
{
    auto *listener = new ServiceListener(callback);
    if (addListener(operation, listener))
        return listener;
    delete listener;
    return nullptr;
}

extern "C" void detach_service_listener(void *operation, Listener *listener)
{
    if (removeListener(operation, listener))
        delete listener;
}
