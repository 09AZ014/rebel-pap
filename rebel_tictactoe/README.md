# ReBeL AI — TIC-TAC-TOE

Jogo do galo (tic-tac-toe) contra uma IA **Minimax** ou um modelo local
**Ollama**, com um braço robótico
**igus ReBeL-6DOF-03** a apontar para a casa escolhida e, com garra
configurada, a recolher e colocar as peças no iRC (simulador), mais
reconhecimento do tabuleiro físico por webcam (OpenCV).

Projeto **independente**: vive inteiramente dentro de `rebel_tictactoe/` e não
altera nem importa os scripts existentes (`rebel_gestos.py`, `rebel_ai/`,
`CRI-Python-Lib/`). A comunicação CRI segue o padrão já validado nesses
scripts (`CMD SetActive true` → `CMD Enable` → `CMD Move Cart`).

> **Estado desta versão (fases 1 e 2):** o robô **aponta** para a casa e,
> quando a garra está calibrada e o modo de colocação está ativo, **recolhe e
> coloca** a peça. Sem garra/pontos de recolha configurados, apenas aponta.
> Todos os movimentos e atuações da garra são validados antes de serem
> enviados. `SIMULATION = True` e `ROBOT_ENABLED = False` por omissão.

---

## 1. Objetivo

1. Interface gráfica com tabuleiro 3×3, escolha de símbolo e dificuldade.
2. IA Minimax em três dificuldades (Fácil / Médio / Impossível).
3. Motor alternativo: escolher um modelo instalado no Ollama para decidir
   todas as jogadas da IA.
4. Webcam que reconhece o tabuleiro físico, as células vazias e as peças X/O,
   com confiança e confirmação manual.
5. Braço ReBeL que aponta para a casa da jogada da IA, via CRI/iRC.
6. Modo de demonstração total sem robô e sem webcam.

---

## 2. Arquitetura

```text
rebel_tictactoe/
├── main.py                     # entrada: GUI ou --test
├── config.py                   # caminhos, limites e flags de segurança
├── requirements.txt
├── README.md
├── data/
│   ├── calibration.json        # 9 casas + recolhas X/O + DOUT (vazio!)
│   └── camera_calibration.json # 4 cantos da câmara (criado ao calibrar)
├── game/
│   ├── board.py                # regras puras 3×3
│   ├── game_state.py           # turnos, histórico e resultado
│   ├── minimax.py              # IA (alfa-beta + dificuldades)
│   ├── ollama.py               # modelo local via HTTP (API nativa)
│   └── engine.py               # motor humano vs IA
├── interface/
│   ├── window.py               # janela principal
│   ├── board_widget.py         # tabuleiro desenhado em Canvas
│   ├── controls.py             # painel de controlos
│   ├── thinking_window.py      # janela: pedido/thinking/resposta do Ollama
│   └── robot_calibration.py    # diálogo: grelha automática (4 cantos) + manual
├── vision/
│   ├── camera.py               # listar/abrir webcams (thread de captura)
│   ├── board_detection.py      # perspetiva + divisão em 9 células
│   ├── piece_detection.py      # X/O/vazio robusto (luz fraca, peças reais)
│   └── calibration.py          # 4 cantos do tabuleiro na imagem
├── robot/
│   ├── robot_controller.py     # cri_lib 0.4.0 (ligação, estado, movimento)
│   ├── motion.py               # point_to_cell + place_piece (garra)
│   ├── auto_calibration.py     # 4 cantos -> 9 casas (bilinear + validação)
│   └── calibration.py          # 9 casas + recolhas X/O + DOUT da garra
├── safety/
│   └── safety.py               # limites, validação e paragem de emergência
└── tests/                      # 112 testes, sem iRC nem câmara reais
```

Separações deliberadas:

* a **IA** (`game/`) não importa robô nem interface; o motor Ollama usa
  apenas a API HTTP local;
* a **visão** (`vision/`) não importa o robô;
* o **jogo** não envia comandos: só devolve casas;
* a **segurança** é a única autoridade sobre movimento;
* o **controlador** é a única camada que fala CRI.

---

## 3. Instalação

Requisitos: Windows 10, Python 3.14, `cri_lib` 0.4.0 e iRC V15.0.2.

```powershell
# 1) dependências Python (Tkinter já vem com o Python)
py -m pip install -r rebel_tictactoe/requirements.txt

# 2) cri_lib a partir do projeto oficial (se ainda não estiver instalada)
git clone https://github.com/CommonplaceRobotics/CRI-Python-Lib.git
py -m pip install -e CRI-Python-Lib
```

Dependências: `opencv-python`, `numpy`, `Pillow`; `tkinter` (stdlib);
`cri_lib` 0.4.0 (local).

O Ollama é opcional: instala-o à parte e descarrega pelo menos um modelo
(`ollama pull llama3.2:1b`). A aplicação fala com a API nativa por HTTP e não
precisa de mais pacotes Python.

---

## 4. Como iniciar

```powershell
# interface gráfica
py rebel_tictactoe/main.py

# escolher símbolo/dificuldade iniciais
py rebel_tictactoe/main.py --symbol O --difficulty "Impossível"

# ligar ao iRC local no arranque (requer iRC com ReBeL simulado)
py rebel_tictactoe/main.py --connect

# testes automáticos (NÃO liga ao iRC)
py rebel_tictactoe/main.py --test
```

Também funciona a partir da pasta do projeto:

```powershell
cd rebel_tictactoe
py main.py
```

O modo sem robô está sempre disponível: joga-se com o rato e a IA responde
no tabuleiro virtual.

Atalhos: **F2** novo jogo · **F3** reiniciar · **F5** calibrar casas do robô ·
**F6** calibrar câmara · **F8** paragem de emergência. A barra inferior mostra
em permanência o modo (simulação), o estado do iRC, dos movimentos, das casas,
da garra e da visão; o painel do robô mostra o TCP e as juntas em tempo real.

### 4.1 Escolher uma LLM local (Ollama)

1. Arranca o Ollama e descarrega um modelo, por exemplo:
   `ollama pull llama3.2:1b`. Confirma que `ollama list` mostra o modelo.
2. Na aplicação, em **Motor da IA**, escolhe `Ollama · nome-do-modelo`.
   O botão **↻** volta a consultar os modelos instalados. Se o Ollama não
   estiver a responder, o estado fica `Ollama indisponível`.
3. Enquanto um modelo Ollama estiver escolhido, **todas** as jogadas da IA são
   decididas por esse modelo; a dificuldade minimax fica desativada. Volta a
   **Algoritmo (minimax)** para usar o motor local de três níveis.
4. Se o modelo falhar ou não devolver uma casa livre, aparece um erro e a
   partida fica à espera. **Não há fallback silencioso para o minimax**:
   escolhe outro modelo, volta ao algoritmo ou reinicia a partida.
5. O braço continua a apontar/colocar peças normalmente; só muda a origem da
   casa escolhida. As validações de segurança e a calibração não mudam.
6. **Ver thinking e prompt da IA** abre uma janela não-modal com o prompt de
   sistema (funções/regras), o prompt da jogada, o campo `thinking` devolvido
   pelo modelo (quando suportado) e a resposta final. Antes do primeiro
   pedido, a janela mostra logo a pré-visualização desses prompts e indica se
   há um modelo selecionado. O histórico fica guardado ao fechar e reabrir a
   janela. Modelos sem thinking mostram explicitamente que não devolveram
   raciocínio.

A URL e o timeout são configuráveis por `OLLAMA_URL` (por omissão
`http://127.0.0.1:11434`) e `OLLAMA_TIMEOUT` (segundos). A API usada é a nativa
`/api/tags` e `/api/chat`; não é necessário `pip install ollama`.

---

## 5. Escolher uma webcam

1. No painel **Webcam**, clica **Procurar** (lista `Camera 0`, `Camera 1`, …).
2. Escolhe a câmara e clica **Ligar/parar câmara**.
3. A pré-visualização aparece no painel **Diagnóstico da visão**.

O OpenCV não fornece nomes amigáveis sem bibliotecas específicas do Windows
(`pygrabber`/DirectShow); por isso as câmaras são numeradas.

---

## 6. Calibrar o tabuleiro

### 6.1 Câmara (4 cantos)

1. Liga a câmara.
2. Clica **Calibrar câmara (4 cantos)**.
3. Na imagem de diagnóstico, clica os cantos **exteriores** do tabuleiro por
   esta ordem: **topo-esquerdo → topo-direito → baixo-direito → baixo-esquerdo**.
4. Os cantos ficam guardados em `data/camera_calibration.json`.
5. Ativa **Reconhecimento visual ativo**.

O programa aplica uma transformação de perspetiva (vista frontal) e divide o
tabuleiro em nove células. O painel de diagnóstico mostra a imagem original,
a retificada, os símbolos e a confiança de cada célula.

> Uma deteção com confiança abaixo de **0.60** é marcada como **INCERTA** e
> nunca é aplicada automaticamente. Usa o botão
> **Confirmar jogada detetada** ou joga com o rato.

### 6.2 Nove casas do robô — automático (4 cantos)

O caminho recomendado: ensinas **quatro pontos** e o programa calcula as nove
casas.

1. Clica **Calibrar casas do robô** (ou **F5**).
2. Na aba **Automático (4 cantos)**, move o TCP no iRC até ao canto
   **exterior** do tabuleiro e clica **Posição atual** — a app só lê o estado,
   **não move nada**. Repete para topo-esquerdo, topo-direito, baixo-esquerdo
   e baixo-direito. Se já tiveres as 9 casas guardadas mas não os cantos, os
   cantos aparecem derivados delas (podes corrigir); o diálogo mostra sempre
   `n/4 cantos preenchidos`.
3. Define a **altura de aproximação** e a **velocidade** na aba
   **Manual (9 casas)**.
4. Clica **Gerar 9 casas** — o resultado aparece imediatamente ao lado do
   botão e o diálogo passa para a aba **Manual** com as 9 casas preenchidas.
   A interpolação bilinear usa exatamente os centros
   `(u,v)=(col+0.5,row+0.5)/3` da visão. O relatório mostra o passo entre
   casas e avisa se os cantos não formam um paralelogramo, se há desnível,
   orientações diferentes ou um passo fora do esperado.
5. **Validar tudo** verifica cada casa, a sua aproximação, as recolhas, o DOUT
   e a velocidade com o `SafetyController`; **Guardar tudo** escreve
   `data/calibration.json` (incluindo os cantos, para reabrir preenchido).
6. Para **colocar peças**, preenche também **Recolha X/O** e o **DOUT da
   garra** na aba **Recolhas e garra**; a **altura de largar** (10 mm por
   omissão) tem de ser menor que a de aproximação.

Se preferires, a aba **Manual (9 casas)** permite escrever as 54 coordenadas
à mão. O `data/calibration.json` incluído já traz uma **calibração de
demonstração para o simulador**: as 9 casas, as recolhas X/O e o DOUT 5 foram
validados com movimentos reais no iRC simulado (posições dentro de ±0,2 mm do
alvo). **Não são medidas do ReBeL físico** — numa célula real, repete a
calibração. Sem cantos ensinados também é possível usar
`BoardCalibration.generate_grid_from_corners()` por código.

### 6.3 Peças reais e má iluminação

O reconhecimento não usa redes neuronais. Para cada célula: normaliza a
iluminação (CLAHE + divisão pela média local), escolhe a classe minoritária do
limiar de Otsu (funciona com peças escuras em tabuleiro claro e vice-versa),
isola a maior componente ligada, rejeita fundos/gradientes/sombras e normaliza
a peça por centróide e bounding box. Assim tolera peças deslocadas, rodadas,
de tamanhos diferentes, ruído e luz fraca/irregular. Leituras abaixo de
`CONFIDENCE_THRESHOLD = 0.60` ficam **INCERTAS** e nunca são aplicadas
sozinhas; podes confirmá-las à mão. Uma célula demasiado escura é assumidamente
incerta em vez de adivinhada.

---

## 7. Ligar ao iRC / ativar a simulação

1. Abre o igus RobotControl V15.0.2 com o ReBeL simulado e o CRI ativo em
   `127.0.0.1:3921`.
2. Na aplicação: **Ligar ao ReBeL (simulação)**. A sequência é
   `SetActive true → Enable → cinemática pronta → Override 100%`.
3. Só depois de a calibração das nove casas estar completa é possível marcar
   **Permitir movimentos (ROBOT_ENABLED)**.
4. Com o robô ligado e os movimentos permitidos, **cada jogada tua** faz o
   braço apontar a casa escolhida pela IA. A jogada só aparece no tabuleiro
   quando o braço chega ao alvo e regressa a HOME; os movimentos são
   serializados para nunca se sobreporem. Sem ligação/permissão, o jogo
   continua em modo virtual e o estado mostra `modo virtual (sem movimento)`.
5. **⛔ PARAGEM** aciona a paragem de emergência e envia `CMD Move Stop`.

A ligação é bloqueada por segurança a **127.0.0.1:3921**; qualquer outro IP
ou porta é recusado antes de abrir socket.

---

## 8. Configurar as nove posições

`data/calibration.json` (a cópia incluída contém a calibração de demonstração
do simulador; o exemplo seguinte mostra o formato):

```json
{
  "frame": "#base",
  "velocity": 30.0,
  "approach_height": 50.0,
  "release_height": 10.0,
  "gripper_dout": 5,
  "home": {"x": 217.4, "y": 0.0, "z": 271.7, "a": 180.0, "b": 0.0, "c": 180.0},
  "corners": {},
  "cells": {
    "0": {"x": 180.0, "y": -60.0, "z": 250.0, "a": 180.0, "b": 0.0, "c": 180.0}
  },
  "pickup": {
    "X": {"x": 380.0, "y": 120.0, "z": 240.0, "a": 180.0, "b": 0.0, "c": 180.0},
    "O": {"x": 380.0, "y": 60.0, "z": 240.0, "a": 180.0, "b": 0.0, "c": 180.0}
  }
}
```

* `cells` usa índices `0..8` em ordem de leitura (linha 0: 0,1,2; …).
* `home` é a pose documentada do simulador; serve de recolha após cada ação.
* `corners` guarda os quatro cantos ensinados para a grelha automática
  (`top_left`, `top_right`, `bottom_left`, `bottom_right`); fica `{}` no
  modo manual.
* `pickup` são os pontos de recolha por símbolo (pilhas X e O).
* `gripper_dout` é o índice da saída digital (0..63); `null` = sem garra.
* `release_height` é a altura acima da casa onde a garra abre.
* `z` deve respeitar `Z_MIN = 180 mm` (config.py).
* Valores em falta impedem o movimento correspondente — nunca há
  coordenadas por omissão.
* A grelha de demonstração usa cantos exteriores em `x 270..450`, `y -120..120`,
  `z 250`; a recolha X ficou em `(450, 120)` porque `(480, 120)` excedia o
alcance do simulador e foi recusada (timeout de convergência).

---

## 9. Executar os testes

```powershell
py rebel_tictactoe/main.py --test
```

ou, a partir da raiz:

```powershell
py -m unittest discover -s rebel_tictactoe/tests -t . -v
```

São **112 testes** em pytest (o runner `unittest`/`main.py --test` cobre a
mesma suite). Cobrem:
tabuleiro/inicialização, jogadas válidas e inválidas, vitórias X/O, empate,
Minimax, invencibilidade na dificuldade máxima (exploração exaustiva),
pedidos ao Ollama e validação de jogadas (com respostas HTTP simuladas),
reconhecimento de X/O/vazio em condições difíceis (pouca luz, gradiente,
ruído, deslocação, escala e rotação), retificação do tabuleiro, calibração das
nove casas, geração automática a partir de 4 cantos (geometria, avisos e
recusas de segurança), cantos e pontos de recolha, validação de movimentos, ligação e
falhas de comunicação (com um `CRIController` falso), interrupção de
movimentos e a sequência completa de colocação com garra (incluindo recusas
por falta de calibração, DOUT ou permissão). **Nenhum teste abre sockets ou
usa a câmara real.**

### 9.1 Artefactos da demonstração no simulador

`demo_robot/` contém as capturas da validação real no iRC simulado:

* `00_antes.png`, `01_aproximacao.png`, `02_alvo.png`, `03_home.png` — primeiro
  ensaio de movimento (`CMD Move Cart`);
* `10_centro_validado.png` — casa central validada;
* `20_ia_casa_1.png` … `24_ia_casa_4.png` — braço em cada jogada da IA;
* `movimento_ia.gif` — sequência completa de uma jogada (28 frames);
* `30_final.png` — fim da partida (empate) com o braço em HOME.

A partida foi jogada contra a IA `Impossível`; o braço só se move nas jogadas
da IA, sempre por `MotionPlanner`/`SafetyController`, e regressa a HOME.

---

## 10. Erros comuns

| Sintoma | Causa provável | Resolução |
|---|---|---|
| “ligação bloqueada a …” | host/porta diferentes de `127.0.0.1:3921` | usa o iRC local; a trava é intencional |
| “Connection refused” | iRC fechado ou CRI inativo | abre o RobotControl e ativa o CRI |
| “sem CMDACK …” | iRC não respondeu no tempo limite | verifica o simulador; reinicia a ligação |
| “cinemática inválida” | pose fora do espaço de trabalho | reposiciona/valida a calibração |
| “casa (r,c) sem posição calibrada” | falta preencher as 9 casas | usa **Calibrar casas do robô** |
| “não formam um paralelogramo” | cantos interiores ou centros das casas | repete o ensaio nos cantos **exteriores** |
| “ponto de recolha … não calibrado” | falta a pilha X ou O | preenche **Recolha X/O** no diálogo |
| “garra sem DOUT configurado” | DOUT vazio ou `null` | indica o DOUT da garra (0..63) |
| “movimentos desativados” | `ROBOT_ENABLED=False` | valida a calibração e marca **Permitir movimentos** |
| Nenhuma câmara encontrada | câmara ocupada/desligada | fecha outras apps e usa **Procurar** |
| “câmara não calibrada” | faltam os 4 cantos | **Calibrar câmara (4 cantos)** |
| Deteções INCERTAS | iluminação/peças pouco contrastadas | melhora a luz, centra as peças, usa confirmação manual |
| “Ollama indisponível” | servidor Ollama desligado ou URL errada | arranca `ollama serve` e carrega em **↻** |
| “modelo não devolveu jogada legal” | JSON inválido/casa ocupada ou modelo fraco | escolhe outro modelo; o jogo não usa o minimax sem avisar |

---

## 11. Segurança

* `SIMULATION = True` e `ROBOT_ENABLED = False` em `config.py`.
* Apenas loopback (`127.0.0.1`) e porta `3921`; sem IPs de hardware físico.
* Limites articulares do log do controlador, limites cartesianos
  configuráveis, `Z_MIN = 180 mm`, velocidade máxima e orientação validadas
  antes de cada comando.
* Movimento bloqueado se a cinemática não estiver OK ou houver erros ativos.
* Sequência abortada e `Move Stop` enviado em timeout/falha.
* A garra só atua com **Permitir movimentos** ativo, calibração completa e
  DOUT válido; abrir/fechar é validado como qualquer movimento.
* A colocação exige os pontos de recolha calibrados e recusa-se a começar se
  faltar qualquer posição.
* A IA nunca importa o controlador: escolhe apenas a casa. O modelo Ollama
  é contactado no `OLLAMA_URL` configurado (por omissão, loopback).
* O simulador não deteta colisões com objetos inexistentes na cena 3D —
  mantém a área de trabalho livre.

---

## 12. Próximos passos (não incluídos)

A colocação física com garra já está incluída (fase 2). Ficam para depois:
reabastecimento automático de pilhas, reconhecimento após cada jogada,
comunicação por voz, explicação das decisões e outros jogos de tabuleiro.

> A sequência de colocação foi validada apenas com um controlador CRI falso —
> o primeiro ensaio real deve ser feito no iRC simulado, com uma peça leve e a
> mão no botão de paragem.
