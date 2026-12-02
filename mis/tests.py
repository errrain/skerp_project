from django.test import SimpleTestCase

from mis.trace.views import LotType, detect_lot_type


class DetectLotTypeTests(SimpleTestCase):
    """LOT 번호 접두어 → LOT 타입 판별 (DB 불필요)."""

    def test_known_formats(self):
        cases = {
            "OR20260210005": LotType.ORDER,
            "IN20260210001": LotType.RECEIPT_HEADER,
            "IN20260210001-02": LotType.RECEIPT_LINE,
            "JB20261201003": LotType.WORK,       # 실제 DB 형식 (하이픈 없음)
            "JB20251211-001": LotType.WORK,      # 예전 형식
            "C-20260210-01": LotType.CLOT,
            "SH20260210-001": LotType.SHIP,
        }
        for lot, expected in cases.items():
            with self.subTest(lot=lot):
                self.assertEqual(detect_lot_type(lot), expected)

    def test_case_and_spaces_ignored(self):
        self.assertEqual(detect_lot_type("  sh20260210-001 "), LotType.SHIP)
        self.assertEqual(detect_lot_type("jb20261201003"), LotType.WORK)

    def test_unknown(self):
        for lot in ["", "XX123", "JB-ABC", "2"]:
            with self.subTest(lot=lot):
                self.assertEqual(detect_lot_type(lot), LotType.UNKNOWN)
