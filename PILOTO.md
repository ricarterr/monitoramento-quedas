# Monitor de quedas com MediaPipe

**Status em 4 de dezembro de 2026.** Protótipo desktop com MediaPipe disponível no repositório e validado no Windows com vídeo gravado. A edição de linha de comando com YOLO continua disponível para comparação.

## O que mudou

| Área | Implementação atual |
| --- | --- |
| Abertura | `Abrir Monitor.vbs` inicia a interface com dois cliques. O PC precisa de Python 3.12 de 64 bits e FFmpeg no PATH. A primeira abertura instala as dependências e baixa os pesos. |
| Fonte | Várias fontes em abas independentes. Cada aba aceita IP via ONVIF, URL direta, câmera USB ou gravação. A busca usa anúncios ONVIF e vizinhos já conhecidos pelo Windows. |
| Prévia | A janela mostra caixa e esqueleto, FPS processados, contagem de pessoas e o aviso visual de possível queda. |
| Motor de pose | MediaPipe Pose Landmarker Lite em ambiente separado, com rastreamento por proximidade e reaproveitamento das regras de queda. |
| Evidência | Os registros locais vão para `artifacts/`. A interface oferece um botão para abrir essa pasta. |
| Disponibilidade | A interface mostra perda de imagem e tenta reconectar. Existe integração opcional com um monitor HTTPS externo. |

Para demonstrar sem câmera, abra o monitor, escolha **Arquivo de vídeo**, selecione o MP4 e clique em **Conectar**. A prévia deve mostrar `ARQUIVO`, FPS e quantidade de pessoas conforme o vídeo é processado.

## Resultado conhecido

| Teste | Resultado |
| --- | --- |
| Interface no Windows | Abertura, seleção de fonte e prévia com MP4 verificadas. |
| Entradas em paralelo | Duas abas processaram MJPEG/HTTP e MP4 simultaneamente. Fechar a aba do MP4 manteve o stream HTTP ativo. |
| Transporte de vídeo | RTSP/TCP e RTSP/UDP decodificaram quadros de um servidor local. |
| Busca na rede | Anúncio multicast e consulta a vizinhos verificados com respostas simuladas. A câmera física anterior ficou indisponível para repetir a descoberta. |
| Webcam / USB | A opção continua disponível. Falta teste com equipamento físico reconhecido pelo Windows. |
| MediaPipe no MP4 de referência | Uma possível queda sinalizada em 1,90 s. O aplicativo salvou o clipe. |
| YOLO no mesmo MP4 | Dois alertas em cenas diferentes, a 7,51 s e 37,64 s. |
| Desktop MediaPipe no galpão | Aguardando câmera, teste de entrega de alertas e validação de campo. |

Os candidatos sinalizaram cenas diferentes. Use anotações independentes para decidir quais alertas correspondem a quedas e quais quedas ficaram sem aviso. Esses resultados ainda não estabelecem a taxa de detecção ou de falsos alertas no galpão.

## Já dá para vender?

| Oferta | Decisão |
| --- | --- |
| Demonstração com vídeo gravado | Já pode apresentar, explicando o que foi observado. |
| Piloto supervisionado de uma câmera | Já pode propor. Antes da instalação, combine o escopo, valide licenças e privacidade, configure a notificação externa e defina quem responde a alertas. Se for pago, cobre pela instalação e avaliação com entregáveis definidos. |
| Venda para operação contínua | Adie até cumprir os critérios de campo, disponibilidade, instalação e suporte abaixo. |

Na proposta, descreva o trabalho como **avaliação supervisionada de um sistema de apoio à identificação de possíveis quedas, com uma câmera, sete dias de observação e relatório de desempenho**. Os procedimentos de segurança e resposta da unidade continuam ativos durante o teste.

## Critérios para liberar a venda operacional

| Pendência | Evidência de conclusão |
| --- | --- |
| Licença e materiais de distribuição | Inventário aprovado do SDK, pesos, dependências, FFmpeg e respectivos avisos. |
| Desempenho no ambiente | Relatório com horas monitoradas, cenas revisadas, falsos alertas, quedas perdidas e latência. Critérios de aceitação combinados antes do piloto. |
| Entrega de alertas | Um responsável recebe e confirma alertas de queda e de indisponibilidade. Testes cobrem perda de câmera, rede e desligamento do PC. |
| Instalação e recuperação | Instalação em um PC limpo, inicialização automática com a configuração da câmera e recuperação após reinício verificadas pelo integrador. |
| Contrato, privacidade e suporte | Escopo e limites revisados, política de acesso e retenção de clipes definida e responsáveis nomeados para atendimento e manutenção. |

## Licença e distribuição

O primeiro candidato para um produto proprietário é MediaPipe Pose Landmarker Lite. O SDK é Apache 2.0, e a ficha oficial do BlazePose GHUM 3D identifica Apache 2.0. Para uma distribuição, documente o arquivo de pesos exato, preserve os avisos aplicáveis e confira os termos do pacote completo e de suas dependências, incluindo o binário de FFmpeg utilizado. O lançador fixa o SHA-256 dos pesos baixados. A edição desktop instala suas dependências separadamente da edição YOLO.

O Ultralytics publica seu código e modelos sob AGPL-3.0 ou sob licença Enterprise. Para a edição proprietária com tecnologia Ultralytics, solicite cotação e avaliação jurídica do contrato. O RTMPose é um candidato para comparação posterior. Confira também os pesos específicos e o detector de pessoas usado em sua implantação.

[Licença MediaPipe](https://github.com/google-ai-edge/mediapipe/blob/master/LICENSE) · [Ficha do BlazePose](https://developers.google.com/ml-kit/images/vision/pose-detection/pose_model_card.pdf) · [Licença do MMPose](https://github.com/open-mmlab/mmpose/blob/main/LICENSE) · [Licença Ultralytics](https://www.ultralytics.com/license)

## Sete dias com uma câmera

Combine com o galpão a área, o horário, a retenção dos vídeos e quem pode acessá-los. Use o PC, a câmera e a rede previstos para a operação e registre a versão do software. Faça uma revisão independente de períodos e eventos com horário conhecido, mantendo as anotações fora do detector. Use gravações autorizadas e simulações seguras para incluir casos raros. Separe simulações dos incidentes observados no galpão.

Registre data, câmera, versão, hora da ocorrência, hora do alerta, classificação e revisão humana. Combine quanto tempo separa um evento de um alerta para contá-los como correspondentes. Conte alertas repetidos separadamente para medir a carga de atendimento.

| Métrica | Cálculo |
| --- | --- |
| Disponibilidade | Horas com análise ativa ÷ horas programadas. |
| Falsos alertas por hora | Falsos alertas verificados ÷ horas analisadas. |
| Taxa de detecção | Quedas anotadas que geraram alerta ÷ total de quedas anotadas. Informe o numerador e o denominador. Se nenhuma queda for anotada, a taxa fica indeterminada. |
| Latência | Tempo entre o início anotado da queda e a chegada do alerta ao responsável. |

Separe os vídeos usados para ajuste dos usados para validação. Use gravações autorizadas e exercícios seguros para testar exemplos conhecidos sem depender de quedas reais durante a semana.

## Indisponibilidade

O aplicativo mostra a perda da imagem e tenta reconectar. Para detectar PC desligado, configure no `.env` a variável `MONITOR_HEARTBEAT_URL` com a URL HTTPS de um serviço de monitoramento hospedado fora do PC. A cada 30 segundos o aplicativo envia um POST sem imagem quando todas as fontes ao vivo em acompanhamento receberam quadros analisados nos últimos 3 segundos. O serviço externo precisa notificar o plantão quando os sinais cessarem. No piloto, valide a entrega do alerta e a recuperação desligando a câmera, interrompendo a internet e desligando o PC em janelas controladas. Este projeto ainda precisa de instalação com reinício automático para operação desacompanhada.

## Contrato e capacidade

Leve à revisão jurídica brasileira o escopo de apoio à resposta humana, as limitações validadas, a disponibilidade, os responsáveis pela resposta e os deveres do fornecedor, do integrador e do cliente. Discuta cobertura, exclusões e eventual limite de responsabilidade conforme o uso e a legislação aplicável. Quando o CDC se aplica, seu art. 51 restringe cláusulas de exoneração. Para imagens com pessoas identificáveis, defina a base legal pertinente, informação aos trabalhadores, acesso, retenção, descarte e papéis de tratamento. [Código Civil](https://www.planalto.gov.br/ccivil_03/leis/2002/l10406compilada.htm) · [CDC](https://www.planalto.gov.br/ccivil_03/leis/l8078compilado.htm) · [LGPD](https://www.planalto.gov.br/ccivil_03/_ato2015-2018/2018/lei/l13709.htm)

Use 10 a 25 empresas como cenário base para capacidade. Meça horas por instalação, horas de suporte por cliente, visitas e tempo do integrador no piloto antes de revisar a projeção.
