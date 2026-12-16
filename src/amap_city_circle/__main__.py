"""支持 `python -m amap_city_circle` 直接运行。"""

import sys

from .cli import main

if __name__ == "__main__":
    sys.exit(main())
