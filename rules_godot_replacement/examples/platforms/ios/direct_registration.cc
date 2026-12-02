extern "C" void lab_entry();
extern void add_apple_embedded_platform_init_callback(void (*)());
extern void register_dynamic_symbol(char *, void *);

static void register_extension() {
    static char symbol[] = "lab_entry";
    register_dynamic_symbol(symbol, reinterpret_cast<void *>(&lab_entry));
}

__attribute__((constructor)) static void register_host_callback() {
    add_apple_embedded_platform_init_callback(register_extension);
}
