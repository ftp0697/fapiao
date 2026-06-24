"""支持 `python -m exam_md`。"""

from __future__ import annotations

import sys

from exam_md.cli import main

if __name__ == "__main__":
    sys.exit(main())
