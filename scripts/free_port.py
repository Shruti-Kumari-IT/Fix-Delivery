"""Print the first free localhost port from a preferred list (used by START.bat)."""
import socket

for port in (8000, 8765, 8899, 9000, 9876, 10080):
    s = socket.socket()
    try:
        s.bind(("127.0.0.1", port))
    except OSError:
        continue
    finally:
        s.close()
    print(port)
    break
