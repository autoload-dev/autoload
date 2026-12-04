#!/bin/sh
set -eu
runtime=$1
godot_headers=$2
mkdir -p native/inputs
cp "$runtime" native/inputs/godot
chmod 755 native/inputs/godot
cc -fPIC -shared native/support.c -Wl,-soname,libconsumer_support.so \
    -o native/inputs/libconsumer_support.so
# Keep the ELF loader's $ORIGIN token literal.
# shellcheck disable=SC2016
cc -fPIC -shared -I"$godot_headers" native/extension.c \
    -Lnative/inputs -lconsumer_support -Wl,-rpath,'$ORIGIN' \
    -o native/inputs/libconsumer_extension.so
