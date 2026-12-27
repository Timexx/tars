"""How much longer something may take here than on the computer it was measured on.

The limits are there to notice what gets out of hand with the size of a home, not to compare computers. Those of GitHub
are several times slower, and do other things at the same time.
"""

from __future__ import annotations

import os

SLOWER = 6 if os.environ.get("CI") else 1
