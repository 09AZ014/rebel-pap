# Changelog

Todas as alterações relevantes deste projeto, organizadas pelos marcos que
coexistem no repositório.

> **Nota de reconstrução:** o projeto foi desenvolvido sem Git. As datas abaixo
> são aproximadas pelos ficheiros originais e pelos READMEs; os commits e tags
> foram criados na publicação do repositório para preservar estes marcos. Não
> são o histórico original de commits.

## [1.0.0] — 2026-11-24

### Adicionado

- Aplicação gráfica de jogo do galo (`rebel_tictactoe/`) com tabuleiro Tkinter,
  escolha de símbolo e três dificuldades Minimax.
- Motor alternativo com um modelo local do Ollama: todas as jogadas da IA são
  decididas pelo modelo escolhido, sem fallback silencioso para Minimax.
- Janela **Ver thinking e prompt da IA** com prompt de sistema, prompt da
  jogada, raciocínio devolvido pelo modelo, resposta final e jogada escolhida.
- Pré-visualização dos prompts antes do primeiro pedido e histórico persistente
  ao fechar/reabrir a janela.
- Integração com webcam: captura, retificação do tabuleiro, reconhecimento de
  X/O/vazio, confiança e confirmação manual.
- Braço ReBeL a apontar para a casa da IA e, com garra calibrada, a recolher e
  colocar peças. Movimentos passam por `MotionPlanner`, `SafetyController` e
  `RobotController`.
- Calibração das nove casas, pontos de recolha X/O, DOUT da garra e geração
  automática da grelha a partir de quatro cantos.
- `SIMULATION=True`, `ROBOT_ENABLED=False`, apenas `127.0.0.1:3921`,
  `Z_MIN=180 mm` e paragem de emergência.
- 112 testes no jogo, sem iRC, câmara ou rede reais.
- Capturas e GIF da demonstração no simulador em `rebel_tictactoe/demo_robot/`.

### Corrigido

- Contraste dos campos `TEntry`, `TSpinbox`, `TCombobox` e `Treeview` no tema
  escuro.
- Histórico de thinking vazio antes do primeiro pedido e perda de eventos de
  interface; o histórico passou a ser guardado na thread do pedido.

## [0.4.0] — 2026-10-07

### Adicionado

- Subsistema de visão em `rebel_ai/vision/`: deteção YOLOv8, classificação de
  cor HSV, tracking por centróides e homografia câmara→robô.
- CLI `vision_cli.py` para câmara, configuração, gravação e diagnóstico.
- `tools_vision_smoke.py` para validar o pipeline com imagem sintética e webcam,
  sem janela e sem robô.
- Testes de cor, `BBox`, tracker, calibração e segurança da visão.
- Trava `ROBOT_ENABLED=False`: a visão não envia comandos ao robô.

## [0.3.0] — 2026-09-24

### Adicionado

- Assistente `rebel_assistente.py` e pacote `rebel_ai/`, por texto ou voz.
- Backends OpenRouter, OpenAI e Ollama, configuráveis por variáveis de ambiente,
  com fallback por palavras-chave.
- Contrato JSON estrito para planos (`intent` e `actions`) e normalização de
  comandos em português.
- `SafetyController` como autoridade final: estrutura, limites, `Z_MIN`,
  velocidade, número de ações e estado do robô.
- Trava dupla para hardware real (`REBEL_SIMULATION=0` +
  `REBEL_I_UNDERSTAND_REAL_MODE=yes`).
- Modo `--test` sem rede, iRC ou robô; confirmação antes de movimentos
  cartesianos.
- Testes de comandos, JSON inválido, gestos desconhecidos, limites, `stop`,
  `home`, múltiplas ações, falhas de IA, CRI e voz.

## [0.2.0] — 2026-09-24

### Adicionado

- `rebel_gestos.py`: gestos pedidos a um modelo Ollama e executados pelo braço.
- Fallback por palavras-chave e menu numerado quando o Ollama não está
  disponível.
- Gestos como acenar, tchau, dança, pedra-papel-tesoura e sequências de
  pick-and-place.
- Camada CRI com confirmação por estado, timeouts, validação de juntas,
  `Z_MIN`, HOME e garra por DOUT opcional.
- Testes de validação de gestos, confirmação de movimento, timeouts e limpeza.

## [0.1.0] — 2026-09-23

### Adicionado

- `rebel_test.py`: primeira ligação ao iRC em `127.0.0.1:3921`.
- Ativação do controlo, enable dos motores, espera pela cinemática e primeiro
  movimento por juntas.
- Leitura da posição cartesiana e das juntas antes/depois do movimento.
- Desligação segura no `finally` (disable, libertar controlo e fechar ligação).

---

## Convenções

- `v0.1.0` a `v0.4.0`: marcos de exploração do braço, gestos, assistente e
  visão.
- `v1.0.0`: primeira versão integrada e documentada do jogo do galo.
- O projeto não tinha versionamento original; a numeração foi atribuída na
  reconstrução para tornar as etapas consultáveis.
