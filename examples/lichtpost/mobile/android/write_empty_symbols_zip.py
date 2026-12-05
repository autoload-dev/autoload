"""Write the valid, empty sidecar for a release with no native debug symbols."""

import sys
import zipfile


if __name__ == "__main__":
    with zipfile.ZipFile(sys.argv[1], "w"):
        pass
