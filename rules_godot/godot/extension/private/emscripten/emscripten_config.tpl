# The Emscripten configuration of an SDK repository: its own LLVM, Binaryen and frozen cache.
import os

ROOT = os.environ["EMSDK_ROOT"]
LLVM_ROOT = os.path.join(ROOT, "bin")
BINARYEN_ROOT = ROOT
EMSCRIPTEN_ROOT = os.path.join(ROOT, "emscripten")
CACHE = os.path.join(ROOT, "emscripten", "cache")
FROZEN_CACHE = True
# Side modules need no JavaScript output, so Node.js is no input. emcc runs it only to check
# the syntax of EM_JS and EM_ASM code, which a stand-in accepts: such code that does not
# parse fails when the page loads, not in the build.
NODE_JS = os.path.join(ROOT, "javascript_check.sh")
