#include "shader.gen.h"
#define OFFSET_HEADER "offset.h"
#include OFFSET_HEADER
int value() { return VALUE * FACTOR + OFFSET; }
