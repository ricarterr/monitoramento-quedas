import base64
import hashlib
import secrets
from datetime import datetime, timezone
from urllib.parse import quote, urlsplit, urlunsplit
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

import requests
from requests.auth import HTTPDigestAuth


DEVICE = "http://www.onvif.org/ver10/device/wsdl"
MEDIA = "http://www.onvif.org/ver10/media/wsdl"
SCHEMA = "http://www.onvif.org/ver10/schema"
WSSE = "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-secext-1.0.xsd"
WSU = "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-utility-1.0.xsd"
TOKEN = "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-username-token-profile-1.0"


DEFAULT_PORTS = (80, 5000, 8080, 8000, 8899)


class CameraConnectionError(Exception):
    pass


class CameraAccessError(CameraConnectionError):
    pass


def security_header(username, password):
    if not username:
        return ""
    nonce = secrets.token_bytes(20)
    created = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    digest = base64.b64encode(hashlib.sha1(nonce + created.encode() + password.encode()).digest()).decode()
    return (f'<s:Header><w:Security xmlns:w="{WSSE}" xmlns:u="{WSU}"><w:UsernameToken>'
            f'<w:Username>{escape(username)}</w:Username>'
            f'<w:Password Type="{TOKEN}#PasswordDigest">{digest}</w:Password>'
            f'<w:Nonce>{base64.b64encode(nonce).decode()}</w:Nonce><u:Created>{created}</u:Created>'
            '</w:UsernameToken></w:Security></s:Header>')


def onvif_stream(ip, port, username, password, stopped=None, timeout=3, probe_only=False):
    host = f"[{ip}]" if ":" in ip else ip
    ports = (port,) if port is not None else DEFAULT_PORTS

    def at_camera(url, schemes, credentials=False):
        parsed = urlsplit(url)
        if parsed.scheme not in schemes or not parsed.hostname:
            raise CameraConnectionError("A câmera retornou um endereço de vídeo incompatível.")
        authority = f"{host}:{parsed.port}" if parsed.port else host
        if credentials and username:
            authority = f"{quote(username, safe='')}:{quote(password, safe='')}@{authority}"
        return urlunsplit((parsed.scheme, authority, parsed.path, parsed.query, ""))

    with requests.Session() as session:
        session.trust_env = False
        if username:
            session.auth = HTTPDigestAuth(username, password)

        def call(url, namespace, action, payload=""):
            envelope = (f'<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope" '
                        f'xmlns:t="{namespace}" xmlns:tt="{SCHEMA}">'
                        f'{security_header(username, password)}<s:Body><t:{action}>{payload}'
                        f'</t:{action}></s:Body></s:Envelope>')
            try:
                response = session.post(url, data=envelope.encode(), timeout=timeout, allow_redirects=False,
                                        headers={"Content-Type": f'application/soap+xml; charset=utf-8; action="{namespace}/{action}"'})
            except requests.RequestException as error:
                raise CameraConnectionError("Sem resposta ONVIF. Confira o IP, a porta e a rede da câmera.") from error
            if response.status_code in (401, 403):
                raise CameraAccessError("A câmera recusou o acesso. Confira o usuário e a senha ONVIF.")
            try:
                result = ET.fromstring(response.content)
            except ET.ParseError as error:
                raise CameraConnectionError("O endereço respondeu, mas não retornou ONVIF. Confira a porta e a configuração da câmera.") from error
            if result.find('.//{*}Fault') is not None or not response.ok:
                raise CameraConnectionError("A câmera recusou a solicitação ONVIF. Confira o acesso e se o serviço está ativado.")
            return result

        last_error = None
        for candidate in ports:
            if stopped and stopped():
                return None
            device = f"http://{host}:{candidate}/onvif/device_service"
            try:
                capabilities = call(device, DEVICE, "GetCapabilities", "<t:Category>Media</t:Category>")
            except CameraAccessError:
                raise
            except CameraConnectionError as error:
                last_error = error
                continue
            endpoint = capabilities.findtext(".//{*}Media/{*}XAddr")
            if endpoint:
                break
            last_error = CameraConnectionError("A câmera não informou um serviço ONVIF Media compatível.")
        else:
            if port is not None:
                raise last_error
            raise CameraConnectionError("ONVIF não encontrado nas portas testadas. Confira o IP, a rede e se ONVIF está ativado.")
        service = at_camera(endpoint.strip(), {"http", "https"})
        if probe_only:
            return service
        profiles = call(service, MEDIA, "GetProfiles")
        profile = next((item.get("token") for item in profiles.findall(".//{*}Profiles") if item.get("token")), None)
        if not profile:
            raise CameraConnectionError("A câmera não retornou um perfil de vídeo ONVIF.")
        stream = call(service, MEDIA, "GetStreamUri", "<t:StreamSetup><tt:Stream>RTP-Unicast</tt:Stream>"
                      "<tt:Transport><tt:Protocol>RTSP</tt:Protocol></tt:Transport></t:StreamSetup>"
                      f"<t:ProfileToken>{escape(profile)}</t:ProfileToken>")
        uri = stream.findtext(".//{*}MediaUri/{*}Uri")
        if not uri:
            raise CameraConnectionError("A câmera não informou o endereço do vídeo.")
        return at_camera(uri.strip(), {"rtsp", "rtsps"}, credentials=True)
