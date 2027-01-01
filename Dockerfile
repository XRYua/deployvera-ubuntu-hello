FROM ubuntu:22.04
ENV DEBIAN_FRONTEND=noninteractive DISPLAY=:99
RUN apt-get update && apt-get install -y --no-install-recommends xvfb fluxbox x11vnc novnc websockify nginx xterm fonts-dejavu-core dbus-x11 && rm -rf /var/lib/apt/lists/* && printf '%s' '<!doctype html><meta http-equiv="refresh" content="0;url=vnc.html?autoconnect=true&resize=scale">' > /usr/share/novnc/index.html
WORKDIR /app
COPY nginx.conf /app/nginx.conf
EXPOSE 8080
CMD ["bash", "-c", "Xvfb :99 -screen 0 1024x640x16 & sleep 1; fluxbox & xterm -geometry 100x30+20+20 & x11vnc -display :99 -forever -shared -rfbport 5900 -nopw -quiet & websockify --web=/usr/share/novnc 8081 localhost:5900 & exec nginx -c /app/nginx.conf -g 'daemon off;'"]
