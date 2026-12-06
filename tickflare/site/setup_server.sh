#!/bin/sh
# Set up Tickflare's website on a fresh Ubuntu server (tested on Oracle Cloud's Always Free
# VM.Standard.E2.1.Micro, Ubuntu 26.04). Run as the default user (ubuntu), from anywhere:
#   sh setup_server.sh <domain>      e.g. sh setup_server.sh tickflare.duckdns.org
# Safe to run again. What it does:
#   - 2 GB swap (the Micro has 1 GB of memory), nginx, git, certbot, automatic security updates
#   - opens ports 80 and 443 in the server's own firewall (Oracle's network rules are separate)
#   - clones or updates the skill repo in ~/day-trader-skill
#   - serves /var/www/tickflare behind a login (/etc/nginx/tickflare.htpasswd); until you set a
#     password the site answers 401 for everyone, so it is never open by accident
#   - a daily refresh at 22:30 UTC, Monday to Friday: refresh.py, then build_site.py
# It never sets a password and never requests the HTTPS certificate: you run those two
# commands yourself (see SERVER.md), so your password and email stay yours.
set -e
DOMAIN="${1:?usage: sh setup_server.sh <domain>}"
REPO="https://github.com/lukmanph04/day-trader-skill.git"
SRC="$HOME/day-trader-skill"
WEB=/var/www/tickflare

if [ ! -f /swapfile ]; then
  sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile >/dev/null
  sudo swapon /swapfile && echo "/swapfile none swap sw 0 0" | sudo tee -a /etc/fstab >/dev/null
fi
sudo DEBIAN_FRONTEND=noninteractive apt-get update -qq
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq nginx git apache2-utils certbot python3-certbot-nginx unattended-upgrades >/dev/null

for p in 80 443; do
  sudo iptables -C INPUT -p tcp -m state --state NEW --dport $p -j ACCEPT 2>/dev/null || \
    sudo iptables -I INPUT 5 -p tcp -m state --state NEW --dport $p -j ACCEPT
done
sudo sh -c "iptables-save > /etc/iptables/rules.v4"

if [ -d "$SRC/.git" ]; then git -C "$SRC" pull -q --ff-only; else git clone -q "$REPO" "$SRC"; fi

sudo mkdir -p "$WEB" && sudo chown "$USER" "$WEB"
[ -f /etc/nginx/tickflare.htpasswd ] || sudo touch /etc/nginx/tickflare.htpasswd
sudo chown root:www-data /etc/nginx/tickflare.htpasswd && sudo chmod 640 /etc/nginx/tickflare.htpasswd

sudo tee /etc/nginx/sites-available/tickflare >/dev/null <<EOF
server {
    listen 80 default_server;
    listen [::]:80 default_server;
    server_name $DOMAIN;
    root $WEB;
    index index.html;
    server_tokens off;
    add_header X-Robots-Tag "noindex, nofollow" always;
    add_header X-Content-Type-Options nosniff always;
    add_header Referrer-Policy no-referrer always;
    add_header X-Frame-Options DENY always;
    # Through an SSH tunnel (ssh -L 8080:localhost:80 ...) requests come from the server itself
    # and need no password; everyone else must log in.
    satisfy any;
    allow 127.0.0.1;
    allow ::1;
    deny all;
    auth_basic "Tickflare";
    auth_basic_user_file /etc/nginx/tickflare.htpasswd;
    location /.well-known/acme-challenge/ { auth_basic off; }
    location /data/ { add_header Cache-Control "no-cache" always; add_header X-Robots-Tag "noindex, nofollow" always; }
    location / { try_files \$uri \$uri/ =404; }
}
EOF
sudo ln -sf /etc/nginx/sites-available/tickflare /etc/nginx/sites-enabled/tickflare
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t -q && sudo systemctl reload nginx
# Rewriting the config drops certbot's HTTPS lines; put them back if a certificate exists.
if sudo test -d "/etc/letsencrypt/live/$DOMAIN"; then
  sudo certbot install --nginx --cert-name "$DOMAIN" --redirect -n >/dev/null 2>&1 && sudo systemctl reload nginx
fi

cat > "$HOME/tickflare-refresh.sh" <<EOF
#!/bin/sh
# Daily Tickflare refresh, run by cron. Log: ~/tickflare-refresh.log
cd "$SRC" && git pull -q --ff-only || true
python3 "$SRC/tickflare/refresh.py" --out "$HOME/tickflare-data" && \\
  python3 "$SRC/tickflare/site/build_site.py" "$HOME/tickflare-data" "$WEB"
EOF
chmod +x "$HOME/tickflare-refresh.sh"
( crontab -l 2>/dev/null | grep -v tickflare-refresh || true; echo "30 22 * * 1-5 $HOME/tickflare-refresh.sh > $HOME/tickflare-refresh.log 2>&1" ) | crontab -

[ -f "$WEB/index.html" ] || echo "No site built yet: run ~/tickflare-refresh.sh (about 40 minutes), or copy data in and run build_site.py."
echo "Done. Next: set a password (sudo htpasswd /etc/nginx/tickflare.htpasswd <name>) and HTTPS (sudo certbot --nginx -d $DOMAIN)."
