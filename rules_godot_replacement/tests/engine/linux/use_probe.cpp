#include <probe.h>
#if !defined(PROBE_CXX) || !defined(__x86_64__)
#error expected the selected C++ tool and x86_64 target options
#endif
extern "C" int read_probe(void);
extern "C" void _start() {
    asm volatile("syscall" : : "a"(60), "D"(read_probe() == PROBE_RESULT ? 0 : 1) : "rcx", "r11", "memory");
    __builtin_unreachable();
}
