"""Read attached connector output on the operator's terminal. Never echo request logs."""

import re
import sys

# Only accept the standalone address in the Quick Tunnel startup banner.
banner = re.compile(r"\|\s*(https://[a-z0-9][a-z0-9-]{0,61}[a-z0-9]\.trycloudflare\.com)\s*\|")
shown = False
for line in sys.stdin:
    if not shown and (match := banner.search(line)):
        print(match[1], flush=True)
        shown = True
if not shown:
    sys.exit("Quick Tunnel URL unavailable. Check and stop the connector.")
print("Connector output ended. Check container status.")
