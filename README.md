# Monitor de quedas

Aplicativo para Windows que analisa vídeo localmente com MediaPipe, mostra possíveis quedas e salva clipes de incidentes.

## Interface desktop no Windows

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

Nos testes locais, duas abas processaram um vídeo gravado e um stream MJPEG ao mesmo tempo. RTSP por TCP e UDP também foi testado com um servidor local. A compatibilidade com câmeras físicas e a capacidade de cada PC precisam ser verificadas em campo.

Para uma demonstração sem câmera, escolha **Arquivo de vídeo** e clique em **Abrir e analisar vídeo**. Antes do uso operacional, valide a detecção no local, o recebimento de alertas de indisponibilidade e a recuperação após reinícios. Consulte o [guia do piloto](PILOTO.md).

## Como saber se está analisando

A prévia mostra **AO VIVO** ou **ARQUIVO**, o FPS e o número de pessoas encontradas. Uma caixa e um esqueleto acompanham quem está sendo observado. Quando a regra de movimento sinaliza uma possível queda, a aba mostra o alerta e o aplicativo registra o incidente em `artifacts/`.

Se quiser receber avisos de indisponibilidade fora do PC, consulte o [guia do piloto](PILOTO.md) para configurar um monitor externo.

## Testes

Com o ambiente de dependências instalado pelo lançador, execute no PowerShell:

```powershell
.\.venv-desktop\Scripts\python.exe verificar_quedas.py
.\.venv-desktop\Scripts\python.exe testar_captura.py
```
