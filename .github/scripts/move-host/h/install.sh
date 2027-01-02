set -eux
. /host/lib.sh
SVC=$(of $FIRST service)
[ $MODE != new ] || docker pull $SVC  # this checkout's image, which this engine alone holds
for k in IDE:image SERVICE:service RUNTIME:runtime; do sed -i "s#^TRADE_${k%:*}_IMAGE=.*#TRADE_${k%:*}_IMAGE=$(of $FIRST ${k#*:})#" /host/remote.env; done
[ $MODE != new ] || sed -i '/^TRADE_DOMAIN/d;/^TRADE_GITHUB/d;/^TRADE_OAUTH/d' /host/remote.env
mkdir -p /tls /etc/trade /srv/trade-private /tg; cp /host/remote.env /etc/trade/remote.env; cd /tls
openssl req -x509 -newkey rsa:2048 -nodes -keyout ca.key -out ca.pem -days 9 -subj /CN=test-ca -addext "keyUsage=critical,keyCertSign,cRLSign" 2>/dev/null
openssl req -newkey rsa:2048 -nodes -keyout s.key -out s.csr -subj /CN=api.telegram.org 2>/dev/null
printf 'subjectAltName=DNS:api.telegram.org\nauthorityKeyIdentifier=keyid\nkeyUsage=digitalSignature\n' > e
openssl x509 -req -in s.csr -CA ca.pem -CAkey ca.key -CAcreateserial -days 9 -extfile e -out s.pem 2>/dev/null; chmod 644 s.key
cp ca.pem /usr/local/share/ca-certificates/t.crt; update-ca-certificates 2>/dev/null; echo 10.99.0.2 api.telegram.org >> /etc/hosts
sed -i 's/127.0.0.1", 443/0.0.0.0", 443/' /host/bin/telegram.py
setsid python3 /host/bin/journald.py >/dev/null 2>&1 &
docker network create --subnet 10.99.0.0/24 tg >/dev/null
docker run -d --name tg --network tg --ip 10.99.0.2 --user 0:0 -v /tg:/tmp -v /tls:/tls:ro -v /host/bin:/b:ro --entrypoint python $SVC /b/telegram.py >/dev/null
echo x > /srv/trade-private/github-client-secret; python3 -c 'import base64,os,sys;sys.stdout.write(base64.urlsafe_b64encode(os.urandom(32)).decode())' > /srv/trade-private/oauth-cookie-secret
chown 1000:1000 /srv/trade-private/*; chmod 400 /srv/trade-private/*
for d in "" /dolt /dolt/paper /ledgers /dolt-backups /dolt-backups/origin /market; do install -d -m 755 -o 1000 -g 1000 /srv/trade$d; done; install -d -m 700 -o 1000 -g 1000 /srv/trade/paper-tmp
seed() { LINE=$1  # LINE SERVICE-IMAGE: the published ledger of that line, by that version's own first start
rm -rf /seed /srv/trade/dolt-backups/origin; install -d -m 755 -o 1000 -g 1000 /srv/trade/dolt-backups/origin
docker run -d --name seed -v /seed:/seed --user 0:0 $2 python -m cli.main ledger service run --service-root=/seed/s --data-dir=/seed/d --backup-root=/seed/b --research-origin=local --port=13330 >/dev/null
for i in $(seq 120); do [ -d /seed/d/research/.dolt ] && break; sleep 1; done; sleep 25; docker stop -t 30 seed >/dev/null; docker rm seed >/dev/null
docker run --rm -v /srv/trade:/srv/trade -v /seed:/seed --user 0:0 -e HOME=/tmp -e LINE=$LINE -w /seed/d/research --entrypoint sh $2 -c 'dolt remote add origin file:///srv/trade/dolt-backups/origin; dolt push origin main && dolt push origin line/$LINE; chown -R 1000:1000 /srv/trade/dolt-backups/origin' 2>&1 | tail -3
}
[ $MODE = stay ] && seed v0.9 $SVC || seed v0.10 $SVC
cp -a /host/app /opt/trade-app; cd /opt/trade-app
docker compose --env-file /etc/trade/remote.env -f deploy/compose.yaml -f deploy/remote/compose.yaml up -d --wait 2>&1 | tail -6
install -d -m 755 /var/lib/trade-exec; install -d -m 2750 /var/lib/trade-exec/run; install -d -m 700 /var/lib/trade-exec/passphrase
admit $FIRST; sh deploy/remote/install-release.sh 2>&1 | tail -12
install -d -m 700 /var/lib/trade-release/live-root/notify; python3 -c "
import json;open('/var/lib/trade-release/live-root/notify/telegram.json','w').write(json.dumps({'bot_token':'1234567890:'+'A'*35,'chat_id':1}))"; chmod 600 /var/lib/trade-release/live-root/notify/telegram.json
