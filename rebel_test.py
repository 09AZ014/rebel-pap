import asyncio
import time
from cri_lib import CRIController

HOST = "127.0.0.1"
PORT = 3921

# Necessário para o cri_lib funcionar corretamente com Python 3.14
loop = asyncio.new_event_loop()
asyncio.set_event_loop(loop)

robot = CRIController()

try:
    print("[1] A ligar ao iRC...")
    robot.connect(
        HOST,
        PORT,
        application_name="ReBeL-Movement-Test",
        application_version="1.0.0",
    )
    print("[OK] Ligado!")

    print("[2] A pedir controlo ativo...")
    if not robot.set_active_control(True):
        raise RuntimeError("Não foi possível obter o controlo ativo.")
    print("[OK] Controlo ativo.")

    print("[3] A ativar motores...")
    if not robot.enable():
        raise RuntimeError("Não foi possível ativar os motores.")
    print("[OK] Motores ativos.")

    print("[4] A aguardar cinemática...")
    if not robot.wait_for_kinematics_ready():
        raise RuntimeError("A cinemática não ficou pronta.")
    print("[OK] Kinematics OK.")

    # Estado inicial
    state = robot.robot_state
    print("\n=== POSIÇÃO INICIAL ===")
    print(state.position_robot)
    print(state.joints_current)

    print("\n[5] A mover...")

    success = robot.move_joints(
    A1=360,
    A2=-17.12,
    A3=123.05,
    A4=0,
    A5=74.07,
    A6=0,
    E1=0,
    E2=0,
    E3=0,
    velocity=100,
    wait_move_finished=True,
    acceleration=10,
)

    print(f"[RESULTADO] Movimento aceite: {success}")

    time.sleep(1)

    # Estado final
    state = robot.robot_state
    print("\n=== POSIÇÃO FINAL ===")
    print(state.position_robot)
    print(state.joints_current)

finally:
    print("\nA desligar...")

    try:
        robot.disable()
    except Exception as e:
        print(f"Aviso disable: {e}")

    try:
        robot.set_active_control(False)
    except Exception as e:
        print(f"Aviso active control: {e}")

    try:
        robot.close()
    except Exception as e:
        print(f"Aviso close: {e}")

    loop.close()
    print("[OK] Ligação fechada.")
