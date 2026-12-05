import json
import logging
import os
import random
import time
from datetime import datetime, timezone
from flask import Flask, jsonify, request

LOG_DIR = os.environ.get("LOG_DIR", "/var/log/grp08-app")
LOG_FILE = os.path.join(LOG_DIR, "app.log")
os.makedirs(LOG_DIR, exist_ok=True)


class JsonFormatter(logging.Formatter):
    def format(self, record):
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "message": record.getMessage(),
        }
        if hasattr(record, "extra_fields"):
            payload.update(record.extra_fields)
        return json.dumps(payload)


logger = logging.getLogger("grp08-app")
logger.setLevel(logging.INFO)
handler = logging.FileHandler(LOG_FILE)
handler.setFormatter(JsonFormatter())
logger.addHandler(handler)

app = Flask(__name__)


def log_request(level, message, status, start_time):
    latency_ms = round((time.time() - start_time) * 1000, 2)
    extra = {
        "method": request.method,
        "path": request.path,
        "status": status,
        "latency_ms": latency_ms,
        "remote_addr": request.remote_addr,
    }
    logger.log(level, message, extra={"extra_fields": extra})


@app.route("/health", methods=["GET"])
def health():
    start = time.time()
    log_request(logging.INFO, "Health check passed", 200, start)
    return jsonify({"status": "healthy"}), 200


@app.route("/", methods=["GET"])
def index():
    start = time.time()
    log_request(logging.INFO, "Root endpoint served", 200, start)
    return jsonify({"service": "grp08-self-healing-app", "status": "ok"}), 200


@app.route("/api/work", methods=["GET"])
def work():
    start = time.time()
    time.sleep(random.uniform(0.02, 0.08))
    log_request(logging.INFO, "Work processed successfully", 200, start)
    return jsonify({"result": "processed"}), 200


@app.route("/fail/error", methods=["GET"])
def fail_error():
    start = time.time()
    log_request(
        logging.ERROR,
        "DatabaseConnectionError: timed out connecting to primary DB pool",
        500,
        start,
    )
    return jsonify({"error": "Internal Server Error"}), 500


@app.route("/fail/slow", methods=["GET"])
def fail_slow():
    start = time.time()
    delay = min(float(request.args.get("delay", 3.0)), 10.0)
    time.sleep(delay)
    log_request(logging.WARNING, f"Slow response simulated ({delay}s)", 200, start)
    return jsonify({"status": "slow_ok", "delay_seconds": delay}), 200


@app.route("/fail/crash", methods=["POST", "GET"])
def fail_crash():
    start = time.time()
    log_request(
        logging.CRITICAL,
        "FatalWorkerCrash: unrecoverable memory corruption simulated, exiting process",
        500,
        start,
    )
    os._exit(1)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
