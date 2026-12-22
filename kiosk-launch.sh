#!/bin/sh
KEY=$(cat /home/rasp-pi/vers_project/.kiosk_token)
exec /usr/bin/cage -d -s -- /snap/bin/chromium --kiosk --ozone-platform=wayland --noerrdialogs --disable-infobars --no-first-run --disable-session-crashed-bubble --disable-features=Translate,OverscrollHistoryNavigation,TouchpadOverscrollHistoryNavigation --disable-pinch --overscroll-history-navigation=0 --touch-events=enabled --password-store=basic --check-for-update-interval=31536000 --autoplay-policy=no-user-gesture-required "http://127.0.0.1:5000/kiosk-login?key=$KEY"
