"""C3 extraction and the K2 excerpt check (FR-02, FR-03, NFR-08)."""
from types import SimpleNamespace

from app.extraction import Candidate, OfflineExtractor, verify
from app.extraction.claude import ClaudeExtractor, locate

ex = OfflineExtractor()


def run(text):
    return verify(text, ex.extract(text).items)


def pairs(items, flagged=False):
    return [(c.tooth, c.procedure) for c in items if bool(c.flag) == flagged]


def test_every_line_cites_words_containing_its_tooth():
    text = "Crown on 3. Filling on fourteen, two surfaces. Root canal on tooth 19."
    items = run(text)
    assert pairs(items) == [(3, "crown"), (14, "filling"), (19, "root canal")]
    for c in items:
        assert c.excerpt_start is not None
        words = text[c.excerpt_start:c.excerpt_end].lower()
        assert str(c.tooth) in words or "fourteen" in words


def test_s3_correction_is_flagged_not_guessed():
    items = run("Tooth 2, no, 3 needs a crown.")
    assert pairs(items) == []
    assert items[0].tooth is None and "Unclear" in items[0].flag


def test_no_tooth_number_is_flagged():
    items = run("She needs a crown.")
    assert items[0].tooth is None and items[0].flag == "No tooth number"


def test_watch_and_negated_items_are_not_plan_lines():
    assert run("Watch the filling on 30. No crown on 3 for now.") == []


def test_out_of_range_tooth_is_flagged():
    items = run("Crown on tooth 41.")
    assert items[0].tooth is None and "outside" in items[0].flag


def test_k2_rejects_tooth_not_in_cited_words():
    text = "Crown on tooth 3."
    [c] = verify(text, [Candidate("crown", 14, 0, len(text))])
    assert c.tooth is None and "not in the cited words" in c.flag


def test_k2_rejects_item_without_source_words():
    [c] = verify("Crown on tooth 3.", [Candidate("implant", 9, None, None)])
    assert c.flag.startswith("No source words")


def test_k2_rejects_procedure_not_in_cited_words():
    text = "Crown on tooth 3."
    [c] = verify(text, [Candidate("implant", 3, 0, len(text))])
    assert c.procedure is None and "Procedure" in c.flag


def test_locate_quote():
    assert locate("Crown on tooth 3.", "crown on TOOTH 3") == (0, 16)
    assert locate("Crown on tooth 3.", "implant on 9") == (None, None)


class FakeClient:
    """Stands in for the Anthropic client so the Claude path is tested without a key or network."""

    def __init__(self, text=None, stop="end_turn", error=None):
        self.text, self.stop, self.error, self.calls = text, stop, error, []
        self.messages = self

    def create(self, **kw):
        self.calls.append(kw)
        if self.error:
            raise self.error
        return SimpleNamespace(stop_reason=self.stop, content=[SimpleNamespace(type="text", text=self.text)])


def test_claude_output_is_verified_by_k2():
    text = "Crown on tooth 3. Filling on 14."
    out = ('{"items": [{"procedure": "crown", "tooth": 3, "quote": "Crown on tooth 3", "unclear": false, "reason": ""},'
           ' {"procedure": "filling", "tooth": 15, "quote": "Filling on 14", "unclear": false, "reason": ""},'
           ' {"procedure": "implant", "tooth": 9, "quote": "implant on 9", "unclear": false, "reason": ""}]}')
    client = FakeClient(out)
    items = verify(text, ClaudeExtractor(client=client).extract(text).items)
    assert pairs(items) == [(3, "crown")]
    assert "not in the cited words" in items[1].flag           # model said 15, words say 14
    assert items[2].flag.startswith("No source words")          # invented item caught
    assert client.calls[0]["output_config"]["format"]["type"] == "json_schema"


def test_claude_unclear_flag_blanks_tooth():
    text = "Tooth 2, no, 3 needs a crown."
    out = '{"items": [{"procedure": "crown", "tooth": 3, "quote": "Tooth 2, no, 3 needs a crown", "unclear": true, "reason": "corrected"}]}'
    [c] = ClaudeExtractor(client=FakeClient(out)).extract(text).items
    assert c.tooth is None and "unclear" in c.flag


def test_claude_failures_become_errors_not_items():
    for client in (FakeClient("not json"), FakeClient("{}", stop="refusal"), FakeClient(error=TimeoutError())):
        r = ClaudeExtractor(client=client).extract("Crown on 3.")
        assert r.items == [] and r.error


def test_failed_extraction_needs_dentist_and_cannot_confirm_empty(svc, hygienist, dentist):
    import pytest
    from app.plans import Blocked
    pid = svc.submit_dictation(hygienist, "P001", "V1", "Crown on 3.", ClaudeExtractor(client=FakeClient("bad")))
    assert svc.plan(pid)["status"] == "Needs dentist attention"
    with pytest.raises(Blocked):
        svc.confirm(dentist, pid)   # an empty plan must not pass as "no treatment"
