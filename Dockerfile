FROM ubuntu:22.04
ENV DEBIAN_FRONTEND=noninteractive DISPLAY=:99 HOME=/root
RUN apt-get update && apt-get install -y --no-install-recommends xvfb fluxbox x11vnc novnc websockify nginx xterm fonts-dejavu-core dbus-x11 && rm -rf /var/lib/apt/lists/* && mkdir -p /root/.vnc /tmp/.X11-unix && chmod 1777 /tmp/.X11-unix && printf '%s' '<!doctype html><meta http-equiv="refresh" content="0;url=vnc.html?autoconnect=true&resize=scale">' > /usr/share/novnc/index.html
WORKDIR /app
COPY nginx.conf /app/nginx.conf
EXPOSE 8080
CMD ["bash", "-c", "Xvfb :99 -screen 0 1024x640x16 -ac +extension GLX +render -noreset & sleep 2; fluxbox & xterm -geometry 100x30+20+20 & (while true; do x11vnc -display :99 -forever -shared -rfbport 5900 -nopw -xkb -noxrecord -noxfixes -noxdamage -wait 5; echo x11vnc exited, restarting; sleep 1; done) & websockify --verbose --web=/usr/share/novnc 8081 localhost:5900 & exec nginx -c /app/nginx.conf -g 'daemon off;'"]
