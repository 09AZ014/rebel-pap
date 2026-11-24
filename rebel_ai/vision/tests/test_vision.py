r"""
Testes do rebel_ai.vision — sem internet, sem câmara, sem YOLO real.
====================================================================
Cobertura:
  - deteção de cor em HSV (fixtures sintéticas);
  - BBox (centro, área, clamp);
  - CentroidTracker (IDs estáveis, novos, desaparecidos, limite de distância);
  - calibration (homografia com pontos sintéticos, erros explícitos);
  - VisionSystem.process_frame com detector MOCK (não corre YOLO real);
  - seguranças: ROBOT_ENABLED False, get_object_target sem calibração.
"""

from __future__ import annotations

import unittest

import numpy as np

from rebel_ai.vision import (
    BBox, CameraCalibration, CentroidTracker, DetectedObject, VisionConfig,
    VisionSystem, detect_color, get_object_target,
)
from rebel_ai.vision.config import ROBOT_ENABLED
from rebel_ai.vision.tests.fixtures import CORES_TESTE, imagem_sinetica


def make_det(cls: str = "bottle", center: tuple[int, int] = (320, 240),
             size: int = 60, confidence: float = 0.9,
             color: str = "desconhecida") -> DetectedObject:
    cx, cy = center
    half = size // 2
    return DetectedObject(
        id=-1, cls=cls, color=color, confidence=confidence,
        bbox=BBox(x1=cx - half, y1=cy - half, x2=cx + half, y2=cy + half),
    )


# ---------------------------------------------------------------------------
# 1. Cor
# ---------------------------------------------------------------------------
class ColorTests(unittest.TestCase):

    def test_cor_solidas_sao_detectadas(self):
        for nome, bgr in CORES_TESTE.items():
            with self.subTest(cor=nome):
                img = imagem_sinetica(bgr)
                bb = BBox(x1=200, y1=150, x2=440, y2=330)
                self.assertEqual(nome, detect_color(img, bb), f"cor {nome} falhou")

    def test_bbox_fora_da_imagem_da_desconhecida(self):
        img = imagem_sinetica(CORES_TESTE["vermelho"])
        bb = BBox(x1=1000, y1=1000, x2=1100, y2=1100)
        self.assertEqual("desconhecida", detect_color(img, bb))

    def test_fundo_neutro_sem_objeto_da_desconhecida_ou_neutro(self):
        # área toda cinzenta clara: nunca pode devolver vermelho/verde/azul
        img = np.full((480, 640, 3), 200, dtype=np.uint8)
        bb = BBox(x1=100, y1=100, x2=300, y2=300)
        self.assertNotIn(detect_color(img, bb),
                         {"vermelho", "verde", "azul", "amarelo"})


# ---------------------------------------------------------------------------
# 2. BBox
# ---------------------------------------------------------------------------
class BBoxTests(unittest.TestCase):

    def test_centro_e_area(self):
        bb = BBox(x1=10, y1=20, x2=30, y2=50)
        self.assertEqual((20, 35), bb.center)
        self.assertEqual(20 * 30, bb.area)

    def test_clamp_reduz_fora_da_imagem(self):
        bb = BBox(x1=-10, y1=-10, x2=2000, y2=2000).clamped(640, 480)
        self.assertEqual((0, 0, 640, 480), (bb.x1, bb.y1, bb.x2, bb.y2))

    def test_clamp_vazio_tem_area_zero(self):
        bb = BBox(x1=700, y1=100, x2=800, y2=200).clamped(640, 480)
        self.assertEqual(0, bb.area)


# ---------------------------------------------------------------------------
# 3. Tracker
# ---------------------------------------------------------------------------
class TrackerTests(unittest.TestCase):

    def test_id_estavel_entre_frames(self):
        tr = CentroidTracker()
        d1 = make_det(center=(100, 100))
        tr.update([d1])
        self.assertEqual(0, d1.id)
        # move 10 px -> mesmo ID
        d2 = make_det(center=(110, 105))
        tr.update([d2])
        self.assertEqual(0, d2.id)

    def test_dois_objetos_tem_ids_diferentes_e_estaveis(self):
        tr = CentroidTracker()
        a1, b1 = make_det(center=(100, 100)), make_det(center=(400, 300))
        tr.update([a1, b1])
        ids1 = {a1.id, b1.id}
        self.assertEqual(2, len(ids1))
        a2, b2 = make_det(center=(102, 98)), make_det(center=(405, 295))
        tr.update([a2, b2])
        self.assertEqual({a2.id, b2.id}, ids1)
        self.assertEqual(a2.id, a1.id)          # centros quase iguais

    def test_objeto_novo_proximo_nao_rouba_id_distante(self):
        tr = CentroidTracker(max_distance=60.0)
        d1 = make_det(center=(100, 100))
        tr.update([d1])
        d2 = make_det(center=(400, 400))        # longe -> novo ID
        tr.update([d2])
        self.assertEqual(1, d2.id)

    def test_id_some_apos_max_disappeared(self):
        tr = CentroidTracker(max_disappeared=3)
        d1 = make_det(center=(100, 100))
        tr.update([d1])
        oid = d1.id
        for _ in range(4):                      # 4 frames sem o objeto
            tr.update([])
        self.assertNotIn(oid, tr.objects)

    def test_id_sobrevive_a_falha_curta(self):
        tr = CentroidTracker(max_disappeared=3)
        d1 = make_det(center=(100, 100))
        tr.update([d1])
        oid = d1.id
        tr.update([])                           # 1 frame sem o objeto
        d2 = make_det(center=(100, 100))
        tr.update([d2])
        self.assertEqual(oid, d2.id)

    def test_cruzamento_nao_troca_ids(self):
        """Dois objetos que trocam de posição em 1 frame não podem trocar IDs
        (distância > max_distance força IDs novos em vez de casamento errado)."""
        tr = CentroidTracker(max_distance=60.0)
        a1, b1 = make_det(center=(100, 100)), make_det(center=(300, 100))
        tr.update([a1, b1])
        a2, b2 = make_det(center=(300, 100)), make_det(center=(100, 100))
        tr.update([a2, b2])
        # nenhum casamento é possível (200 px > 60) -> IDs novos, sem troca
        self.assertNotEqual(a2.id, a1.id)
        self.assertNotEqual(b2.id, b1.id)
        self.assertNotEqual(a2.id, b2.id)


# ---------------------------------------------------------------------------
# 4. Calibração
# ---------------------------------------------------------------------------
class CalibrationTests(unittest.TestCase):

    def test_homografia_identidade_simples(self):
        """Escala 2x com offset: robot = 2*px + (10, 5)."""
        calib = CameraCalibration()
        pts_px = [(0, 0), (100, 0), (0, 100), (100, 100)]
        pts_rb = [(10, 5), (210, 5), (10, 205), (210, 205)]
        calib.load_from_points(pts_px, pts_rb)
        x, y, z = calib.pixel_to_robot(50, 50, 200.0)
        self.assertAlmostEqual(110.0, x, places=2)
        self.assertAlmostEqual(105.0, y, places=2)
        self.assertEqual(200.0, z)

    def test_sem_calibracao_levanta_erro(self):
        calib = CameraCalibration()
        with self.assertRaises(RuntimeError):
            calib.pixel_to_robot(10, 10, 200.0)

    def test_pontos_insuficientes_ou_colineares_falham(self):
        calib = CameraCalibration()
        with self.assertRaises(ValueError):
            calib.load_from_points([(0, 0), (10, 10)], [(0, 0), (10, 10)])
        with self.assertRaises(ValueError):
            calib.load_from_points(
                [(0, 0), (10, 10), (20, 20), (30, 30)],      # colineares
                [(0, 0), (10, 10), (20, 20), (30, 30)])

    def test_get_object_target_sem_calibracao_tem_robot_none(self):
        obj = make_det()
        obj.id = 7
        alvo = get_object_target(7, {7: obj}, None)
        self.assertIsNone(alvo["robot_x"])
        self.assertEqual("bottle", alvo["class"])
        with self.assertRaises(KeyError):
            get_object_target(99, {7: obj}, None)


# ---------------------------------------------------------------------------
# 5. VisionSystem com detector MOCK
# ---------------------------------------------------------------------------
class MockDetector:
    """Substituto do YOLO: devolve sempre as mesmas deteções (determinístico)."""

    def __init__(self, deteccoes: list[DetectedObject]) -> None:
        self.deteccoes = deteccoes
        self.calls = 0

    def detect(self, frame):
        self.calls += 1
        # clona para simular deteções novas a cada frame (ids não atribuídos)
        return [DetectedObject(id=-1, cls=d.cls, color=d.color,
                               confidence=d.confidence, bbox=BBox(**d.bbox.__dict__))
                for d in self.deteccoes]


class VisionSystemTests(unittest.TestCase):

    def test_process_frame_com_mock_atribui_ids_e_cores(self):
        img = imagem_sinetica(CORES_TESTE["vermelho"])
        cfg = VisionConfig()
        vs = VisionSystem(cfg, detector=MockDetector(
            [make_det(cls="bottle", center=(320, 240))]))
        dets = vs.process_frame(img)
        self.assertEqual(1, len(dets))
        self.assertEqual(0, dets[0].id)
        self.assertEqual("vermelho", dets[0].color)   # color.py correu
        self.assertIn(0, vs.objects)

    def test_tracking_atribuido_pelo_sistema(self):
        img = imagem_sinetica(CORES_TESTE["azul"])
        vs = VisionSystem(VisionConfig(), detector=MockDetector(
            [make_det(center=(200, 200)), make_det(center=(450, 350))]))
        d1 = vs.process_frame(img)
        ids1 = {d.id for d in d1}
        d2 = vs.process_frame(img)
        self.assertEqual(ids1, {d.id for d in d2})    # estáveis

    def test_cor_desligada_mantem_desconhecida(self):
        img = imagem_sinetica(CORES_TESTE["vermelho"])
        cfg = VisionConfig(color_detection=False)
        vs = VisionSystem(cfg, detector=MockDetector([make_det()]))
        dets = vs.process_frame(img)
        self.assertEqual("desconhecida", dets[0].color)

    def test_tracking_desligado_ids_ficam_negativos(self):
        img = imagem_sinetica(CORES_TESTE["verde"])
        cfg = VisionConfig(tracking_enabled=False)
        vs = VisionSystem(cfg, detector=MockDetector([make_det()]))
        dets = vs.process_frame(img)
        self.assertEqual(-1, dets[0].id)
        self.assertEqual({}, vs.objects)


# ---------------------------------------------------------------------------
# 6. Segurança
# ---------------------------------------------------------------------------
class SafetyTests(unittest.TestCase):

    def test_robot_enabled_esta_false(self):
        self.assertFalse(ROBOT_ENABLED)

    def test_config_rejeita_valores_invalidos(self):
        with self.assertRaises(ValueError):
            VisionConfig(confidence_threshold=1.5)
        with self.assertRaises(ValueError):
            VisionConfig(skip_frames=-1)
        with self.assertRaises(ValueError):
            VisionConfig(width=0)

    def test_vision_system_trava_robo_ativo(self):
        import rebel_ai.vision.config as cfg_mod
        original = cfg_mod.ROBOT_ENABLED
        try:
            cfg_mod.ROBOT_ENABLED = True       # simula alguém que o ligou
            with self.assertRaises(RuntimeError):
                VisionSystem(VisionConfig(), detector=MockDetector([]))
        finally:
            cfg_mod.ROBOT_ENABLED = original


if __name__ == "__main__":
    unittest.main()
