#include "gdextension_interface.gen.h"

#ifndef NATIVE_MARKER
#error Define one variant marker for the native selector probe.
#endif

static GDExtensionInterfacePrintWarning emit;

static void initialize(void *userdata, GDExtensionInitializationLevel level) {
    if (level == GDEXTENSION_INITIALIZATION_SCENE) {
        emit("RULES_GODOT_A05_NATIVE " NATIVE_MARKER, __func__, __FILE__, __LINE__, 0);
    }
}

static void deinitialize(void *userdata, GDExtensionInitializationLevel level) {}

__attribute__((visibility("default")))
GDExtensionBool selector_entry(GDExtensionInterfaceGetProcAddress api,
                               GDExtensionClassLibraryPtr library,
                               GDExtensionInitialization *extension) {
    emit = (GDExtensionInterfacePrintWarning)api("print_warning");
    if (emit == 0) {
        return 0;
    }
    extension->userdata = 0;
    extension->minimum_initialization_level = GDEXTENSION_INITIALIZATION_SCENE;
    extension->initialize = initialize;
    extension->deinitialize = deinitialize;
    return 1;
}
