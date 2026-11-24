r"""Testes de calibração (categorias 12-13): nove pontos e conversão."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from rebel_tictactoe import config
from rebel_tictactoe.robot.calibration import (BoardCalibration,
                                               CalibrationError)
from rebel_tictactoe.vision.calibration import CameraCalibration


def corner(x: float, y: float, z: float = 250.0) -> dict:
    return {"x": x, "y": y, "z": z, "a": 180.0, "b": 0.0, "c": 180.0}


class NineCellCalibrationTests(unittest.TestCase):
    """12. Calibração dos nove pontos."""

    def test_calibracao_incompleta_falha(self):
        calib = BoardCalibration()
        self.assertFalse(calib.is_calibrated)
        self.assertEqual(list(range(9)), calib.missing_cells)
        with self.assertRaises(CalibrationError):
            calib.get_cell_robot_position(0, 0)

    def test_guardar_casa_e_ler(self):
        calib = BoardCalibration()
        calib.set_cell(1, 2, corner(300, -50))
        self.assertEqual(300.0, calib.get_cell_robot_position(1, 2)["x"])
        self.assertIn(5, calib.cells)
        calib.clear_cell(1, 2)
        with self.assertRaises(CalibrationError):
            calib.get_cell_robot_position(1, 2)

    def test_nove_casas_calibradas(self):
        calib = BoardCalibration()
        for row in range(3):
            for col in range(3):
                calib.set_cell(row, col, corner(100 + 50 * col, -100 + 50 * row))
        self.assertTrue(calib.is_calibrated)
        self.assertEqual([], calib.missing_cells)

    def test_posicao_incompleta_e_rejeitada(self):
        calib = BoardCalibration()
        with self.assertRaises(CalibrationError):
            calib.set_cell(0, 0, {"x": 1, "y": 2})


class GridGenerationTests(unittest.TestCase):
    """13. Conversão de coordenadas (cantos -> nove centros, bilinear)."""

    def test_centros_interpolados(self):
        calib = BoardCalibration()
        calib.generate_grid_from_corners(
            top_left=corner(100, 100), top_right=corner(300, 100),
            bottom_left=corner(100, 300), bottom_right=corner(300, 300))
        self.assertTrue(calib.is_calibrated)
        center = calib.get_cell_robot_position(1, 1)
        self.assertAlmostEqual(200.0, center["x"], places=3)
        self.assertAlmostEqual(200.0, center["y"], places=3)
        first = calib.get_cell_robot_position(0, 0)
        self.assertAlmostEqual(100 + 200 / 6, first["x"], places=3)
        self.assertAlmostEqual(100 + 200 / 6, first["y"], places=3)
        last = calib.get_cell_robot_position(2, 2)
        self.assertAlmostEqual(300 - 200 / 6, last["x"], places=3)
        self.assertAlmostEqual(300 - 200 / 6, last["y"], places=3)

    def test_centros_correspondem_aos_pixels(self):
        """O centro (u,v)=(col+.5,row+.5)/3 é o mesmo nos dois lados."""
        size = config.BOARD_WARP_SIZE
        centers = [((c + 0.5) * size / 3, (r + 0.5) * size / 3)
                   for r in range(3) for c in range(3)]
        calib = BoardCalibration()
        calib.generate_grid_from_corners(
            corner(0, 0), corner(size, 0), corner(0, size), corner(size, size))
        for index, (px, py) in enumerate(centers):
            pos = calib.cells[index]
            self.assertAlmostEqual(px, pos["x"], places=3)
            self.assertAlmostEqual(py, pos["y"], places=3)

    def test_z_interpolado_entre_cantos(self):
        calib = BoardCalibration()
        calib.generate_grid_from_corners(
            corner(0, 0, z=200), corner(100, 0, z=300),
            corner(0, 100, z=200), corner(100, 100, z=300))
        center = calib.get_cell_robot_position(1, 1)
        self.assertAlmostEqual(250.0, center["z"], places=3)


class JsonPersistenceTests(unittest.TestCase):
    def test_roundtrip_json(self):
        calib = BoardCalibration()
        calib.set_cell(2, 1, corner(250, 25))
        calib.approach_height = 42.0
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "calibration.json"
            calib.save(path)
            loaded = BoardCalibration.load(path)
        self.assertEqual(calib.cells[7]["x"], loaded.cells[7]["x"])
        self.assertEqual(42.0, loaded.approach_height)

    def test_ficheiro_incluido_tem_casas_recolhas_e_dout(self):
        data = json.loads(config.ROBOT_CALIBRATION_FILE.read_text(
            encoding="utf-8"))
        self.assertEqual({str(i) for i in range(9)}, set(data["cells"]))
        calib = BoardCalibration.load()
        self.assertTrue(calib.is_calibrated)
        self.assertEqual({"X", "O"}, set(calib.pickup))
        self.assertIsNotNone(calib.effective_gripper_dout())
        for pos in list(calib.cells.values()) + list(calib.pickup.values()):
            self.assertGreaterEqual(pos["z"], config.Z_MIN)
        for corner in calib.corners.values():
            self.assertGreaterEqual(corner["z"], config.Z_MIN)

    def test_json_invalido(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.json"
            path.write_text("{invalido", encoding="utf-8")
            with self.assertRaises(CalibrationError):
                BoardCalibration.load(path)


class CameraCornerTests(unittest.TestCase):
    def test_cantos_roundtrip(self):
        calib = CameraCalibration()
        self.assertFalse(calib.is_calibrated)
        calib.set_corners([(10, 10), (500, 10), (500, 500), (10, 500)])
        self.assertTrue(calib.is_calibrated)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "camera.json"
            calib.save(path)
            loaded = CameraCalibration.load(path)
        self.assertEqual(calib.corners, loaded.corners)

    def test_numero_errado_de_cantos(self):
        with self.assertRaises(Exception):
            CameraCalibration().set_corners([(0, 0), (1, 1), (2, 2)])


if __name__ == "__main__":
    unittest.main()
