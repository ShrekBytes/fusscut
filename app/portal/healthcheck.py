"""The container's health check: the sign-in page answers, as it would through the HTTPS proxy.

Standard library only, so it costs no Django start-up. Exit 0 when healthy.
"""
import os
import sys
import urllib.error
import urllib.request
from urllib.parse import urlsplit

# A host name the portal answers to: the first of PORTAL_HOSTS, or else of PORTAL_ORIGIN (as portal/env.py decides).
hosts = [h.strip() for h in os.environ.get("PORTAL_HOSTS", "").split(",") if h.strip()]
origin = os.environ.get("PORTAL_ORIGIN", "").split(",")[0].strip()
host = hosts[0].lstrip(".") if hosts and hosts[0] != "*" else urlsplit(origin).hostname or "localhost"
port = os.environ.get("PORT", "8000")
request = urllib.request.Request(f"http://127.0.0.1:{port}/sign-in/",
                                 headers={"Host": host, "X-Forwarded-Proto": "https"})
try:
    with urllib.request.urlopen(request, timeout=5) as response:
        sys.exit(0 if response.status == 200 else 1)
except (urllib.error.URLError, OSError) as e:
    print(f"unhealthy: {e}", file=sys.stderr)
    sys.exit(1)
