#include "register_types.h"

#include "core/object/class_db.h"
#include "core/object/ref_counted.h"

class RulesGodotBuildProbe : public RefCounted {
    GDCLASS(RulesGodotBuildProbe, RefCounted);

protected:
    static void _bind_methods() {
        ClassDB::bind_method(D_METHOD("revision"), &RulesGodotBuildProbe::revision);
    }

public:
    int revision() const { return 1; }
};

void initialize_build_probe_module(ModuleInitializationLevel level) {
    if (level == MODULE_INITIALIZATION_LEVEL_SCENE) {
        GDREGISTER_CLASS(RulesGodotBuildProbe);
    }
}

void uninitialize_build_probe_module(ModuleInitializationLevel level) {}
