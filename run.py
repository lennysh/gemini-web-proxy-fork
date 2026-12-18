import os
import sys
import uvicorn

if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    uvicorn.run(
        "server:app",
        # Loopback by default; the container image sets GEMINI_HOST=0.0.0.0
        # (publish the port to 127.0.0.1 only on the host).
        host=os.environ.get("GEMINI_HOST", "127.0.0.1"),
        port=int(os.environ.get("GEMINI_PORT", "8080")),
        log_level="info"
    )
