"""Testes da calibração automática por 4 cantos (sem iRC nem movimentos)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from rebel_tictactoe import config
from rebel_tictactoe.robot.auto_calibration import (CORNER_KEYS, CornerSet,
                                                    analyse, apply_grid,
                                                    build_grid,
                                                    capture_current_position,
                                                    suggest_corners)
from rebel_tictactoe.robot.calibration import (AXES, BoardCalibration,
                                               CalibrationError)
from rebel_tictactoe.robot.robot_controller import RobotError
from rebel_tictactoe.safety.safety import SafetyController


def corner(x: float, y: float, z: float = 250.0, a: float = 180.0,
           b: float = 0.0, c: float = 180.0) -> dict:
    return {"x": x, "y": y, "z": z, "a": a, "b": b, "c": c}


def square(size: float = 300.0, **overrides) -> CornerSet:
    values = {
        "top_left": corner(0.0, 0.0),
        "top_right": corner(size, 0.0),
        "bottom_left": corner(0.0, size),
        "bottom_right": corner(size, size),
    }
    values.update(overrides)
    return CornerSet(**values)


def report_for(corners: CornerSet, approach: float = 50.0,
               velocity: float = 30.0):
    return analyse(corners, safety=SafetyController(),
                   approach_height=approach, velocity=velocity)


class FakeController:
    """Leitura passiva: regista chamadas e nunca move nada."""

    def __init__(self, connected: bool = True) -> None:
        self.connected = connected
        self.calls: list[str] = []

    def get_state(self) -> dict:
        self.calls.append("get_state")
        if not self.connected:
            return {"connected": False, "position": None}
        return {"connected": True, "kinematics": "NO_ERROR",
                "joints": {"a1": 0.0},
                "position": {"x": 210.0, "y": -10.0, "z": 250.0,
                             "a": 180.0, "b": 0.0, "c": 180.0}}


class GridMathTests(unittest.TestCase):
    def test_nove_casas_geradas_nos_centros(self):
        cells = build_grid(square(300.0))
        self.assertEqual(list(range(9)), sorted(cells))
        self.assertAlmostEqual(50.0, cells[0]["x"], places=3)
        self.assertAlmostEqual(50.0, cells[0]["y"], places=3)
        self.assertAlmostEqual(150.0, cells[4]["x"], places=3)
        self.assertAlmostEqual(150.0, cells[4]["y"], places=3)
        self.assertAlmostEqual(250.0, cells[8]["x"], places=3)
        self.assertAlmostEqual(250.0, cells[8]["y"], places=3)

    def test_z_interpolado_entre_cantos(self):
        corners = square(100.0,
                         top_left=corner(0, 0, z=200),
                         top_right=corner(100, 0, z=300),
                         bottom_left=corner(0, 100, z=200),
                         bottom_right=corner(100, 100, z=300))
        self.assertAlmostEqual(250.0, build_grid(corners)[4]["z"], places=3)

    def test_cantos_recuperados_das_nove_casas(self):
        original = square(300.0)
        cells = build_grid(original)
        recovered = suggest_corners(cells)
        self.assertIsNotNone(recovered)
        for key in CORNER_KEYS:
            for axis in ("x", "y", "z", "a", "b", "c"):
                self.assertAlmostEqual(getattr(original, key)[axis],
                                       getattr(recovered, key)[axis], places=3)
        regenerated = build_grid(recovered)
        for index in range(9):
            for axis in AXES:
                self.assertAlmostEqual(cells[index][axis],
                                       regenerated[index][axis], places=6)

    def test_cantos_nao_sao_recuperados_com_casas_em_falta(self):
        cells = build_grid(square(300.0))
        cells.pop(4)
        self.assertIsNone(suggest_corners(cells))

    def test_corner_incompleto_e_rejeitado(self):
        with self.assertRaises(CalibrationError):
            CornerSet(top_left={"x": 0}, top_right=corner(100, 0),
                      bottom_left=corner(0, 100),
                      bottom_right=corner(100, 100))


class ReportTests(unittest.TestCase):
    def test_relatorio_limpo(self):
        report = report_for(square(300.0))
        self.assertTrue(report.ok, report.problems)
        self.assertEqual([], report.warnings)
        self.assertAlmostEqual(0.0, report.skew_mm, places=3)
        self.assertAlmostEqual(100.0, report.pitch_x, places=3)
        self.assertAlmostEqual(100.0, report.pitch_y, places=3)
        self.assertTrue(any("segurança: OK" in line
                            for line in report.lines()))

    def test_aviso_quando_nao_e_paralelogramo(self):
        report = report_for(square(300.0, bottom_right=corner(340, 300)))
        self.assertTrue(report.ok, report.problems)
        self.assertTrue(any("paralelogramo" in w for w in report.warnings))

    def test_aviso_de_orientacao_inconsistente(self):
        report = report_for(square(300.0, top_right=corner(300, 0, a=210)))
        self.assertTrue(any("orientação A" in w for w in report.warnings))

    def test_aviso_de_desnivel(self):
        report = report_for(square(300.0, bottom_right=corner(300, 300, z=300)))
        self.assertTrue(any("desnível" in w for w in report.warnings))

    def test_aviso_de_passo_pequeno(self):
        report = report_for(square(20.0))
        self.assertTrue(any("passo" in w for w in report.warnings))

    def test_casa_fora_dos_limites_reprova(self):
        report = report_for(square(
            300.0,
            top_left=corner(600, 0), top_right=corner(900, 0),
            bottom_left=corner(600, 300), bottom_right=corner(900, 300)))
        self.assertFalse(report.ok)
        self.assertTrue(any("fora de" in p for p in report.problems))


class ApplyTests(unittest.TestCase):
    def test_apply_copia_casas_e_cantos(self):
        calibration = BoardCalibration()
        report = report_for(square(300.0))
        apply_grid(calibration, report)
        self.assertTrue(calibration.is_calibrated)
        self.assertEqual(set(CORNER_KEYS), set(calibration.corners))
        self.assertEqual(9, len(json.loads(json.dumps(
            calibration.to_dict()))["cells"]))
        self.assertEqual(set(CORNER_KEYS),
                         set(calibration.to_dict()["corners"]))

    def test_apply_recusa_relatorio_com_erros(self):
        calibration = BoardCalibration()
        report = report_for(square(
            300.0,
            top_left=corner(600, 0), top_right=corner(900, 0),
            bottom_left=corner(600, 300), bottom_right=corner(900, 300)))
        with self.assertRaises(CalibrationError):
            apply_grid(calibration, report)
        self.assertEqual({}, calibration.cells)

    def test_cantos_roundtrip_json(self):
        calibration = BoardCalibration()
        calibration.generate_grid_from_corners(
            corner(10, 20), corner(310, 20), corner(10, 320), corner(310, 320))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "calibration.json"
            calibration.save(path)
            loaded = BoardCalibration.load(path)
        self.assertEqual(calibration.corners, loaded.corners)
        self.assertEqual(calibration.cells, loaded.cells)

    def test_ficheiro_incluido_tem_cantos_validados(self):
        data = json.loads(config.ROBOT_CALIBRATION_FILE.read_text(
            encoding="utf-8"))
        self.assertEqual(set(CORNER_KEYS), set(data["corners"]))
        calibration = BoardCalibration.load()
        self.assertTrue(calibration.is_calibrated)
        self.assertEqual(set(CORNER_KEYS), set(calibration.corners))
        self.assertEqual(set(range(9)), set(calibration.cells))


class CaptureTests(unittest.TestCase):
    def test_le_posicao_atual_sem_mover(self):
        controller = FakeController()
        position = capture_current_position(controller)
        self.assertEqual(210.0, position["x"])
        self.assertEqual(["get_state"], controller.calls)

    def test_sem_ligacao_nao_le(self):
        controller = FakeController(connected=False)
        with self.assertRaises(RobotError):
            capture_current_position(controller)
        self.assertEqual([], controller.calls)


if __name__ == "__main__":
    unittest.main()
