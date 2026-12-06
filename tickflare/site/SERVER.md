# Tickflare as a private website (Oracle Cloud Always Free)

The artifact stays the main dashboard. This folder turns the same page into a standalone site
you host yourself: `build_site.py` wraps `page/index.html` with `dash.js`, a small stand-in for
the artifact runtime, and copies the 7 data files next to it. Same page, same data, no Claude needed.

## Cost

$0 on Oracle's Always Free tier: one VM.Standard.E2.1.Micro (or A1.Flex if Sydney has capacity),
a 47 GB boot volume, one ephemeral public IP, a free DuckDNS name and a free Let's Encrypt
certificate. Add a $1 budget alert (Billing > Budgets) so any charge emails you.

## One-time setup

1. **SSH key** on your PC (no passphrase is fine for a key that only opens this server):
   `ssh-keygen -t ed25519 -f ~/.ssh/tickflare_oracle -C tickflare-oracle`
   Give Oracle only the `.pub` file. Never share the other file.
2. **Server** (Oracle console > Create a VM instance):
   - Image: Canonical Ubuntu 26.04
   - Shape: VM.Standard.A1.Flex (1 OCPU, 6 GB); if "Out of capacity", use VM.Standard.E2.1.Micro.
     Check for the *Always Free-eligible* tag.
   - Security: shielded and confidential off
   - Networking: create a new VCN and public subnet
   - SSH keys: paste the public key
   - Storage: defaults
3. **Public IP**: if the instance shows none:
   - Networking tab > Quick actions > *Connect public subnet to internet* > Create.
   - Then click the VNIC > IP administration > ⋯ > Edit > Ephemeral public IP > Update.
4. **Web ports** in Oracle's network: on the VNIC, open its network security group > Security rules > Add rules.
   Add two Ingress rules, Source CIDR `0.0.0.0/0`, TCP, destination ports `80` and `443`.
5. **Name**: at duckdns.org add a sub domain (e.g. `tickflare`) and set its IP to the server's public IP.
6. **Server software**: `ssh -i ~/.ssh/tickflare_oracle ubuntu@<ip>`, then
   `git clone https://github.com/lukmanph04/day-trader-skill.git && sh day-trader-skill/tickflare/site/setup_server.sh tickflare.duckdns.org`
7. **Your password** (you type it; it is stored hashed, never in the repo):
   `sudo htpasswd -c /etc/nginx/tickflare.htpasswd <name>`
   Until a password exists, the site answers 401 to everyone.
8. **HTTPS**: `sudo certbot --nginx -d tickflare.duckdns.org --redirect`
   This asks for your email for expiry notices. It renews itself.
9. **Data**: run `~/tickflare-refresh.sh` once (about 40 minutes), or copy a fresh `trader/tickflare/*.json`
   from your PC to `~/tickflare-data/` and run `python3 ~/day-trader-skill/tickflare/site/build_site.py ~/tickflare-data /var/www/tickflare`.

## Open it without a domain (SSH tunnel)

Before you have a name, a password or HTTPS, open the site through your SSH key. It is encrypted, and only your key gets in:

    ssh -i ~/.ssh/tickflare_oracle -N -L 8080:localhost:80 ubuntu@<ip>

Leave that window open and browse to http://localhost:8080. Requests through the tunnel come from
the server itself, so nginx lets them in without the site password. Close the window to close it.

## Daily

Cron runs `~/tickflare-refresh.sh` at 22:30 UTC, Monday to Friday (after the US close). It runs these steps:
- pulls the repo;
- runs `refresh.py` for all five markets;
- rebuilds the site.

The log is in `~/tickflare-refresh.log`.

## Update now (from your PC, PowerShell)

Show a pushed page or code change at once (about 2 seconds):

    ssh -i "$HOME\.ssh\tickflare_oracle" ubuntu@<ip> "git -C day-trader-skill pull -q --ff-only && python3 day-trader-skill/tickflare/site/build_site.py tickflare-data /var/www/tickflare"

Fresh data now instead of the next weekday run (40 to 60 minutes on the Micro; you can close the window):

    ssh -i "$HOME\.ssh\tickflare_oracle" ubuntu@<ip> "nohup ./tickflare-refresh.sh > tickflare-refresh.log 2>&1 &"

Change or reset the site password (you type it; it never shows):

    ssh -i "$HOME\.ssh\tickflare_oracle" -t ubuntu@<ip> "sudo htpasswd /etc/nginx/tickflare.htpasswd tickflare"

Leave out `-c` when the file already exists, or it replaces every user.

## Change the page

Edit `tickflare/page/index.html` as usual: mirror it to the artifact, then commit and push. The next refresh
pulls the change. To show it at once, run `build_site.py` on the server.

## Safety

- Key-only SSH (Ubuntu on Oracle disables password logins).
- Only ports 22, 80 and 443 are open.
- The site is behind a login and `noindex`, with automatic security updates.
- Never put the private key, the htpasswd file, the DuckDNS token or Oracle passwords in the repo or in chat.
