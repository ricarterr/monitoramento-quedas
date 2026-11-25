# Monitoramento de quedas

Protótipo em Python para acompanhar uma câmera local e registrar possíveis quedas. A prévia mostra o vídeo, o esqueleto e o estado de cada pessoa. Os incidentes ficam no computador e podem ser enviados pelo Telegram ou WhatsApp quando um canal é configurado.

## Rodar no Windows

Com Python 3.10 a 3.12 e FFmpeg no PATH, abra o PowerShell na pasta do projeto:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\iniciar-windows.ps1 -Preview
```

Na primeira execução, o script prepara o ambiente Python e baixa o modelo. A fonte padrão é a webcam. Para testar com uma gravação, acrescente `-Source 'C:\Videos\teste.mp4'`. Para uma câmera de rede, copie `.env.example` para `.env` e configure o endereço RTSP em `SOURCE`. Pressione **Q** na prévia para sair.

## Como funciona

```mermaid
flowchart LR
    A["Câmera, webcam ou gravação"] --> B["Captura de vídeo"]
    B --> C["YOLOv8-Pose e ByteTrack"]
    C --> D["Histórico de postura por pessoa"]
    D --> E["Prévia com esqueleto e estado"]
    D --> F["Snapshot e clipe"]
    F --> G["Telegram ou WhatsApp, se configurado"]
```

O YOLO estima os pontos do corpo e o ByteTrack mantém um ID por pessoa. O OpenCV suaviza o esqueleto e acompanha pontos brevemente ocultos. A avaliação considera a descida de ombros e quadril, a rotação do tronco e quanto tempo a pessoa permanece em posição baixa. Com `ELEVATED_FALLS=1`, o detector também avalia quedas em etapas que terminam com a pessoa sentada ou deitada.

| Cor | Estado |
| --- | --- |
| Verde | Pessoa identificada e monitorada |
| Amarelo | Desequilíbrio ou possível queda em verificação |
| Vermelho | Queda detectada ou postura suspeita, conforme o texto na caixa |

Os snapshots e clipes ficam em `artifacts/`. O giro automático é opcional e exige uma câmera que aceite comandos ONVIF PTZ. Endereços de câmeras, credenciais e gravações ficam no ambiente local.

## Testes e próximos passos

Execute `python verificar_quedas.py` para testar sete sequências sintéticas, incluindo queda direta, tropeço com apoio, recuperação e sentar devagar. Para avaliar a precisão numa instalação, use gravações consentidas com o enquadramento da câmera em condições de dia e de noite.

[Arquitetura, Docker, câmeras e roadmap](ARQUITETURA.md)
