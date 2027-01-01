# deployvera-ubuntu-hello

Ubuntu 22.04 Docker image for the DeployVera free plan: Xvfb + fluxbox +
xterm behind nginx on port 8080.

## HTTP polling desktop

DeployVera Free rejects WebSocket upgrades (426) and offers no extra TCP
port, so the desktop uses plain HTTP polling instead of noVNC/WebSocket:

- `GET /desktop` — mobile-friendly page (touch/mouse, keyboard input,
  screenshot polling at ~3 fps)
- `GET /screen.jpg` — JPEG screenshot of the X display (`scrot`,
  ImageMagick `import` fallback)
- `POST /input` — JSON mouse move/click/drag/scroll and key/text input
  via `xdotool`

nginx (8080) proxies those three paths to the stdlib-only Python server
(`desktop_server.py`) on `127.0.0.1:8082`, with security headers.

### Required environment variable

Set **`DESKTOP_PASSWORD`** in the DeployVera environment variables before
deploying. `/desktop`, `/screen.jpg` and `/input` require HTTP Basic Auth
(any username; the password must match `DESKTOP_PASSWORD`). If the
variable is unset or empty, those endpoints return **503** — the desktop
is never left unauthenticated, and the password is never hardcoded or
printed.
