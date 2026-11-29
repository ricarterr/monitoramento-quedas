<div align="center">

# 🛡️ Monitoramento de quedas

**Visão computacional para acompanhar pessoas e registrar possíveis quedas.**

`Python` · `OpenCV` · `YOLOv8-Pose` · `Windows` · `RTSP`

[Começar](#-comece-pelo-windows) · [Como funciona](#-como-funciona) · [Configuração](#-configuração) · [Testes](#-testes)

</div>

O projeto roda no computador e recebe vídeo de uma câmera de rede, webcam ou gravação. Na prévia, você vê o esqueleto e o estado de cada pessoa. Quando há um incidente, o programa salva um clipe e uma imagem. Telegram e WhatsApp podem ser configurados para receber os alertas.

## 🚀 Comece pelo Windows

1. Tenha **Python 3.10 a 3.12** e **FFmpeg** disponíveis no terminal.
2. Abra o PowerShell na pasta do projeto.
3. Execute:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\iniciar-windows.ps1 -Preview
```

Na primeira execução, o script instala as dependências e baixa o modelo de pose. Depois, abre a prévia com a webcam padrão. Pressione **Q** na janela para sair.

| Fonte | Como usar |
| :--- | :--- |
| **Webcam** | Use o comando acima. |
| **Gravação** | Acrescente `-Source 'C:\Videos\teste.mp4'` ao comando. |
| **Câmera de rede** | Copie `.env.example` para `.env` e configure `SOURCE` com o endereço RTSP da câmera. |

Se a câmera exigir UDP, configure `OPENCV_FFMPEG_CAPTURE_OPTIONS=rtsp_transport;udp` no `.env`.

## 🧠 Como funciona

```mermaid
flowchart LR
    A["Câmera ou gravação"] --> B["Estimação de pose"]
    B --> C["Rastreamento por pessoa"]
    C --> D["Análise da sequência"]
    D --> E["Prévia e estado"]
    D --> F["Imagem e clipe"]
    F --> G["Avisos opcionais"]
    classDef entrada fill:#eff6ff,stroke:#2563eb,color:#172554
    classDef analise fill:#ecfdf5,stroke:#059669,color:#022c22
    classDef saida fill:#fff7ed,stroke:#ea580c,color:#431407
    class A entrada
    class B,C,D analise
    class E,F,G saida
```

O **YOLOv8-Pose** estima os pontos do corpo e o **ByteTrack** associa as poses à mesma pessoa ao longo do vídeo. O **OpenCV** suaviza o esqueleto, acompanha pontos que somem por instantes e melhora o contraste das imagens monocromáticas. A análise considera a descida de ombros e quadril, a rotação do tronco e o que acontece depois do desequilíbrio.

| Na prévia | O que aconteceu |
| :--- | :--- |
| 🟢 **Monitorando** | Uma pessoa está sendo acompanhada. |
| 🟡 **Desequilíbrio** ou **Verificando queda** | O detector está avaliando a sequência de movimento. |
| 🔴 **Queda detectada** | O detector observou a transição e confirmou o evento. |
| 🔴 **Possível queda** | A análise encontrou uma postura suspeita persistente, como permanecer deitado ou terminar sentado depois de uma descida brusca. |
| 🔴 **Possível queda · Movimento rápido** | A pose mostrou descida e rotação progressiva do tronco em poucos quadros. Essa trajetória pode gerar um aviso antes do tempo de confirmação no chão. |

Os registros ficam em `artifacts/`, com uma imagem marcada e, quando há vídeo suficiente, um clipe MP4 de 10 segundos.

## ⚙️ Configuração

| Opção | Para que serve |
| :--- | :--- |
| `FLOOR_SECONDS` | Define o tempo de confirmação, de 3 a 15 segundos. |
| `ELEVATED_FALLS=1` | Inclui descidas em etapas e situações em que a pessoa termina sentada ou deitada. |
| `RAPID_MOTION=0` | Desativa o alerta antecipado por movimento rápido. Ativado por padrão. |
| `ALERT_ON_LYING=1` | Sinaliza alguém que permanece deitado quando o início da queda ficou fora do quadro. Também pode disparar durante um repouso intencional. |
| `PTZ_FOLLOW=1` | Aciona o giro em câmeras compatíveis com ONVIF PTZ. Requer `PTZ_ENDPOINT` e `PTZ_PROFILE`. |

O arquivo [`.env.example`](.env.example) contém os campos de exemplo para Telegram e WhatsApp. Guarde as credenciais, os endereços de câmera e as gravações apenas na instalação local.

## 🧪 Testes

```powershell
python verificar_quedas.py
python testar_captura.py
```

O script verifica sequências simuladas, entre elas queda direta, alerta por movimento rápido, tropeço com apoio, recuperação e sentar devagar. Antes de usar os alertas na prática, avalie gravações consentidas da própria instalação, com pessoas em diferentes posições e iluminação diurna e noturna.

**Quer configurar Docker, um DVR ou o acesso remoto?** Veja o [guia de arquitetura e operação](ARQUITETURA.md).
