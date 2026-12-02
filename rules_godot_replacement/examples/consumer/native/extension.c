#include "gdextension_interface.gen.h"

int support_value(void);

static void initialize(void *userdata, GDExtensionInitializationLevel level) {}
static void deinitialize(void *userdata, GDExtensionInitializationLevel level) {}

GDExtensionBool consumer_entry(GDExtensionInterfaceGetProcAddress api,
                               GDExtensionClassLibraryPtr library,
                               GDExtensionInitialization *extension) {
    if (support_value() != 42) {
        return 0;
    }
    extension->userdata = 0;
    extension->minimum_initialization_level = GDEXTENSION_INITIALIZATION_SCENE;
    extension->initialize = initialize;
    extension->deinitialize = deinitialize;
    return 1;
}
