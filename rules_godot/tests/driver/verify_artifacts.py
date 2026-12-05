"""Read the alternate driver's wire outputs independently of either driver."""

import hashlib
import json
from pathlib import Path
import struct
import sys
import unittest

from python.runfiles import runfiles


class AlternatePackTest(unittest.TestCase):
    def test_inventory_and_godot_index(self):
        pack_digest = hashlib.sha256(PACK).hexdigest()
        self.assertEqual(INVENTORY["fixture_driver"], "independent-v1")
        self.assertEqual(INVENTORY["pck_sha256"], pack_digest)
        self.assertEqual(INVENTORY["schema"], 1)
        self.assertEqual(PACK[:8], b"GDPC\x04\x00\x00\x00")
        base, position = struct.unpack_from("<QQ", PACK, 24)
        count = int.from_bytes(PACK[position : position + 4], "little")
        position += 4
        recorded = {entry["path"]: entry for entry in INVENTORY["entries"]}
        found = {}
        for _ in range(count):
            length = int.from_bytes(PACK[position : position + 4], "little")
            position += 4
            name = "res://" + PACK[position : position + length].rstrip(b"\0").decode()
            position += length
            offset, size, md5, flags = struct.unpack_from("<QQ16sI", PACK, position)
            position += 36
            data = PACK[base + offset : base + offset + size]
            self.assertNotIn(name, found)
            self.assertEqual(flags, 0)
            self.assertEqual(hashlib.md5(data).digest(), md5)
            self.assertEqual(hashlib.sha256(data).hexdigest(), recorded[name]["sha256"])
            self.assertEqual(len(data), recorded[name]["size"])
            found[name] = data
        self.assertEqual(found.keys(), recorded.keys())
        self.assertEqual(
            found["res://driver-proof.txt"], b"alternate engine pack protocol\n"
        )


if __name__ == "__main__":
    located = runfiles.Create()
    PACK = Path(located.Rlocation(sys.argv.pop(1))).read_bytes()
    INVENTORY = json.loads(Path(located.Rlocation(sys.argv.pop(1))).read_bytes())
    unittest.main()
