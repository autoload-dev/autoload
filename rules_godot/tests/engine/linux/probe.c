#include <probe.h>
#if !defined(PROBE_C) || !defined(__x86_64__)
#error expected the selected C tool and x86_64 target options
#endif
int read_probe(void) {
    return PROBE_RESULT;
}
