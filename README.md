<div align="center">

# 🛡️ Monitoramento de quedas

**Visão computacional para acompanhar pessoas e registrar possíveis quedas.**

`Python` · `OpenCV` · `YOLOv8-Pose` · `Windows` · `RTSP`

[Começar no Windows](#linha-de-comando-no-windows) · [Interface desktop](#interface-desktop-no-windows) · [Configuração](#-configuração) · [Testes](#-testes)

</div>

O projeto roda no computador e recebe vídeo de uma câmera de rede, webcam ou gravação. Na prévia, você vê o esqueleto e o estado de cada pessoa. Quando há um incidente, o programa salva um clipe e uma imagem. Telegram e WhatsApp podem ser configurados para receber os alertas.

## Interface desktop no Windows

**Em desenvolvimento.** A interface descrita abaixo está na versão local de desenvolvimento. A versão publicada do projeto usa o modo Windows por linha de comando descrito mais adiante.

Com Python 3.12 de 64 bits e FFmpeg no PATH, abra **Abrir Monitor.vbs** com dois cliques. Na primeira abertura, o lançador instala as dependências em `.venv-desktop` e baixa o Pose Landmarker Lite do Google. Selecione **Câmera IP / Wi-Fi**, **Webcam / USB** ou **Arquivo de vídeo**. O aplicativo mostra a pose, os quadros processados, o estado da câmera e os alertas. Os clipes ficam em `artifacts/`.

### Conectar câmeras

Use **Adicionar câmera** para abrir outra aba. Cada aba analisa sua fonte em paralelo, mesmo enquanto você visualiza outra. O título da aba mostra o estado ou um alerta recente. A capacidade simultânea depende do PC, do número de pessoas e da rede.

**Buscar câmeras na rede** procura anúncios ONVIF e verifica dispositivos locais já conhecidos pelo Windows. Selecione um resultado para preencher o IP e a porta e digite as credenciais locais. Algumas câmeras gerenciadas pelo aplicativo do fabricante não respondem à descoberta automática. O IP manual continua disponível.

| Equipamento | Como conectar |
| --- | --- |
| Câmera IP via Wi-Fi ou cabo | Em **Câmera IP / Wi-Fi**, digite o IP e as credenciais locais de NVR/RTSP quando exigidas. Informe a porta ONVIF ou deixe o campo vazio para o monitor tentar portas comuns. O aplicativo consulta o primeiro perfil de vídeo retornado pela câmera. |
| DVR, NVR ou câmera analógica ligada a gravador | Use a URL de vídeo do canal no gravador, ou selecione **Webcam / USB** se o Windows reconhecer o dispositivo de captura da saída do gravador. |
| Webcam ou placa de captura USB | Selecione **Webcam / USB** e use o índice que o Windows atribuiu. Comece por `0`. |
| Link direto | Em **Link direto de vídeo**, cole uma URL `rtsp://`, `rtsps://`, `http://` ou `https://` de um fluxo compatível, como MJPEG em HTTP. Em um gravador com vários canais, use a URL do canal desejado. |
| Câmera que só funciona pelo aplicativo do fabricante | Precisa de uma integração oficial ou de um gravador compatível que disponibilize o vídeo. A compatibilidade depende do modelo e do firmware. |

A interface usa MediaPipe para estimar poses sem depender do Ultralytics. Nos testes locais, duas abas processaram um vídeo gravado e um stream MJPEG ao mesmo tempo. RTSP por TCP e UDP também foi testado com um servidor local. A compatibilidade com câmeras físicas e a capacidade de cada PC precisam ser verificadas em campo.

Para uma demonstração sem câmera, escolha **Arquivo de vídeo** e clique em **Abrir e analisar vídeo**. Antes do uso operacional, valide a detecção no local, o recebimento de alertas de indisponibilidade e a recuperação após reinícios.

## Linha de comando no Windows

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
