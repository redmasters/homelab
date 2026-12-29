#!/usr/bin/env python3
"""Dashboard LAN do homelab.

Serve uma pagina estatica e uma API somente leitura/controle basico dos
containers. Escuta apenas no IP da LAN configurado; nao e exposto na tailnet
nem pela VPS. Configuracao em /etc/homelab-dashboard/config.json.
"""

import fcntl
import glob
import http.client
import json
import os
import re
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import quote, urlparse

CONFIG_PATH = os.environ.get(
    "HOMELAB_DASHBOARD_CONFIG", "/etc/homelab-dashboard/config.json"
)
INDEX_PATH = os.environ.get(
    "HOMELAB_DASHBOARD_HTML", "/usr/local/lib/homelab-dashboard/index.html"
)
DOCKER_SOCKET = os.environ.get(
    "HOMELAB_DASHBOARD_DOCKER_SOCKET", "/var/run/docker.sock"
)
LOCK_PATH = os.environ.get(
    "HOMELAB_DASHBOARD_LOCK", "/run/homelab-on-demand.lock"
)
STORAGE_PATH = os.environ.get("HOMELAB_DASHBOARD_STORAGE_PATH", "/srv/homelab")

VALID_ACTIONS = ("start", "stop", "restart")


def load_config():
    with open(CONFIG_PATH, "r", encoding="utf-8") as fh:
        return json.load(fh)


CONFIG = load_config()
LAN_IP = str(CONFIG.get("lan_ip", "127.0.0.1"))
PORT = int(CONFIG.get("port", 8090))
LAN_INTERFACE = str(CONFIG.get("lan_interface", "enp2s0f1"))
SERVICES = CONFIG.get("services", [])
SERVICE_BY_ID = {svc["id"]: svc for svc in SERVICES}
FOUNDRY_ENABLED = bool(CONFIG.get("foundry_enabled", False))
IDLE_STOP_ENABLED = bool(CONFIG.get("idle_stop_enabled", False))
IDLE_SERVICES = set(CONFIG.get("idle_services", [])) if IDLE_STOP_ENABLED else set()
HOSTNAME = str(CONFIG.get("hostname", socket.gethostname()))
ALLOWED_HOSTS = {
    "%s:%d" % (LAN_IP, PORT),
    "%s:%d" % (HOSTNAME.lower(), PORT),
    "%s.local:%d" % (HOSTNAME.lower(), PORT),
}


# ---------------------------------------------------------------------------
# Metricas do host
# ---------------------------------------------------------------------------

_metrics_lock = threading.Lock()
_metrics = {"cpu_percent": 0, "rx_bps": 0.0, "tx_bps": 0.0}


def _read_cpu_times():
    with open("/proc/stat", "r", encoding="utf-8") as fh:
        parts = fh.readline().split()
    values = [int(v) for v in parts[1:]]
    idle = values[3] + (values[4] if len(values) > 4 else 0)
    return idle, sum(values)


def _read_net_bytes(interface):
    try:
        with open("/proc/net/dev", "r", encoding="utf-8") as fh:
            lines = fh.readlines()[2:]
    except OSError:
        return None
    for line in lines:
        if ":" not in line:
            continue
        name, data = line.split(":", 1)
        if name.strip() != interface:
            continue
        fields = data.split()
        if len(fields) >= 9:
            return int(fields[0]), int(fields[8])
    return None


class MetricsSampler(threading.Thread):
    daemon = True

    def run(self):
        prev_idle, prev_total = _read_cpu_times()
        prev_net = _read_net_bytes(LAN_INTERFACE)
        prev_time = time.monotonic()
        while True:
            time.sleep(1.0)
            try:
                now = time.monotonic()
                idle, total = _read_cpu_times()
                net = _read_net_bytes(LAN_INTERFACE)
                dt = now - prev_time
                if dt <= 0:
                    continue
                cpu_percent = _metrics["cpu_percent"]
                if total > prev_total:
                    total_delta = total - prev_total
                    idle_delta = idle - prev_idle
                    cpu_percent = round(
                        max(0.0, min(100.0, (total_delta - idle_delta) * 100.0 / total_delta))
                    )
                rx_bps = _metrics["rx_bps"]
                tx_bps = _metrics["tx_bps"]
                if net is not None and prev_net is not None:
                    rx_bps = max(0.0, (net[0] - prev_net[0]) / dt)
                    tx_bps = max(0.0, (net[1] - prev_net[1]) / dt)
                elif net is None:
                    rx_bps = tx_bps = 0.0
                with _metrics_lock:
                    _metrics["cpu_percent"] = int(cpu_percent)
                    _metrics["rx_bps"] = rx_bps
                    _metrics["tx_bps"] = tx_bps
                prev_idle, prev_total = idle, total
                prev_net = net
                prev_time = now
            except Exception:
                # Metricas sao opcionais; nunca derrubam a API.
                time.sleep(1.0)


def _read_cpu_model():
    try:
        with open("/proc/cpuinfo", "r", encoding="utf-8") as fh:
            for line in fh:
                if line.lower().startswith("model name"):
                    raw = line.split(":", 1)[1].strip()
                    break
            else:
                raw = ""
    except OSError:
        raw = ""
    model = re.sub(r"\s+", " ", raw)
    model = re.sub(r"\((R|TM|r|tm)\)", "", model)
    model = re.sub(r"\b\d+-Core\b", "", model, flags=re.IGNORECASE)
    model = re.sub(r"\bProcessor\b", "", model, flags=re.IGNORECASE)
    model = re.sub(r"\bIntel\b", "", model, flags=re.IGNORECASE)
    model = re.sub(r"\bCore\b", "", model, flags=re.IGNORECASE)
    model = re.sub(r"\s+CPU\s+@.*$", "", model, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", model).strip(" -")


def _read_temperature():
    # Prefere sensores de CPU; se nao houver, usa sensores termicos genericos
    # e, por ultimo, qualquer hwmon valido.
    cpu_values = []
    other_values = []
    for path in glob.glob("/sys/class/thermal/thermal_zone*/temp"):
        zone_type = ""
        try:
            with open(os.path.join(os.path.dirname(path), "type"), "r", encoding="utf-8") as fh:
                zone_type = fh.read().strip().lower()
        except OSError:
            pass
        try:
            with open(path, "r", encoding="utf-8") as fh:
                temp = int(fh.read().strip()) / 1000.0
        except (OSError, ValueError):
            continue
        if not 10.0 <= temp <= 115.0:
            continue
        if any(tag in zone_type for tag in ("cpu", "x86_pkg_temp", "soc", "acpitz")):
            cpu_values.append(temp)
        else:
            other_values.append(temp)

    for hwmon_dir in glob.glob("/sys/class/hwmon/hwmon*"):
        chip = ""
        try:
            with open(os.path.join(hwmon_dir, "name"), "r", encoding="utf-8") as fh:
                chip = fh.read().strip().lower()
        except OSError:
            pass
        is_cpu = any(tag in chip for tag in ("coretemp", "k10temp", "zenpower", "cpu"))
        for path in glob.glob(os.path.join(hwmon_dir, "temp*_input")):
            try:
                with open(path, "r", encoding="utf-8") as fh:
                    temp = int(fh.read().strip()) / 1000.0
            except (OSError, ValueError):
                continue
            if not 10.0 <= temp <= 115.0:
                continue
            if is_cpu:
                cpu_values.append(temp)
            else:
                other_values.append(temp)

    values = cpu_values or other_values
    return round(max(values)) if values else None


def _read_memory():
    info = {}
    try:
        with open("/proc/meminfo", "r", encoding="utf-8") as fh:
            for line in fh:
                if ":" not in line:
                    continue
                key, raw = line.split(":", 1)
                parts = raw.split()
                if parts:
                    info[key] = int(parts[0]) * 1024
    except (OSError, ValueError):
        return {"percent": 0, "used_bytes": 0, "total_bytes": 0}
    total = info.get("MemTotal", 0)
    available = info.get("MemAvailable", info.get("MemFree", 0))
    used = max(0, total - available)
    percent = round(used * 100 / total) if total else 0
    return {"percent": percent, "used_bytes": used, "total_bytes": total}


def _read_storage():
    path = STORAGE_PATH if os.path.exists(STORAGE_PATH) else "/"
    try:
        stat = os.statvfs(path)
    except OSError:
        return {"percent": 0, "used_bytes": 0, "total_bytes": 0}
    total = stat.f_blocks * stat.f_frsize
    free = stat.f_bavail * stat.f_frsize
    used = max(0, total - free)
    percent = round(used * 100 / total) if total else 0
    return {"percent": percent, "used_bytes": used, "total_bytes": total}


def _read_uptime():
    try:
        with open("/proc/uptime", "r", encoding="utf-8") as fh:
            return round(float(fh.read().split()[0]))
    except (OSError, ValueError):
        return 0


def _read_os_name():
    name = ""
    try:
        with open("/etc/os-release", "r", encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("PRETTY_NAME="):
                    name = line.split("=", 1)[1].strip().strip('"')
                    break
    except OSError:
        pass
    return name or "Linux"


CPU_MODEL = _read_cpu_model()
OS_NAME = _read_os_name()


# ---------------------------------------------------------------------------
# Docker API via unix socket
# ---------------------------------------------------------------------------

class DockerError(Exception):
    pass


class UnixHTTPConnection(http.client.HTTPConnection):
    def __init__(self, socket_path, timeout=5):
        super().__init__("localhost", timeout=timeout)
        self.socket_path = socket_path

    def connect(self):
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(self.timeout)
        sock.connect(self.socket_path)
        self.sock = sock


def docker_request(method, path, timeout=5):
    conn = UnixHTTPConnection(DOCKER_SOCKET, timeout=timeout)
    try:
        conn.request(method, path, headers={"Host": "localhost"})
        response = conn.getresponse()
        body = response.read()
        return response.status, body
    except (OSError, http.client.HTTPException) as exc:
        raise DockerError(str(exc)) from exc
    finally:
        conn.close()


def _map_container_state(state):
    health = (state.get("Health") or {}).get("Status")
    if state.get("Running"):
        if health == "unhealthy":
            return "error"
        if health == "starting":
            return "starting"
        return "active"
    if state.get("Restarting"):
        return "error"
    if state.get("Dead") or state.get("OOMKilled"):
        return "error"
    return "inactive"


def _service_enabled(service):
    if service["id"] == "foundry":
        return FOUNDRY_ENABLED
    return True


def collect_services():
    docker_ok = True
    result = []
    for service in SERVICES:
        service_id = service["id"]
        container = service.get("container", service_id)
        enabled = _service_enabled(service)
        status = "inactive"
        if not enabled:
            status = "inactive"
        else:
            try:
                code, body = docker_request(
                    "GET", "/containers/" + quote(container, safe="") + "/json", timeout=2
                )
                if code == 200:
                    data = json.loads(body)
                    status = _map_container_state(data.get("State") or {})
                elif code == 404:
                    status = "error"
                else:
                    status = "error"
            except (DockerError, ValueError):
                docker_ok = False
                status = "error"
        result.append(
            {
                "id": service_id,
                "port": int(service.get("port", 0)),
                "status": status,
                "enabled": enabled,
                "idle_stop": _service_idle_stop(service),
            }
        )
    return result, docker_ok


def _service_idle_stop(service):
    return service["id"] in IDLE_SERVICES and _service_enabled(service)


def perform_action(service_id, action):
    if action not in VALID_ACTIONS:
        raise ValueError("acao invalida")
    service = SERVICE_BY_ID.get(service_id)
    if service is None:
        raise KeyError("servico desconhecido")
    if not _service_enabled(service):
        raise RuntimeError("servico desativado")
    container = service.get("container", service_id)
    path = "/containers/" + quote(container, safe="") + "/" + action
    if action in ("stop", "restart"):
        path += "?t=20"
    # Serializa com homelab-wake e homelab-idle-gc (mesmo lock).
    lock_fd = os.open(LOCK_PATH, os.O_CREAT | os.O_RDWR, 0o644)
    try:
        fcntl.flock(lock_fd, fcntl.LOCK_EX)
        code, body = docker_request("POST", path, timeout=35)
    finally:
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_UN)
        finally:
            os.close(lock_fd)
    if code in (204, 304):
        return
    detail = ""
    try:
        detail = json.loads(body).get("message", "")
    except ValueError:
        detail = body.decode("utf-8", "replace").strip()
    raise RuntimeError(detail or "Docker retornou HTTP %s" % code)


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------

def build_status():
    with _metrics_lock:
        metrics = dict(_metrics)
    services, docker_ok = collect_services()
    return {
        "hostname": HOSTNAME,
        "lan_ip": LAN_IP,
        "lan_interface": LAN_INTERFACE,
        "timezone": CONFIG.get("timezone", "America/Fortaleza"),
        "location_label": CONFIG.get("location_label", "Fortaleza (BRT)"),
        "os": OS_NAME,
        "uptime_seconds": _read_uptime(),
        "cpu": {
            "percent": metrics["cpu_percent"],
            "model": CPU_MODEL,
            "temp_c": _read_temperature(),
        },
        "memory": _read_memory(),
        "storage": _read_storage(),
        "network": {
            "interface": LAN_INTERFACE,
            "rx_bytes_per_sec": round(metrics["rx_bps"], 1),
            "tx_bytes_per_sec": round(metrics["tx_bps"], 1),
        },
        "services": services,
        "docker_available": docker_ok,
        "generated_at": int(time.time()),
    }


class DashboardHandler(BaseHTTPRequestHandler):
    server_version = "HomelabDashboard/1.0"

    def log_message(self, fmt, *args):
        # Evita poluir o journal com um log por polling.
        return

    def _send(self, status, content_type, body, extra_headers=None):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        if extra_headers:
            for key, value in extra_headers.items():
                self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _send_json(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send(
            status,
            "application/json; charset=utf-8",
            body,
            {"Cache-Control": "no-store"},
        )

    def _host_allowed(self):
        host = (self.headers.get("Host") or "").strip().lower()
        return host in ALLOWED_HOSTS

    def _reject_host(self):
        # Bloqueia DNS rebinding: so aceita o IP/hostname configurados.
        if self._host_allowed():
            return False
        self._send_json(403, {"error": "host nao permitido"})
        return True

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        if self._reject_host():
            return
        path = urlparse(self.path).path
        if path in ("/", "/index.html"):
            try:
                with open(INDEX_PATH, "r", encoding="utf-8") as fh:
                    html = fh.read()
            except OSError:
                self._send(500, "text/plain; charset=utf-8", "dashboard ausente\n")
                return
            csp = (
                "default-src 'self'; "
                "img-src 'self' data: https://cdn.jsdelivr.net; "
                "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
                "font-src https://fonts.gstatic.com; "
                "script-src 'self' 'unsafe-inline'; "
                "connect-src 'self'; "
                "base-uri 'none'; frame-ancestors 'none'; form-action 'none'"
            )
            self._send(
                200,
                "text/html; charset=utf-8",
                html,
                {
                    "Cache-Control": "no-cache",
                    "Content-Security-Policy": csp,
                },
            )
            return
        if path == "/api/status":
            try:
                self._send_json(200, build_status())
            except Exception as exc:
                self._send_json(500, {"error": "falha ao ler status", "detail": str(exc)})
            return
        if path == "/favicon.ico":
            self._send(204, "image/x-icon", b"")
            return
        self._send(404, "text/plain; charset=utf-8", "nao encontrado\n")

    def _same_origin(self):
        host = (self.headers.get("Host") or "").strip().lower()
        origin = self.headers.get("Origin")
        if origin:
            parsed = urlparse(origin)
            if parsed.scheme != "http" or parsed.netloc.lower() != host:
                return False
        return self._host_allowed()

    def do_POST(self):
        if self._reject_host():
            return
        path = urlparse(self.path).path
        match = re.fullmatch(r"/api/services/([a-z0-9_-]+)/(start|stop|restart)", path)
        if not match:
            self._send_json(404, {"error": "rota desconhecida"})
            return
        try:
            length = max(0, int(self.headers.get("Content-Length") or 0))
        except ValueError:
            length = 0
        if length > 0:
            self.rfile.read(min(length, 4096))
        if self.headers.get("X-Homelab-Dashboard") != "1" or not self._same_origin():
            self._send_json(403, {"error": "origem nao permitida"})
            return
        service_id, action = match.group(1), match.group(2)
        try:
            perform_action(service_id, action)
        except KeyError:
            self._send_json(404, {"error": "servico desconhecido"})
            return
        except ValueError:
            self._send_json(400, {"error": "acao invalida"})
            return
        except RuntimeError as exc:
            message = str(exc)
            status = 409 if message == "servico desativado" else 502
            self._send_json(status, {"error": message})
            return
        except DockerError:
            self._send_json(502, {"error": "Docker indisponivel"})
            return
        except OSError:
            self._send_json(500, {"error": "falha ao executar acao"})
            return
        self._send_json(200, {"ok": True, "service": service_id, "action": action})


class DashboardServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def main():
    MetricsSampler().start()
    server = DashboardServer((LAN_IP, PORT), DashboardHandler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
