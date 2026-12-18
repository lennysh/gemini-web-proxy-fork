#!/bin/bash
# Helper for running Gemini Web Proxy in Podman.
#   ./run-container.sh build | login | start | stop | logs | status
# Env: GEMINI_HOST_PORT (default 8080, published on 127.0.0.1 only),
#      GEMINI_IMAGE (default gemini-web-proxy), GEMINI_VOLUME (default gemini-profile),
#      GEMINI_API_TOKEN (optional bearer token), GEMINI_ALLOWED_HOSTS (extra Host names)
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"

image="${GEMINI_IMAGE:-gemini-web-proxy}"
volume="${GEMINI_VOLUME:-gemini-profile}"
port="${GEMINI_HOST_PORT:-8080}"
name=gemini-proxy

case "${1:-}" in
  build)
    podman build -t "$image" -f Containerfile .
    ;;
  login)
    # One-time Google login: shares your X11/XWayland display (needs $DISPLAY and $XAUTHORITY).
    : "${DISPLAY:?DISPLAY is not set}" "${XAUTHORITY:?XAUTHORITY is not set}"
    podman rm -f "$name-login" >/dev/null 2>&1 || true
    echo "Log in to Google in the window that opens; press Ctrl+C after 'Login saved' and 'Service ready'."
    podman run --rm -it --name "$name-login" --hostname "$(hostname)" \
      -e DISPLAY -e XAUTHORITY=/tmp/.Xauthority \
      -v "$XAUTHORITY":/tmp/.Xauthority:ro -v /tmp/.X11-unix:/tmp/.X11-unix \
      --security-opt label=disable \
      -v "$volume":/root/.gemini-service \
      -p "127.0.0.1:$port:8080" "$image"
    ;;
  start)
    podman rm -f "$name" >/dev/null 2>&1 || true
    podman run -d --name "$name" --restart unless-stopped \
      --cap-drop=ALL --security-opt no-new-privileges \
      ${GEMINI_API_TOKEN:+-e GEMINI_API_TOKEN} ${GEMINI_ALLOWED_HOSTS:+-e GEMINI_ALLOWED_HOSTS} \
      -v "$volume":/root/.gemini-service \
      -p "127.0.0.1:$port:8080" "$image"
    echo "Started: http://127.0.0.1:$port/v1  (health: curl http://127.0.0.1:$port/health)"
    ;;
  stop)
    podman rm -f "$name"
    ;;
  logs)
    podman logs -f "$name"
    ;;
  status)
    podman ps --filter "name=$name" --format '{{.Names}} {{.Status}}'
    curl -fsS -m 5 "http://127.0.0.1:$port/health" || echo "not reachable on port $port"
    ;;
  *)
    echo "Usage: $0 build|login|start|stop|logs|status" >&2
    exit 1
    ;;
esac
