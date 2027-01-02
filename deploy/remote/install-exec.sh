#!/bin/sh
# Install execution over SSH on the release host (README.md, Execution over SSH). Run once as root from the host's
# own administration account, from the root-owned checkout at /opt/trade-app (the gateway is installed from it):
# sudo sh deploy/remote/install-exec.sh. It never runs
# from the product or an Agent. Running it again reinstalls the gateway and the sshd file and changes nothing else.
#
# It makes the trade-exec account (no password, no sudo, not in the docker group, a home it cannot write), the
# trade-exec-api group that may connect to the execution interface's socket, /var/lib/trade-exec/run (root, which the
# compose service exec runs as; group trade-exec-api, set-group-ID so the socket takes the group), the root-owned
# /etc/trade-exec/authorized_keys, the forced command /opt/trade-exec/exec-gateway, root's /var/lib/trade-exec/passphrase
# and the owner's commands exec-passphrase, live-key and live-stop under /opt/trade-exec, then checks and reloads sshd.
set -eu

here=$(cd "$(dirname "$0")" && pwd)
grep -qx 'Include /etc/ssh/sshd_config.d/\*.conf' /etc/ssh/sshd_config \
  || { echo "install-exec: /etc/ssh/sshd_config must Include /etc/ssh/sshd_config.d/*.conf" >&2; exit 1; }

getent group trade-exec-api >/dev/null || groupadd --system trade-exec-api
if ! getent passwd trade-exec >/dev/null; then
  # A forced command runs through the account's shell, so it is /bin/sh, not nologin; PermitTTY no and the forced
  # command leave it no interactive use.
  useradd --system --gid trade-exec-api --home-dir /var/empty/trade-exec --no-create-home --shell /bin/sh trade-exec
fi
usermod --gid trade-exec-api --home /var/empty/trade-exec --shell /bin/sh trade-exec  # an existing account, corrected
# No password of any kind. '*' and not a lock ('!'): sshd without PAM refuses a locked account even its key.
usermod --password '*' trade-exec
for group in docker sudo adm wheel; do
  if id -nG trade-exec | tr ' ' '\n' | grep -qx "$group"; then
    echo "install-exec: trade-exec must not be in group $group" >&2; exit 1
  fi
done

install -d -o root -g root -m 0755 /var/empty/trade-exec /opt/trade-exec /etc/trade-exec
install -o root -g root -m 0755 "$here/exec-gateway" /opt/trade-exec/exec-gateway
# The owner's own commands, run with sudo: the start passphrase and the Live API keys are typed on this host, and an
# open Live run is stopped here when the workstation cannot.
install -o root -g root -m 0755 "$here/exec-passphrase" /opt/trade-exec/exec-passphrase
install -o root -g root -m 0755 "$here/live-key" /opt/trade-exec/live-key
install -o root -g root -m 0755 "$here/live-stop" /opt/trade-exec/live-stop
[ -e /etc/trade-exec/authorized_keys ] || install -o root -g root -m 0644 /dev/null /etc/trade-exec/authorized_keys
install -d -o root -g root -m 0755 /var/lib/trade-exec
install -d -o root -g trade-exec-api -m 2750 /var/lib/trade-exec/run
# The passphrase hash: root's alone; the Live control (root) mounts it read-only, trade-exec cannot read it.
install -d -o root -g root -m 0700 /var/lib/trade-exec/passphrase
install -o root -g root -m 0644 "$here/trade-exec.sshd.conf" /etc/ssh/sshd_config.d/trade-exec.conf

sshd -t
# What sshd will apply to trade-exec, not only that the file parses: an earlier Match or AllowUsers can override it.
effective=$(sshd -T -C user=trade-exec,host=workstation,addr=192.0.2.1,laddr=192.0.2.2,lport=22)
for want in 'forcecommand /opt/trade-exec/exec-gateway /var/lib/trade-exec/run/api.sock' 'permittty no' \
            'disableforwarding yes' 'permituserrc no' 'authorizedkeysfile /etc/trade-exec/authorized_keys' \
            'authenticationmethods publickey' 'permituserenvironment no'; do
  printf '%s\n' "$effective" | grep -qx "$want" \
    || { echo "install-exec: sshd does not apply '$want' to trade-exec; check earlier Match blocks" >&2; exit 1; }
done
for list in allowusers allowgroups; do
  found=$(printf '%s\n' "$effective" | sed -n "s/^$list //p")
  if [ -n "$found" ]; then
    echo "install-exec: sshd sets $list ($found); make sure it admits trade-exec (group trade-exec-api)" >&2
  fi
done
# The block must end in the file: another user keeps the main configuration's settings.
sshd -T -C user=root,host=workstation,addr=192.0.2.1,laddr=192.0.2.2,lport=22 | grep -q '^forcecommand /opt/trade-exec/' \
  && { echo "install-exec: the trade-exec Match block applies to other users too" >&2; exit 1; }
systemctl reload ssh 2>/dev/null || systemctl reload sshd
echo "install-exec: start the compose service exec once (README.md, Execution over SSH); the release moves it after"
echo "install-exec: register this host on the workstation and run here the line it gives (deploy/README.md, Remote machines)"
