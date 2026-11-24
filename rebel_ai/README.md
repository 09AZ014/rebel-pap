# ReBeL AI Assistant

Assistente de IA para o **ReBeL-6DOF-03** (simulado no iRC igus Robot Control),
controlável por **texto** ou **voz**.

> ⚠️ Este projeto **não substitui** o `rebel_gestos.py` — reutiliza-o.
> Os scripts existentes (`rebel_gestos.py`, `rebel_test.py`, `test_rebel_gestos.py`)
> continuam intactos e funcionais.

## Arquitetura

```
Utilizador (texto/voz)
        │
        ▼
  rebel_ai/voice.py        microfone → speech-to-text (opcional)
        │
        ▼
  rebel_ai/llm.py          IA: pedido → plano JSON estruturado
        │                  (OpenRouter / OpenAI / Ollama — trocável)
        ▼
  rebel_ai/safety.py       SafetyController — AUTORIDADE FINAL
        │                  estrutura, limites, Z_MIN, velocidade, estado
        ▼
  rebel_ai/robot.py        executa APENAS planos validados
        │                  (reutiliza RebelPlayer/GESTOS de rebel_gestos)
        ▼
     iRC (127.0.0.1:3921)  →  ReBeL simulado
```

**Princípio fundamental:** a IA é o cérebro de alto nível, o Python é a lógica,
a segurança decide, o iRC/ReBeL executa. A IA **nunca** tem autoridade direta
sobre o hardware — não vê comandos CRI e não pode produzi-los.

## Instalação

Requisitos: Windows, Python 3.14, iRC 15.0.2 com o ReBeL simulado a correr.

Instala primeiro as dependências do [README principal](../README.md), incluindo
o `CRI-Python-Lib` oficial. Para voz, acrescenta:

```bash
py -m pip install SpeechRecognition pyaudio
```

> Se o PyAudio falhar no Python 3.14:
> `py -m pip install pipwin && py -m pipwin install pyaudio`

Sem nenhuma destas dependências o assistente funciona em modo texto
(e `--test` funciona sempre — não liga a nada).

## Configuração da IA

O backend é trocável por variáveis de ambiente — não está preso a nenhum modelo:

| Variável | Default | Descrição |
|---|---|---|
| `AI_PROVIDER` | `openrouter` | `openrouter` \| `openai` \| `ollama` |
| `AI_MODEL` | `meta-llama/llama-3.1-8b-instruct` | modelo a usar |
| `AI_API_KEY` | *(vazia)* | chave de API (desnecessária para ollama) |
| `AI_BASE_URL` | *(vazia)* | endpoint alternativo compatível com OpenAI |
| `AI_TIMEOUT` | `30` | segundos por pedido |

Exemplos:

```bash
# OpenRouter (grátis/barato):
set AI_PROVIDER=openrouter
set AI_MODEL=meta-llama/llama-3.1-8b-instruct
set AI_API_KEY=sk-or-...

# OpenAI:
set AI_PROVIDER=openai
set AI_MODEL=gpt-4o-mini
set AI_API_KEY=sk-...

# Ollama local (igual ao rebel_gestos):
set AI_PROVIDER=ollama
set OLLAMA_MODEL=llama3.2:1b
```

Sem chave/IA disponível, o assistente degrada automaticamente para
**fallback por palavras-chave** (reutiliza `fallback_keywords` do `rebel_gestos`).

## Configuração do microfone

Por omissão usa o motor **Google Web Speech** (gratuito, `pt-PT`, exige internet).
Alternativa offline: `set REBEL_VOICE_ENGINE=sphinx`.

Variáveis úteis:

| Variável | Default | Descrição |
|---|---|---|
| `REBEL_VOICE_ENGINE` | `google` | `google` \| `sphinx` |
| `REBEL_VOICE_TIMEOUT` | `6` | s à espera de começar a falar |
| `REBEL_VOICE_PHRASE_LIMIT` | `10` | s máximos por frase |

## Execução

```bash
py rebel_assistente.py          # menu [T]exto / [V]oz / [M]contínuo / [Q]sair
py rebel_assistente.py --text   # direto em modo texto
py rebel_assistente.py --voice  # direto em modo voz
py rebel_assistente.py --test   # dry-run: sem iRC, sem rede, sem robô
py rebel_assistente.py --no-ai  # só palavras-chave (offline)
py rebel_assistente.py --debug  # detalhes extra
```

Comandos locais no terminal: `status`, `menu`, `gestos`, `help`, `stop`,
`home`, `quit`.

### Exemplos de comandos

```
Tu> acena
Tu> faz tchau
Tu> vai para a posição inicial
Tu> acena duas vezes e depois volta para o início
Tu> leva a ponta do braço para x 250 y 100 z 300
Tu> apanha o objeto da esquerda
Tu> faz pedra papel tesoura
Tu> faz uma dança
Tu> para
```

Para movimentos cartesianos há confirmação no terminal antes de executar
(`Ação move o robô. Confirmar? (s/N)`).

## Modo simulação e hardware real

`SIMULATION = True` é o **default** e é controlado por env vars com **trava dupla**:

```bash
set REBEL_SIMULATION=0
set REBEL_I_UNDERSTAND_REAL_MODE=yes   # sem isto, o programa aborta
```

Em modo real os limites ficam automaticamente mais restritivos
(velocidade ≤ 50%, ≤ 4 ações por pedido).

Limites ativos (reutilizados de `rebel_gestos.py` — fonte única):

- Juntas: A1 ±179, A2/A3 −80..140, A4 ±179, A5 ±95, A6 ±179
- `Z_MIN = 180 mm` (validado antes de cada movimento)
- Cartesianos: X 0–450, Y ±250, Z 180–600 (configurável via `REBEL_X_MIN`…`REBEL_Z_MAX`)
- Máx. 7 ações por pedido (`REBEL_MAX_ACTIONS`)

O estado do robô é verificado **antes e depois** de cada sequência
(`NoError`/`KinOK`); qualquer erro CRI interrompe a sequência imediata.

## Como ligar depois ao ReBeL físico

1. Feche o simulador e ligue o robô real; confirme o IP/porta no iRC
   (`REBEL_HOST` / `REBEL_PORT`, default `127.0.0.1:3921`).
2. Reveja os limites **reais** no manual do ReBeL e ajuste-os em
   `rebel_gestos.py` (únicos, partilhados por todos os scripts).
3. Ative as duas env vars do modo real (acima) e teste primeiro com
   movimentos lentos: `set REBEL_MAX_VELOCITY=20`.
4. Execute `py rebel_assistente.py --test` antes de cada sessão real —
   valida o pipeline sem tocar no hardware.

## Testes

```bash
py -m unittest test_rebel_ai -v        # 18 testes do assistente
py -m unittest test_rebel_gestos -v    # 6 testes originais (continuam OK)
py rebel_assistente.py --test          # demo end-to-end sem iRC
```

Cobertura: comando de texto, JSON válido/inválido, gesto inexistente, junta
fora de limites, Z abaixo de `Z_MIN`, `stop`, `home`, múltiplas ações, falha
da IA, falha de ligação CRI, falha de voz, extração de JSON cercado.

## Ficheiros

```
rebel_assistente.py     entrypoint (args: --text --voice --test --no-ai --debug)
rebel_ai/
  __init__.py           API pública
  config.py             configuração + limites (de rebel_gestos) + trava modo real
  commands.py           contrato JSON estrito (intent/actions/types)
  safety.py             SafetyController (estrutura → valores → runtime)
  llm.py                backends IA (OpenRouter/OpenAI/Ollama) + keywords
  voice.py              microfone → texto (SpeechRecognition, opcional)
  robot.py              RobotSession real/simulada (reutiliza RebelPlayer)
  assistant.py          UI de terminal e orquestração
test_rebel_ai.py        testes unitários
```
