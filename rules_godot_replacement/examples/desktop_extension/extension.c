#include "examples/desktop_extension/gdextension_interface.h"

static void initialize(void *data, GDExtensionInitializationLevel level) {}
static void deinitialize(void *data, GDExtensionInitializationLevel level) {}

__attribute__((visibility("default")))
GDExtensionBool desktop_probe_init(GDExtensionInterfaceGetProcAddress get_proc,
                                   GDExtensionClassLibraryPtr library,
                                   GDExtensionInitialization *extension) {
    extension->userdata = 0;
    extension->minimum_initialization_level = GDEXTENSION_INITIALIZATION_SCENE;
    extension->initialize = initialize;
    extension->deinitialize = deinitialize;
    return 1;
}
