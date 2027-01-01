FROM ubuntu:22.04
ENV DEBIAN_FRONTEND=noninteractive DISPLAY=:99 HOME=/root DESKTOP_WIDTH=1024 DESKTOP_HEIGHT=640
# DESKTOP_PASSWORD is supplied at runtime by DeployVera env vars; never bake it in.
RUN apt-get update && apt-get install -y --no-install-recommends xvfb fluxbox x11vnc novnc websockify nginx xterm fonts-dejavu-core dbus-x11 python3 xdotool scrot imagemagick && rm -rf /var/lib/apt/lists/* && mkdir -p /root/.vnc /tmp/.X11-unix && chmod 1777 /tmp/.X11-unix
WORKDIR /app
COPY nginx.conf /app/nginx.conf
COPY desktop_server.py /app/desktop_server.py
COPY index.html /usr/share/nginx/html/index.html
EXPOSE 8080
CMD ["bash", "-c", "Xvfb :99 -screen 0 1024x640x16 -ac +extension GLX +render -noreset & sleep 2; fluxbox & xterm -geometry 100x30+20+20 & (while true; do x11vnc -display :99 -forever -shared -rfbport 5900 -nopw -quiet; sleep 1; done) & websockify --web=/usr/share/novnc 8081 localhost:5900 & python3 /app/desktop_server.py & nginx -c /app/nginx.conf -g 'daemon off;'"]
