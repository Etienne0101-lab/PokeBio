"""Background worker entry point (ingestion / model generation jobs).

v1.0: a minimal Redis-backed job loop placeholder. Long-running operations
return job IDs from the API; the worker picks them up here. In local/dev
mode the API runs jobs synchronously, so the worker is optional.
"""
import os
import time

def main() -> None:
    redis_url = os.environ.get("REDIS_URL", "redis://redis:6379/0")
    print(f"POKÉBIO worker started (broker {redis_url}). Waiting for jobs...")
    try:
        while True:
            time.sleep(30)  # v1.0: no queued jobs yet; loop keeps the service alive
    except KeyboardInterrupt:
        print("Worker stopped.")

if __name__ == "__main__":
    main()
