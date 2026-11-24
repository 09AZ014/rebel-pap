# ReBeL AI — PAP

Projeto de **Prova de Aptidão Profissional (PAP)** para o braço robótico
**igus ReBeL-6DOF-03**, explorando controlo por gestos, um assistente de IA por
texto/voz, visão computacional e um jogo do galo contra Minimax ou um modelo
local do Ollama.

O robô é controlado através do **iRC igus Robot Control** pelo protocolo CRI,
por omissão em `127.0.0.1:3921` (simulador). Nenhuma aplicação precisa de
hardware real para arrancar em segurança.

> **Histórico reconstruído:** este projeto foi desenvolvido sem repositório
> Git. O código, os READMEs e os artefactos existentes foram organizados num
> histórico de versões publicado agora. As datas do [`CHANGELOG.md`](CHANGELOG.md)
> são aproximadas pelos ficheiros e não representam commits originais.

![Demonstração do braço a jogar](rebel_tictactoe/demo_robot/movimento_ia.gif)

---

## Versões do projeto

As versões coexistem no repositório: cada uma tem o seu ponto de entrada e a
sua documentação. A versão mais recente é a aplicação de jogo do galo.

| Versão | Marco | Ponto de entrada | Estado |
|---|---|---|---|
| **v1.0.0** | Jogo do galo com Minimax/Ollama, visão, braço e garra | [`rebel_tictactoe/main.py`](rebel_tictactoe/main.py) | Atual |
| **v0.4.0** | Visão: YOLOv8, cor, tracking, homografia e CLI | [`vision_cli.py`](vision_cli.py) | Experimental, sem movimento |
| **v0.3.0** | Assistente por texto/voz com validação de segurança | [`rebel_assistente.py`](rebel_assistente.py) | Funcional |
| **v0.2.0** | Gestos pedidos a uma LLM e executados pelo braço | [`rebel_gestos.py`](rebel_gestos.py) | Funcional |
| **v0.1.0** | Primeira ligação CRI e movimento de juntas | [`rebel_test.py`](rebel_test.py) | Marco inicial |

O detalhe de cada alteração está no [`CHANGELOG.md`](CHANGELOG.md). As tags
`v0.1.0` a `v1.0.0` marcam os marcos reconstruídos.

## O que está incluído

- **Jogo do galo (v1.0.0)** — interface Tkinter, três níveis de Minimax, modelo
  local do Ollama, janela com prompt/thinking/resposta, webcam e braço a
  apontar ou colocar peças.
- **Assistente (v0.3.0)** — comandos em português, planos JSON estritos,
  OpenRouter/OpenAI/Ollama, voz opcional e confirmação antes de movimentos
  cartesianos.
- **Gestos (v0.2.0)** — gestos como acenar, dançar ou pedra-papel-tesoura,
  pedidos a um modelo Ollama com fallback por palavras-chave.
- **Visão (v0.4.0)** — deteção de objetos, cor e tracking; `ROBOT_ENABLED=False`
  garante que esta camada não envia comandos ao robô.
- **Histórico** — capturas do ensaio no simulador em
  [`rebel_tictactoe/demo_robot/`](rebel_tictactoe/demo_robot/).

## Segurança primeiro

O modo de simulação é o default. O hardware real nunca é ativado por omissão.

- `SIMULATION = True` e `ROBOT_ENABLED = False` na aplicação do jogo.
- Comunicação apenas por loopback (`127.0.0.1:3921`).
- `Z_MIN = 180 mm`, limites articulares/cartesianos, velocidade e orientação
  validados antes dos comandos.
- Paragem de emergência (`F8`) e interrupção de sequências em falhas CRI.
- O assistente exige **duas** variáveis explícitas para aceitar hardware real:
  `REBEL_SIMULATION=0` e `REBEL_I_UNDERSTAND_REAL_MODE=yes`.

Lê o guia completo em [`docs/SEGURANCA.md`](docs/SEGURANCA.md). Este projeto é
académico e **não é um sistema de segurança certificado**.

---

## Início rápido

### Obter o código

```powershell
git clone https://github.com/09AZ014/rebel-pap.git
cd rebel-pap
```

### Requisitos

- Windows 10/11 (o projeto foi testado em Windows com Python 3.14);
- Python 3.14 com Tkinter;
- iRC V15.0.2 com o ReBeL simulado, para as partes que comunicam por CRI;
- webcam, para reconhecimento visual;
- Ollama, opcional, para os motores de IA locais.

O `CRI-Python-Lib` não é copiado para este repositório; instala-o a partir do
projeto oficial (MIT):

```powershell
git clone https://github.com/CommonplaceRobotics/CRI-Python-Lib.git
py -m pip install -e CRI-Python-Lib
```

### Instalar as dependências Python

```powershell
py -m pip install -r requirements.txt
```

Para voz, instala também o `PyAudio` (pode falhar no Python 3.14):

```powershell
py -m pip install pyaudio
# alternativa indicada no README do assistente:
py -m pip install pipwin
py -m pipwin install pyaudio
```

O modelo `yolov8n.pt` não está versionado (pesos e licença própria da
Ultralytics). A Ultralytics descarrega-o na primeira utilização; em alternativa,
coloca o ficheiro na raiz do projeto.

### Executar

```powershell
# jogo do galo (versão atual)
py rebel_tictactoe/main.py

# assistente por texto/voz
py rebel_assistente.py

# gestos
py rebel_gestos.py

# visão, sem movimentos do robô
py vision_cli.py

# primeira ligação CRI (marco v0.1)
py rebel_test.py
```

Para o Ollama, arranca o servidor e descarrega um modelo:

```powershell
ollama serve
ollama pull llama3.2:1b
```

A aplicação do jogo usa `http://127.0.0.1:11434` por omissão e não requer
nenhum pacote Python do Ollama. O modelo é escolhido em **Motor da IA**.

## Estrutura

```text
.
├── rebel_tictactoe/       # v1.0.0: jogo, visão, robô, Ollama e 112 testes
├── rebel_ai/              # v0.3.0: assistente + visão experimental
├── rebel_assistente.py    # entrada do assistente
├── rebel_gestos.py        # v0.2.0: gestos e camada CRI reutilizada
├── rebel_test.py          # v0.1.0: ligação CRI e primeiro movimento
├── vision_cli.py          # v0.4.0: CLI de visão
├── tools_vision_smoke.py  # smoke test de visão, sem robô
├── docs/                  # segurança e documentação transversal
├── CHANGELOG.md           # versões e alterações
└── requirements.txt       # dependências Python do repositório
```

Documentação específica:

- [Jogo do galo — arquitetura, calibração, Ollama e testes](rebel_tictactoe/README.md)
- [Assistente — IA, voz, comandos e limites](rebel_ai/README.md)
- [Segurança e operação](docs/SEGURANCA.md)
- [Alterações por versão](CHANGELOG.md)

## Testes

Os testes não abrem sockets reais, não usam a câmara e não movem o robô.

```powershell
# núcleo, gestos e visão experimental
py -m pytest -q test_rebel_ai.py test_rebel_gestos.py rebel_ai/vision/tests

# jogo do galo
cd rebel_tictactoe
py -m pytest tests -q
```

Resultado verificado nesta versão:

- **47 passed, 6 subtests passed** no núcleo/visão;
- **112 passed, 3 subtests passed** no jogo do galo.

Sem `pytest`, o jogo também tem um runner baseado em `unittest`:

```powershell
py rebel_tictactoe/main.py --test
```

## Dados e privacidade

- `rebel_tictactoe/data/calibration.json` é uma **calibração de demonstração
  para o simulador**, necessária para os testes; não são medidas do braço
  físico.
- `camera_calibration.json`, caches, logs, `.vscode/`, calibrações locais e
  pesos `*.pt` ficam fora do Git (ver [`.gitignore`](.gitignore)).
- Chaves de API são lidas de variáveis de ambiente (`AI_API_KEY`); não são
  guardadas no repositório.
- Antes de publicar capturas ou calibrações de um laboratório real, confirma
  que não revelam informação sensível.

## Tecnologias e licenças de terceiros

Python, Tkinter, OpenCV, NumPy, Pillow, `CRI-Python-Lib` (MIT),
Ultralytics YOLOv8 (AGPL-3.0) e Ollama. O `CRI-Python-Lib` e os pesos YOLO não
são redistribuídos neste repositório. Revê as licenças dos componentes antes de
redistribuir o projeto.
