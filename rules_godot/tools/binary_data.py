"""Read bounded data and NUL-terminated strings from native binaries."""


def bounded(data, offset, size):
    if min(offset, size) < 0 or offset + size > len(data):
        raise ValueError("binary table is outside the file")
    return data[offset : offset + size]


def cstring(data, offset):
    end = data.find(b"\0", offset)
    if offset < 0 or end < 0:
        raise ValueError("binary string is not NUL terminated")
    return data[offset:end], end + 1
