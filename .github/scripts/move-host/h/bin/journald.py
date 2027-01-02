import os, socket
os.makedirs("/run/systemd/journal", exist_ok=True)
p = "/run/systemd/journal/socket"
if os.path.exists(p): os.unlink(p)
s = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM); s.bind(p); os.chmod(p, 0o666)
while True: s.recv(1 << 20)
