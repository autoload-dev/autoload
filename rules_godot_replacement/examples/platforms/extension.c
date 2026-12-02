#include "gdextension_interface.gen.h"

static void initialize(void *userdata, GDExtensionInitializationLevel level) {}
static void deinitialize(void *userdata, GDExtensionInitializationLevel level) {}

__attribute__((visibility("default")))
GDExtensionBool lab_entry(GDExtensionInterfaceGetProcAddress api,
                          GDExtensionClassLibraryPtr library,
                          GDExtensionInitialization *extension) {
    extension->userdata = 0;
    extension->minimum_initialization_level = GDEXTENSION_INITIALIZATION_SCENE;
    extension->initialize = initialize;
    extension->deinitialize = deinitialize;
    return 1;
}
