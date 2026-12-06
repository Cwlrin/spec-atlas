"""图 4-1 放置决策的留痕契约。接缝是仓库中供维护者阅读的决策文档。"""

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ADR = ROOT / "docs" / "adr" / "0001-figure-4-1-on-a2h-index.md"


class FigureDecisionTest(unittest.TestCase):
    def test_adr_records_placement_and_rejected_alternatives(self):
        text = ADR.read_text(encoding="utf-8")
        self.assertIn("A2h 索引页", text)
        self.assertIn("留在概览页就地折叠", text)
        self.assertIn("只放进 127 字节详情页", text)

    def test_adr_closes_redraw_check_with_evidence(self):
        text = ADR.read_text(encoding="utf-8")
        self.assertIn("`specs/sff-8472/rev-12.4/notes.md`", text)
        self.assertIn("已结案", text)
        self.assertIn("docs/spec-notes/sff-8472/rev-12.4/figure-4-1.md", text)
        self.assertIn("官方原图", text)
        self.assertIn("并非本站合并绘制", text)

    def test_decision_table_links_to_adr(self):
        text = (ROOT / "DECISIONS.md").read_text(encoding="utf-8")
        self.assertIn("[ADR 0001](docs/adr/0001-figure-4-1-on-a2h-index.md)", text)


if __name__ == "__main__":
    unittest.main()
