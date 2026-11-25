import os
from urllib.parse import quote

import requests


def _post(url, **kwargs):
    # Evite registrar URLs, cabeçalhos e dados de requisições que possam conter credenciais.
    response = requests.post(url, timeout=(5, 45), **kwargs)
    if not response.ok:
        raise RuntimeError(f"HTTP {response.status_code}")
    return response.json()


def telegram(message, photo, video):
    token = os.environ["TELEGRAM_TOKEN"]
    chat = os.environ["TELEGRAM_CHAT_ID"]
    base = f"https://api.telegram.org/bot{token}"
    with photo.open("rb") as image:
        result = _post(f"{base}/sendPhoto", data={"chat_id": chat, "caption": message},
                       files={"photo": image})
        if not result.get("ok"):
            raise RuntimeError("O Telegram rejeitou a foto")
    with video.open("rb") as clip:
        result = _post(f"{base}/sendVideo", data={"chat_id": chat, "supports_streaming": "true"},
                       files={"video": ("incident.mp4", clip, "video/mp4")})
        if not result.get("ok"):
            raise RuntimeError("O Telegram rejeitou o vídeo")


def whatsapp_cloud(message, photo, video):
    version = os.environ["WA_GRAPH_VERSION"]
    phone = os.environ["WA_PHONE_ID"]
    base = f"https://graph.facebook.com/{version}/{phone}"
    headers = {"Authorization": f"Bearer {os.environ['WA_TOKEN']}"}
    text = message.replace("\n", " | ")
    for path, media_type, mime, template_key in (
        (photo, "image", "image/jpeg", "WA_IMAGE_TEMPLATE"),
        (video, "video", "video/mp4", "WA_TEMPLATE"),
    ):
        with path.open("rb") as attachment:
            upload = _post(f"{base}/media", headers=headers, data={"messaging_product": "whatsapp"},
                           files={"file": (path.name, attachment, mime)})
        _post(f"{base}/messages", headers=headers, json={
            "messaging_product": "whatsapp", "to": os.environ["WA_TO"], "type": "template",
            "template": {
                "name": os.environ[template_key],
                "language": {"code": os.getenv("WA_LANG", "pt_BR")},
                "components": [
                    {"type": "header",
                     "parameters": [{"type": media_type, media_type: {"id": upload["id"]}}]},
                    {"type": "body", "parameters": [{"type": "text", "text": text}]},
                ],
            },
        })


def whatsapp_evolution(message, photo, video):
    import base64

    url = os.environ["EVOLUTION_URL"].rstrip("/")
    instance = quote(os.environ["EVOLUTION_INSTANCE"], safe="")
    for path, media_type, mime, caption in (
        (photo, "image", "image/jpeg", message), (video, "video", "video/mp4", "")
    ):
        _post(f"{url}/message/sendMedia/{instance}", headers={"apikey": os.environ["EVOLUTION_KEY"]},
              json={"number": os.environ["WA_TO"], "mediatype": media_type, "mimetype": mime,
                    "caption": caption, "fileName": path.name,
                    "media": base64.b64encode(path.read_bytes()).decode("ascii")})


def configured_channels():
    channels = []
    if os.getenv("TELEGRAM_TOKEN") or os.getenv("TELEGRAM_CHAT_ID"):
        channels.append(("telegram", telegram, ("TELEGRAM_TOKEN", "TELEGRAM_CHAT_ID")))
    provider = os.getenv("WHATSAPP_PROVIDER", "")
    if provider == "cloud":
        channels.append(("whatsapp", whatsapp_cloud,
                         ("WA_GRAPH_VERSION", "WA_PHONE_ID", "WA_TOKEN", "WA_TO", "WA_TEMPLATE",
                          "WA_IMAGE_TEMPLATE")))
    elif provider == "evolution":
        channels.append(("whatsapp", whatsapp_evolution,
                         ("EVOLUTION_URL", "EVOLUTION_INSTANCE", "EVOLUTION_KEY", "WA_TO")))
    elif provider:
        raise ValueError("WHATSAPP_PROVIDER deve ser cloud ou evolution")
    for name, _, keys in channels:
        missing = [key for key in keys if not os.getenv(key)]
        if missing:
            raise ValueError(f"{name}: faltam {', '.join(missing)}")
    return [(name, send) for name, send, _ in channels]
