"""Start the Local Agent web UI (accessible from your phone on the same Wi‑Fi)."""
import socket
import uvicorn


def local_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"


if __name__ == "__main__":
    ip = local_ip()
    print("\n  Local Agent UI")
    print(f"  On this PC:  http://127.0.0.1:8000")
    print(f"  On your phone: http://{ip}:8000")
    print("  (Same Wi‑Fi required)\n")
    uvicorn.run("app:app", host="0.0.0.0", port=8000, reload=True)
