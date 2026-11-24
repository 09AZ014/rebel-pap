# Segurança e operação

Este documento resume as proteções implementadas. **Não substitui** o manual do
ReBeL, a avaliação de risco da escola/laboratório nem a supervisão de um
responsável. O projeto é académico e não é um sistema de segurança certificado.

## Princípios

1. **Simulação por omissão.** As aplicações arrancam sem enviar movimentos ao
   hardware real.
2. **A IA não controla o robô diretamente.** O modelo escolhe uma intenção, uma
   casa ou um gesto; o Python valida e só depois envia comandos CRI.
3. **A segurança tem a última palavra.** Limites, estado da cinemática,
   calibração e permissão de movimento são verificados antes de cada comando.
4. **Falhar é parar.** Timeouts, erros CRI e estados inesperados interrompem a
   sequência em vez de continuar.
5. **Loopback por omissão.** A porta CRI usada é `127.0.0.1:3921`.

## Proteções por aplicação

### Jogo do galo (`rebel_tictactoe/`)

- `SIMULATION = True` e `ROBOT_ENABLED = False` em `config.py`.
- Hosts permitidos: `127.0.0.1` e `localhost`; porta `3921`.
- `Z_MIN = 180 mm`; limites articulares e cartesianos validados antes de cada
  movimento.
- A velocidade é limitada e as poses de calibração são validadas.
- A garra só atua com **Permitir movimentos**, calibração completa e DOUT
  válido.
- A colocação exige os pontos de recolha X/O; sem eles, a aplicação recusa
  começar.
- `F8` aciona a paragem de emergência. **NOVO JOGO** ou **REINICIAR** limpam a
  paragem depois de verificares a área.
- O `SafetyController` valida cada casa e o controlador só envia CRI quando a
  ligação e a permissão estão ativas.
- O simulador não deteta colisões com objetos que não existam na cena 3D;
  mantém a área de trabalho livre.

### Assistente (`rebel_ai/`)

- `SIMULATION=True` por omissão.
- Para hardware real são necessárias **duas** condições:
  `REBEL_SIMULATION=0` e `REBEL_I_UNDERSTAND_REAL_MODE=yes`; sem a segunda, o
  programa aborta.
- Limites articulares, cartesianos, `Z_MIN`, velocidade e número de ações são
  validados antes da execução.
- Movimentos cartesianos pedem confirmação no terminal.
- Qualquer erro CRI ou estado inválido interrompe a sequência.
- O modo `--test` não abre rede, iRC nem hardware.

### Gestos (`rebel_gestos.py`)

- Validação de todos os passos antes de mover, incluindo juntas e `Z_MIN`.
- Timeouts de CRI, confirmação por estado e regresso a HOME.
- A garra só usa DOUT se `REBEL_GRIPPER_DOUT` estiver configurado.
- Em caso de falha de transporte, não é enviado um HOME cego.

### Visão (`rebel_ai/vision/`, `vision_cli.py`)

- `ROBOT_ENABLED=False`; a camada de visão não comunica com o robô.
- A calibração câmara→robô produz alvos, mas nenhum comando é enviado nesta
  versão.

## Antes de um ensaio

1. Confirma que estás no simulador ou segue o procedimento do laboratório para
   hardware real.
2. Verifica a área de trabalho e remove objetos estranhos.
3. Confirma os limites reais do teu ReBeL e o `Z_MIN`.
4. Calibra as nove casas e, se aplicável, a garra e os pontos de recolha.
5. Começa com velocidades baixas.
6. Mantém a paragem de emergência acessível.
7. Testa primeiro `py rebel_tictactoe/main.py --test` ou
   `py rebel_assistente.py --test`.

## Limitações

- A precisão depende da calibração e do simulador.
- A visão pode falhar com pouca luz, oclusões ou peças pouco contrastadas.
- A aplicação não substitui barreiras físicas, limit switches ou um sistema de
  segurança certificado.
- A resposta de um modelo de IA pode ser inválida; por isso todas as jogadas e
  planos são validados.
