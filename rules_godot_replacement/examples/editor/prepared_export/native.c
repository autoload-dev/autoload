#include <stdint.h>
#include <stdlib.h>

// ABI subset of Godot 4.7.2's public gdextension_interface.h.
typedef enum { CORE, SERVERS, SCENE, EDITOR } Level;
typedef void (*Callback)(void *, Level);
typedef struct {
    Level minimum_level;
    void *userdata;
    Callback initialize;
    Callback deinitialize;
} Initialization;
typedef void (*InterfaceFunction)(void);
typedef InterfaceFunction (*GetProcAddress)(const char *);

static void initialize(void *userdata, Level level) {
    if (level == SCENE)
        setenv("RULES_GODOT_PREPARED_NATIVE_SCALE", "2", 1);
}
static void deinitialize(void *userdata, Level level) {}

__attribute__((visibility("default")))
uint8_t prepared_import_init(GetProcAddress api, void *library, Initialization *extension) {
    *extension = (Initialization){SCENE, NULL, initialize, deinitialize};
    return 1;
}
