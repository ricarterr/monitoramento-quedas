# Arquitetura e operação

Este protótipo acompanha **uma câmera por processo**, detecta possíveis quedas por pose e registra uma imagem marcada e um clipe MP4. O processo detector pode enviar o incidente por Telegram e por um dos adaptadores de WhatsApp. O Compose inclui MediaMTX para ingerir uma câmera RTSP e disponibilizar uma prévia WebRTC em localhost. Os serviços para múltiplas organizações no diagrama compõem a arquitetura planejada.

## Executar no Windows sem Docker

No PowerShell, dentro da pasta extraída, rode:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\iniciar-windows.ps1
```

Para abrir uma janela com o vídeo e o FPS, acrescente `-Preview` ao comando. Pressione `Q` na janela para encerrar. A caixa fica verde ao monitorar a pessoa, amarela durante a verificação e vermelha após a confirmação de queda.

A primeira execução cria um ambiente Python isolado e baixa as dependências e os pesos. A webcam padrão é usada quando nenhuma fonte é configurada. Requisitos: Python 3.10 a 3.12 e FFmpeg disponível no PATH. Se precisar instalar FFmpeg, execute `winget install --id Gyan.FFmpeg -e` e abra outro terminal.

Para testar com um vídeo local:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\iniciar-windows.ps1 -Source 'C:\Videos\teste.mp4'
```

Para um DVR, copie `.env.example` para `.env` e substitua `SOURCE` pela URL RTSP do equipamento. O processo detector lê o RTSP diretamente. Para câmeras que exigem UDP, adicione `OPENCV_FFMPEG_CAPTURE_OPTIONS=rtsp_transport;udp` ao `.env` no Windows para usar o FFmpeg do sistema. Adicione as credenciais dos canais no mesmo arquivo se quiser enviar alertas. Os incidentes são salvos em `artifacts/`. O modo nativo executa o detector e os alertas, com saída para o terminal. Para a prévia WebRTC, use a opção MediaMTX descrita no guia.

O giro automático pelo projeto é opcional. Em uma câmera que confirme comandos ONVIF PTZ, configure `PTZ_FOLLOW=1`, `PTZ_ENDPOINT` e `PTZ_PROFILE` no `.env`. O detector usa pulsos horizontais, verticais e diagonais, escolhe uma pessoa quando aparece um alvo único e pausa o giro durante uma suspeita ou confirmação de queda. Use apenas um controle de rastreamento automático por vez.

## 1. Arquitetura

```mermaid
flowchart LR
  subgraph LAN["Rede do cliente"]
    C["Câmeras IP, DVR/NVR, webcams"] --> M["MediaMTX no dispositivo local"]
    E["Agente local: descoberta ONVIF, saúde e credenciais"] --- M
    M -->|"fluxo secundário"| A["Processo de pose e detecção temporal"]
    M -->|"fluxo principal"| R["Memória temporária de vídeo HD"]
    A --> Q["Fila local persistente"]
    R --> Q
  end
  subgraph Cloud["Nuvem"]
    G["Entrada autenticada: HTTPS/WSS + WHIP"]
    G --> API["FastAPI: REST, WebSockets e webhooks"]
    G --> CML["Processo de IA na nuvem"]
    CML --> API
    API --> PG[("PostgreSQL: organizações, RBAC, câmeras e incidentes")]
    API --> S3[("S3/MinIO: mídia e expiração")]
    API --> Redis[("Redis: fila de entregas e escalonamento")]
    Redis --> N["Processos de notificação"]
    G --> SFU["MediaMTX / WHEP"]
  end
  Q -->|"mTLS e envio por HTTPS"| G
  E -->|"WSS de saída: comandos e telemetria"| G
  M -->|"WHIP de saída sob demanda"| G
  N --> TG["Telegram"]
  N --> WA["WhatsApp Cloud / Evolution"]
  TG -->|"retorno autenticado"| API
  WA -->|"webhook autenticado"| API
  API <-->|"REST / WSS"| U["Painel web e aplicativo"]
  SFU -->|"WebRTC via ICE / TURN"| U
  N --> Push["FCM / APNs"]
  Push --> U
```

**Contrato da plataforma.** OIDC para usuários e identidade separada por agente, emitida no pareamento. A API deriva a organização da associação autenticada, confere a unidade e aplica autorização também em transferências de arquivos, WebSockets e sessões WHEP. Use chaves estrangeiras compostas por organização e PostgreSQL RLS com a organização definido por transação. O administrador global opera em um fluxo auditado. Gestores configuram unidades e contatos. Operadores tratam incidentes nas unidades atribuídas. Familiares/visualizadores leem apenas câmeras e incidentes concedidos.

- `POST /v1/edge/events` recebe `event_id`, `camera_id`, horários, pontuação, referência de mídia e versão do detector. Faça deduplicação por `(tenant_id, event_id)`. O agente mantém uma fila local durável e envia novamente após reconectar.
- `GET /v1/incidents` fornece paginação por cursor e filtros por período, unidade, setor e status. `PATCH /v1/incidents/{id}` exige versão para evitar confirmações concorrentes. `GET /v1/cameras/{id}/health` expõe último sinal de atividade, FPS, CPU/GPU e estado de leitura.
- `GET /v1/live/{camera_id}/session` retorna autorização de reprodução com validade curta. `GET /v1/ws` entrega eventos da organização e da unidade autorizada. Reconexões recuperam mensagens pelo cursor da API. Webhooks externos são assinados, têm identificador de evento e repetição controlada.
- Grave o incidente e um registro na fila de saída transacional na mesma transação. Publique tarefas no Redis a partir da fila de saída. A tarefa de escalonamento relê o incidente e envia aos contatos secundários somente se seguir pendente após o prazo. Use uma chave de entrega por incidente, etapa, canal e destino. Trate duplicatas de chamadas de retorno com atualizações condicionais no banco.
- O Telegram terá botões **Confirmar Atendimento**, **Falso Positivo** e **Silenciar Câmera 15 min**. Valide o segredo do webhook e vincule a identidade/chat do operador à unidade. O silêncio tem prazo, fica em auditoria e afeta envios segundo a política do cliente. Estados: Pendente, Em atendimento, Resolvido e Falso positivo.
- Separe o metadado do incidente da mídia. Aplique retenção por política, ACL por organização e URLs assinadas curtas. Para privacidade, configure zonas de exclusão no dispositivo local e escolha entre clipe com rostos desfocados, somente pontos da pose ou audiovisual autorizado. Com somente pontos da pose, desative anexos e transmissão de imagens. Defina base legal, finalidade, acesso e retenção com o responsável pela operação antes do piloto.
- A interface usa mosaico com fluxos secundários sob demanda, atualizações por WebSocket, reprodutor de incidentes e estado de saúde. Relatórios por setor calculam o SLA a partir do primeiro atendimento registrado e permitem exportar CSV/PDF. Para o aplicativo, o mesmo contrato alimenta o reprodutor e os eventos, com registro de tokens de dispositivo e notificações via FCM/APNs.

## 2. Estrutura do repositório

```text
monitoramento-quedas/
├── edge-agent/             # planejado: descoberta, pareamento, saúde e fila local
├── ai-worker/              # implementado: pose, rastreamento, clipe e alertas
│   ├── main.py
│   ├── detector.py
│   ├── alerts.py
│   ├── requirements.txt
│   └── Dockerfile
├── backend-api/            # planejado: FastAPI, autorização, incidentes e fila de saída
├── web-dashboard/          # planejado: Next.js, mosaico, atividades e assistente
├── infra/                  # MediaMTX e pasta para vídeos de teste
├── docker-compose.yml
├── .env.example
└── README.md
```

## 3. DVR Intelbras, MediaMTX e rede

1. Conecte o dispositivo local à VLAN do DVR ou autorize apenas o tráfego necessário entre as VLANs. Use IP fixo ou reserva DHCP para o DVR. Habilite RTSP no equipamento, confira a porta configurada e crie um usuário exclusivo com acesso de visualização aos canais usados.
2. Copie `infra/mediamtx.yml` para `infra/mediamtx.local.yml`. Preencha IP, porta, canal e credencial dos caminhos `cam-main` e `cam-sub`. Codifique caracteres reservados do usuário e senha em codificação percentual, por exemplo `@` → `%40`. A cópia local é ignorada pelo Git. Para produção, injete os segredos via provisionamento protegido.
3. No Intelbras/Dahua compatível, use `rtsp://USUARIO:SENHA@IP:554/cam/realmonitor?channel=1&subtype=1` para o fluxo secundário e `subtype=0` para o principal. Os canais começam em 1. Em modelos Hikvision compatíveis, tente `/Streaming/Channels/101` para o principal do canal 1 e `/Streaming/Channels/102` para o secundário. Confirme o caminho no manual do modelo. Abra a URL em VLC na rede autorizada antes de iniciar o Compose. [API de vídeo Intelbras](https://botminio.apps.intelbras.com.br/dvr/HTTP_API_V3_59_Intelbras.pdf) · [URLs da Hikvision](https://supportusa.hikvision.com/support/solutions/articles/17000129022-do-you-have-an-example-showing-the-format-for-getting-a-rtsp-stream-from-a-camera-)
4. Configure o fluxo secundário em H.264, cerca de 640×480 e 5–10 FPS, usando o formato que a câmera suporta. O MediaMTX recebe RTSP por TCP e disponibiliza a prévia em `http://127.0.0.1:8889/cam-sub/`. A IA lê `rtsp://mediamtx:8554/cam-sub` pela rede interna do Compose. MediaMTX encaminha mídia sem transcodificar. Em caso de incompatibilidade com o navegador, configure H.264 no equipamento ou transcodifique com FFmpeg. O fluxo principal fica disponível em `cam-main`. O clipe deste MVP usa o mesmo fluxo secundário analisado. [RTSP no MediaMTX](https://mediamtx.org/docs/publish/rtsp-cameras-and-servers) · [WebRTC e codecs](https://mediamtx.org/docs/features/webrtc-specific-features)
5. O assistente futuro usa WS-Discovery na VLAN da câmera, por multicast UDP em `239.255.255.250:3702`, seguido das operações ONVIF de perfis e endereço de transmissão. Execute a descoberta na rede do sistema Linux ou com interface presente na VLAN, com cadastro manual como alternativa quando multicast estiver bloqueado. Valide o endereço do serviço retornado contra as redes permitidas antes de enviar uma credencial. Equipamentos restritos ao P2P proprietário exigem uma interface local suportada ou um NVR compatível. [ONVIF Profile T](https://www.onvif.org/profiles/profile-t/)
6. Além de RTSP, a arquitetura usa entrada RTMP e WHIP, leitura de HLS onde suportada, e FFmpeg/GStreamer para transformar HTTP/MJPEG e USB/V4L2 em publicação aceita pelo MediaMTX. WebRTC de origem requer WHIP/WHEP ou outro método de sinalização conhecido. No Linux, exponha só o dispositivo necessário ao contêiner quando usar webcam. O MVP pode receber `SOURCE=0` em execução nativa ou com acesso ao dispositivo no Linux.

### Acesso remoto sem redirecionamento de portas no cliente

1. **Controle e alertas.** Registre cada agente com código de pareamento de uso único. Emita certificado por dispositivo e associe o identificador aa organização e às câmeras permitidas. O agente inicia `wss://edge.exemplo.com/v1/edge/connect` sobre TCP 443 com mTLS e validação do certificado do servidor. Envia sinais de atividade e recebe pedidos de publicação. Registra sem conexão no dispositivo local e, ao voltar, usa HTTPS autenticado para sincronizar eventos e mídia. A réplica de controle fecha conexões com certificados revogados.
2. **Publicação.** Para uma sessão autorizada, a API cria um caminho efêmero, como `t/tenant-id/c/camera-id`, e emite um token com permissão `publish` nesse caminho. O dispositivo local publica seu RTSP local usando um cliente WHIP, por exemplo GStreamer com `whipclientsink`, para `https://ingest.exemplo.com/t/tenant-id/c/camera-id/whip`. A entrada repassa a sinalização HTTP ao MediaMTX na nuvem e valida a autorização por caminho. O agente encerra a publicação quando expiram as sessões de visualização. No processamento em nuvem, a IA lê uma publicação autorizada do fluxo secundário nesse mesmo plano de mídia.
3. **Reprodução.** O painel obtém autorização `read` de curta duração para `https://video.exemplo.com/t/tenant-id/c/camera-id/whep`. O reprodutor usa ICE direto quando possível e TURN quando necessário. Configure servidores ICE no MediaMTX e nos clientes e use credenciais TURN temporárias. Para redes restritas, disponibilize `turns:turn.exemplo.com:443?transport=tcp` em um IP próprio com certificado válido. Só a infraestrutura na nuvem recebe conexões públicas. Solicite a liberação dos destinos de saída quando o proxy corporativo exigir. Se TURN sobre TLS também estiver bloqueado, uma alternativa com HLS por HTTPS requer autorização equivalente e tem latência maior. Meça a meta abaixo de 1 s com o equipamento, a rede e o TURN reais. [WebRTC no MediaMTX](https://mediamtx.org/docs/features/webrtc-specific-features)

## 4. Plano de evolução

| Fase | Entrega | Critério de avanço |
| --- | --- | --- |
| 1 · MVP | Uma câmera, YOLOv8-Pose + ByteTrack, MP4, imagem do incidente, Telegram e adaptadores WhatsApp | Reproduzir queda simulada em gravação controlada, revisar clipe e receber alerta no destino de teste |
| 2 · Piloto | FastAPI/Postgres, RBAC, fila local e outbox, mídia com retenção, botões Telegram, escalonamento e painel | Simular desconexão, retorno duplicado, falta de atendimento e tentativa de acesso entre organizações |
| 3 · Processamento local e na nuvem | Descoberta ONVIF, assistente de configuração, fluxo WHIP/TURN, ROI, exclusões, clipes HD e política de privacidade | Medir falso positivo/câmera-dia, taxa de detecção em cenários rotulados, tempo de confirmação e recuperação na reconexão |
| 4 · Escala comercial | WhatsApp oficial, aplicativo móvel, relatórios industriais, distribuição dos processos e observabilidade | Ensaio com mais de 50 câmeras por unidade, falhas de energia/rede, revogação e metas de entrega e latência |

Em cada instalação, calibre a geometria da câmera com amostras de queda, agachamento, cadeira, cama e oclusão. A pontuação do MVP é o menor valor observado para a detecção e os pontos da pose selecionados. O tempo no chão e a sequência de movimento são heurísticos. Para o plano comercial, revise a licença do modelo e do código Ultralytics ou adote um modelo sob licença compatível. [Modelos YOLOv8](https://docs.ultralytics.com/models/yolov8/) · [Licenciamento Ultralytics](https://www.ultralytics.com/license)

## 5. Executar com Docker

Requisitos: Docker com Compose, acesso de rede ao DVR e acesso para baixar os pesos na primeira execução. O perfil a seguir usa CPU.

```powershell
Copy-Item .env.example .env
Copy-Item infra/mediamtx.yml infra/mediamtx.local.yml
# Edite a cópia local do MediaMTX e preencha .env
docker compose --profile camera up --build -d
docker compose logs -f ai-worker
```

No Telegram, crie o bot via BotFather, inicie uma conversa com ele e configure `TELEGRAM_TOKEN` e `TELEGRAM_CHAT_ID` para o destinatário autorizado. O bot envia uma imagem com legenda e MP4 após a janela pós-queda. Para WhatsApp oficial, use `WHATSAPP_PROVIDER=cloud`, preencha a versão da Graph API habilitada na conta e configure dois modelos de mensagem aprovados, um com cabeçalho de imagem em `WA_IMAGE_TEMPLATE` e outro com cabeçalho de vídeo em `WA_TEMPLATE`. Ambos precisam de um parâmetro posicional de texto no corpo. Para Evolution, use `WHATSAPP_PROVIDER=evolution` com endereço HTTPS compatível, instância e chave, o adaptador envia foto e vídeo. Teste em um destinatário autorizado. [Telegram Bot API](https://core.telegram.org/bots/api) · [WhatsApp Cloud API](https://developers.facebook.com/docs/whatsapp/cloud-api/) · [Evolution API](https://github.com/evolution-foundation/evolution-api/blob/main/src/api/controllers/sendMessage.controller.ts)

Para testar com gravação, coloque um MP4 consentido em `infra/samples`, use `SOURCE=/samples/teste.mp4` e rode `docker compose run --build --rm ai-worker`. Deixe o trecho com pelo menos cinco segundos antes e depois do início do evento. No modo de arquivo a lógica usa o relógio do vídeo, com data UTC simulada. Para testar uma URL RTSP diretamente, configure `SOURCE` e use `docker compose up --build ai-worker`.

Para testar em cama ou sofá, use `ELEVATED_FALLS=1` no `.env`. Esse modo aceita uma descida menor e pode marcar como queda um movimento rápido e intencional de deitar.

Com `ALERT_ON_LYING=1`, uma pose deitada sustentada também gera um alerta de possível queda. Alguém que se deite de propósito pode disparar esse alerta.

No modo `ELEVATED_FALLS=1`, um desequilíbrio recente pode ser seguido por uma descida em etapas e terminar com a pessoa sentada ou deitada. Execute `python verificar_quedas.py` na raiz para repetir sete sequências sintéticas rotuladas, incluindo recuperação e movimentos cotidianos.

O detector combina a descida de ombros e quadril, a rotação do tronco e a postura após o movimento. O tempo de confirmação vai de 3 a 15 segundos. Com as opções correspondentes ativas, também analisa desequilíbrios que terminam com a pessoa sentada em posição baixa e emite um alerta quando encontra uma pessoa deitada por tempo prolongado. A memória temporária mantém JPEGs comprimidos da janela temporal e o FFmpeg monta 10 s em H.264, com cinco segundos em cada lado do início detectado. Intervalos sem quadros podem repetir frames disponíveis. Em uma interrupção antes de completar o período pós-queda, a imagem e os metadados locais são preservados. Em `/data/<id>` ficam `snapshot.jpg`, `message.txt` e, quando concluído, `incident.mp4`. Exemplo de cópia com o serviço em execução:

```powershell
docker compose cp ai-worker:/data ./artifacts
```

O MVP grava mídia em volume persistente, e cada tentativa de notificação é feita em segundo plano. O envio depende de rede, o volume demanda limpeza e a fila de envio em memória não reprocessa falhas. Use-o em avaliação supervisionada antes de qualquer operação com dependência de alertas.
