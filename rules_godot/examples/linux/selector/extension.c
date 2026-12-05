#include <stdint.h>
#include <stdlib.h>

// ABI subset of Godot 4.7.2's public gdextension_interface.h.
typedef enum {
    INITIALIZE_CORE,
    INITIALIZE_SERVERS,
    INITIALIZE_SCENE,
    INITIALIZE_EDITOR,
} InitializationLevel;

typedef struct {
    InitializationLevel minimum_initialization_level;
    void *userdata;
    void (*initialize)(void *userdata, InitializationLevel level);
    void (*deinitialize)(void *userdata, InitializationLevel level);
} Initialization;

typedef void (*InterfaceFunction)(void);
typedef InterfaceFunction (*GetProcAddress)(const char *name);

#define STRINGIFY_INNER(value) #value
#define STRINGIFY(value) STRINGIFY_INNER(value)

extern const char *selector_companion_value(void);

static void initialize(void *userdata, InitializationLevel level) {
    if (level == INITIALIZE_SCENE) {
        setenv("RULES_GODOT_A05_MARKER", STRINGIFY(SELECTOR_MARKER), 1);
        setenv("RULES_GODOT_A04_COMPANION", selector_companion_value(), 1);
    }
}

static void deinitialize(void *userdata, InitializationLevel level) {}

__attribute__((visibility("default")))
uint8_t selector_entry(GetProcAddress unused_api, void *unused_library, Initialization *extension) {
    *extension = (Initialization){INITIALIZE_SCENE, NULL, initialize, deinitialize};
    return 1;
}
