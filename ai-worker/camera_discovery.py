from concurrent.futures import ThreadPoolExecutor
from ipaddress import IPv4Address, ip_address
import re
import socket
import subprocess
import time
from urllib.parse import urlsplit
from uuid import uuid4
from xml.etree import ElementTree as ET

from onvif_source import CameraConnectionError, onvif_stream


def discover_cameras():
    cameras = {}
    probe = (f'<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope" '
             f'xmlns:a="http://schemas.xmlsoap.org/ws/2004/08/addressing" '
             f'xmlns:d="http://schemas.xmlsoap.org/ws/2005/04/discovery" '
             f'xmlns:n="http://www.onvif.org/ver10/network/wsdl"><s:Header>'
             f'<a:MessageID>urn:uuid:{uuid4()}</a:MessageID><a:To>urn:schemas-xmlsoap-org:ws:2005:04:discovery</a:To>'
             f'<a:Action>http://schemas.xmlsoap.org/ws/2005/04/discovery/Probe</a:Action>'
             f'</s:Header><s:Body><d:Probe><d:Types>n:NetworkVideoTransmitter</d:Types></d:Probe></s:Body></s:Envelope>')
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.settimeout(.35)
        sock.sendto(probe.encode(), ("239.255.255.250", 3702))
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            try:
                raw, (host, _) = sock.recvfrom(16384)
                response = ET.fromstring(raw)
                if not local_address(host):
                    continue
                for value in response.findall('.//{*}ProbeMatch/{*}XAddrs'):
                    for url in (value.text or "").split():
                        parsed = urlsplit(url)
                        if parsed.scheme == "http" and parsed.hostname == host:
                            cameras[host] = parsed.port or 80
                            break
            except (TimeoutError, ET.ParseError, ValueError):
                continue

    # Alguns modelos ONVIF não anunciam por multicast. Consulte vizinhos já
    # conhecidos pelo Windows, sem descobrir credenciais ou varrer a sub-rede.
    try:
        neighbors = subprocess.check_output(["arp", "-a"], timeout=3,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).decode(errors="replace")
    except (OSError, subprocess.SubprocessError):
        return sorted(cameras.items())
    hosts = [host for host in dict.fromkeys(re.findall(r"(?m)^\s+(\d+\.\d+\.\d+\.\d+)\s+", neighbors))
             if local_address(host) and host not in cameras][:32]

    def probe_neighbor(host):
        for port in (5000, 80):
            try:
                if onvif_stream(host, port, "", "", timeout=.5, probe_only=True):
                    return host, port
            except (CameraConnectionError, ValueError):
                continue

    with ThreadPoolExecutor(max_workers=8) as pool:
        cameras.update(item for item in pool.map(probe_neighbor, hosts) if item)
    return sorted(cameras.items())


def local_address(host):
    address = ip_address(host)
    return isinstance(address, IPv4Address) and any(host.startswith(prefix) for prefix in ("10.", "192.168.", "172.")) and address.is_private
