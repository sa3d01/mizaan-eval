import csv
import io

from spike.prepare_sheet import DEFAULT_ITEMS, DEFAULT_SHEET, PACK, instructions, render


def test_committed_sheet_reproduces_the_blind_export() -> None:
    content = render(PACK, DEFAULT_ITEMS)
    assert content == DEFAULT_SHEET.read_bytes()
    reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig")))
    assert reader.fieldnames == [
        "item_id",
        "dialect",
        "user_message",
        "response",
        "score_1to5",
        "comment",
    ]
    records = list(reader)
    assert [r["response"] for r in records if not r["item_id"]] == instructions()
    assert len(instructions()) == 6
    rows = [r for r in records if r["item_id"]]
    assert len(rows) == len({row["item_id"] for row in rows}) == 240
    assert all(row["score_1to5"] == row["comment"] == "" for row in rows)
