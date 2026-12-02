#ifdef _WIN32
#define EXPORT __declspec(dllexport)
#else
#define EXPORT __attribute__((visibility("default")))
#endif
#ifndef SYMBOL
#define SYMBOL probe_entry
#endif
EXPORT int SYMBOL(void) { return 7; }
