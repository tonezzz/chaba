"""Live-figure grounding guard — card
ada-grounding-gap-degraded-web-search-invented-gold-price.

Session evidence (idc03 journal + transcript 2026-12-20-b3c1d4258b):
ada_market_quote kind=gold died ok:false, the degraded duckduckgo
web_search fallback returned a NUMBERLESS snippet dump, and Ada still
spoke GTA buy 43,400 / sell 43,500 THB — figures present in no tool
result, ~26% off the real fixing.

Two layers under test:

- web_search() contract: degraded / duckduckgo-provider results carry
  grounding='unverified_fallback' + speech_rule inside the payload.
- provider guard: _figure_grounding_problems flags narration figures
  no tool result carried — but ONLY on turns armed by a degraded,
  failed, or untrusted-provider live-data result — and the boundary
  re-voice forces an out-loud correction (same channel as the
  phantom-claim gate).
"""

import unittest
from unittest.mock import AsyncMock, MagicMock

from google.genai import types

from backend.realtime_provider import (
    GeminiLiveProvider, _figure_grounding_problems, _figure_tokens,
    _figure_guard_armed)
from backend.tool_runner import ToolRunner


DEGRADED_RESULT = {
    "ok": True,
    "answer": ("GTA gold bar fixing headlines — association "
               "announcements and dealer roundups, no figures in this "
               "snippet dump"),
    "sources": [
        {"title": "ราคาทองคำล่าสุด สมาคมค้าทองคำ",
         "uri": "https://www.goldtraders.or.th/"},
        {"title": "ทองคำแท่ง ราคาวันนี้",
         "uri": "https://www.goldtraders.or.th/update"},
    ],
    "provider": "duckduckgo",
    "provider_used": "duckduckgo",
    "degraded": ("live search degraded — grounded gemini search failed "
                 "(ClientError); this answer is the free duckduckgo "
                 "fallback — briefly tell the user live search is "
                 "degraded."),
    "fallback_error": "ClientError: grounded search failed",
    "quota_exhausted": False,
    "grounding": "unverified_fallback",
    "speech_rule": ("UNVERIFIED FALLBACK RESULT — not verified live "
                    "data. Do NOT state specific numbers, prices, or "
                    "amounts as fact"),
    "note": "outside-source answer — save-back standard",
}

INCIDENT_CLAIM = (
    "รับซื้อที่บาทละประมาณ 43,400 บาท และขายออกที่บาทละประมาณ "
    "43,500 บาท ตามประกาศสมาคมค้าทองคำค่ะ")


def _results(*pairs):
    return [(n, r) for n, r in pairs]


class FigureTokenTests(unittest.TestCase):
    def test_incident_figures_extracted(self):
        self.assertEqual(
            _figure_tokens(INCIDENT_CLAIM), {"43400", "43500"})

    def test_thai_digits_normalize(self):
        self.assertEqual(_figure_tokens("บาทละ ๔๓,๔๐๐ บาท"),
                         {"43400"})

    def test_times_dates_years_masked(self):
        for text in ("เจอกันตอน 18:30 นะคะ", "วันนี้ 2026-12-21",
                     "วันศุกร์ที่ 21/12/2026", "ปี 2026 แล้วค่ะ",
                     "about 5pm tomorrow", "เจอกัน 10 โมงเช้า",
                     "ตี 3 ทุ่มแล้ว", "see you at 10am"):
            self.assertEqual(_figure_tokens(text), set(), text)

    def test_k_suffix_shorthand_skipped(self):
        self.assertEqual(_figure_tokens("ทอง 24K หรือ 18K ค่ะ"), set())

    def test_small_numbers_and_decimals(self):
        self.assertEqual(_figure_tokens("อัตราแลกเปลี่ยน 36 บาท"),
                         {"36"})
        self.assertEqual(_figure_tokens("อุณหภูมิ 9.5 องศา"),
                         {"9.5"})
        self.assertEqual(_figure_tokens("ความชื้น 5%"), {"5"})
        # bare single digits are counts/ordinals, not data figures
        self.assertEqual(_figure_tokens("มี 3 เรื่องที่อยากถาม"),
                         set())

    def test_decimal_trailing_zeros_canonical(self):
        self.assertEqual(_figure_tokens("43.50 บาท"), {"43.5"})
        self.assertEqual(_figure_tokens("43,400.00 บาท"), {"43400"})


class FigureGuardArmTests(unittest.TestCase):
    def test_degraded_web_search_arms(self):
        self.assertTrue(_figure_guard_armed(
            _results(("web_search", DEGRADED_RESULT))))

    def test_failed_market_quote_arms(self):
        self.assertTrue(_figure_guard_armed(
            _results(("ada_market_quote",
                      {"ok": False, "error": "None"}))))

    def test_duckduckgo_provider_arms_without_degraded_flag(self):
        res = {"ok": True, "provider_used": "duckduckgo",
               "answer": "top result", "sources": []}
        self.assertTrue(_figure_guard_armed(
            _results(("web_search", res))))

    def test_clean_grounded_result_does_not_arm(self):
        res = {"ok": True, "provider_used": "gemini",
               "answer": "gold is 59,100 baht", "sources": []}
        self.assertFalse(_figure_guard_armed(
            _results(("web_search", res))))

    def test_ok_market_quote_does_not_arm(self):
        res = {"ok": True, "kind": "gold", "buy": 59100, "sell": 59300}
        self.assertFalse(_figure_guard_armed(
            _results(("ada_market_quote", res))))

    def test_unrelated_tool_failure_does_not_arm(self):
        self.assertFalse(_figure_guard_armed(
            _results(("control_entity",
                      {"ok": False, "error": "denied"}))))


class FigureGroundingProblemTests(unittest.TestCase):
    def test_invented_figures_flagged_on_degraded_turn(self):
        problems = _figure_grounding_problems(
            INCIDENT_CLAIM, _results(("web_search", DEGRADED_RESULT)),
            user_text="ราคาทองวันนี้เท่าไหร่")
        self.assertEqual(len(problems), 2)
        self.assertIn("43400", problems[0] + problems[1])
        self.assertIn("43500", problems[0] + problems[1])

    def test_figures_present_in_result_pass(self):
        res = dict(DEGRADED_RESULT)
        res["answer"] = "GTA gold bar buy 43,400 sell 43,500 THB"
        self.assertEqual(_figure_grounding_problems(
            INCIDENT_CLAIM, _results(("web_search", res))), [])

    def test_figures_the_user_stated_pass(self):
        self.assertEqual(_figure_grounding_problems(
            "ค่ะ ประมาณ 43,400 บาทเหรอคะ",
            _results(("web_search", DEGRADED_RESULT)),
            user_text="ทองตอนนี้ 43,400 บาทใช่ไหม"), [])

    def test_unarmed_turn_never_flags(self):
        # Clean grounded result + same invented-looking claim: the guard
        # only polices degraded/failed/untrusted data turns.
        res = {"ok": True, "provider_used": "gemini",
               "answer": "news", "sources": []}
        self.assertEqual(_figure_grounding_problems(
            INCIDENT_CLAIM, _results(("web_search", res))), [])
        self.assertEqual(_figure_grounding_problems(
            INCIDENT_CLAIM, _results()), [])

    def test_instructive_fields_are_not_evidence(self):
        # The degraded/speech_rule/note text carries digits of its own
        # ('429', '26%') — our admonitions must not ground a claim.
        res = dict(DEGRADED_RESULT)
        res["degraded"] += " upstream 429 after 3 retries"
        res["speech_rule"] += " figures like 99,999 are banned"
        problems = _figure_grounding_problems(
            "ราคาทอง 99,999 บาทค่ะ",
            _results(("web_search", res)))
        self.assertEqual(len(problems), 1)
        self.assertIn("99999", problems[0])

    def test_data_fields_stay_evidence(self):
        res = {"ok": False, "error": "trade-api down",
               "last_good": {"buy": 59100, "sell": 59300}}
        self.assertEqual(_figure_grounding_problems(
            "ราคาล่าสุด 59,100 บาทค่ะ",
            _results(("ada_market_quote", res))), [])


class WebSearchContractTests(unittest.IsolatedAsyncioTestCase):
    """The REAL web_search() wrapper over stubbed upstreams — the
    degraded path must attach grounding + speech_rule, the grounded
    path must not."""

    def _runner(self):
        runner = ToolRunner(AsyncMock(), instance_id="test")
        return runner

    async def test_degraded_fallback_carries_unverified_contract(self):
        runner = self._runner()

        async def _gemini_fail(query):
            raise RuntimeError("ClientError: grounded search failed")

        async def _ddg_ok(query):
            return {"answer": "snippet dump, no figures",
                    "sources": [{"title": "GTA", "uri": "https://x"}],
                    "provider": "duckduckgo"}

        runner._web_search_gemini = _gemini_fail
        runner._web_search_ddg = _ddg_ok
        out = await runner.web_search("unique-q-degraded-contract-1")
        self.assertTrue(out.get("degraded"))
        self.assertEqual(out.get("provider_used"), "duckduckgo")
        self.assertEqual(out.get("grounding"), "unverified_fallback")
        self.assertIn("UNVERIFIED FALLBACK RESULT", out["speech_rule"])
        self.assertIn("could not be retrieved or verified",
                      out["speech_rule"])

    async def test_explicit_duckduckgo_carries_contract(self):
        runner = self._runner()

        async def _ddg_ok(query):
            return {"answer": "snippet", "sources": [],
                    "provider": "duckduckgo"}

        runner._web_search_ddg = _ddg_ok
        out = await runner.web_search(
            "unique-q-ddg-contract-2", provider="duckduckgo")
        self.assertNotIn("degraded", out)
        self.assertEqual(out.get("grounding"), "unverified_fallback")
        self.assertIn("speech_rule", out)

    async def test_grounded_gemini_has_no_unverified_contract(self):
        runner = self._runner()

        async def _gemini_ok(query):
            return {"answer": "gold fix 59,100/59,300",
                    "sources": [{"title": "GTA", "uri": "https://x"}],
                    "provider": "gemini", "model": "gemini-test"}

        runner._web_search_gemini = _gemini_ok
        out = await runner.web_search("unique-q-grounded-3")
        self.assertNotIn("degraded", out)
        self.assertEqual(out.get("provider_used"), "gemini")
        self.assertNotIn("grounding", out)
        self.assertNotIn("speech_rule", out)


class FigureTurnSession:
    """A web_search-shaped call (faked through the runner) then a turn
    narrating invented figures — send_client_content captures the
    forced re-voice, mirroring PhantomSendTurnSession."""

    def __init__(self, provider, tool, result, claim):
        self.provider = provider
        self.tool = tool
        self.result = result
        self.claim = claim
        self.responses = []
        self.contents = []
        self._sent_call = False

    async def receive(self):
        if self.tool is not None:
            yield types.LiveServerMessage(
                tool_call=types.LiveServerToolCall(function_calls=[
                    types.FunctionCall(
                        id="ws-1", name=self.tool,
                        args={"query": "ราคาทองวันนี้"})]))
            yield types.LiveServerMessage(
                server_content=types.LiveServerContent(
                    turn_complete=True))
        yield types.LiveServerMessage(
            server_content=types.LiveServerContent(
                output_transcription=types.Transcription(
                    text=self.claim),
                turn_complete=True))
        self.provider._closed = True

    async def send_tool_response(self, *, function_responses):
        self.responses.extend(function_responses)

    async def send_client_content(self, **kwargs):
        self.contents.append(kwargs)


class FigureRevoiceTests(unittest.IsolatedAsyncioTestCase):
    """End-to-end through provider.events(): a degraded data result +
    figure-bearing narration must emit ungrounded_figures and force the
    out-loud correction."""

    async def _run(self, tool, result, claim):
        runner = MagicMock()
        runner.execute = AsyncMock(return_value=result)
        provider = GeminiLiveProvider(tool_runner=runner)
        session = FigureTurnSession(provider, tool, result, claim)
        provider._session = session
        provider._emit_ops_event = MagicMock()
        async for _ in provider.events():
            pass
        return session, [c.args[0] for c in
                         provider._emit_ops_event.call_args_list]

    async def test_degraded_search_invented_figures_revoces(self):
        session, ops = await self._run(
            "web_search", DEGRADED_RESULT, INCIDENT_CLAIM)
        self.assertEqual(len(session.contents), 1)
        nudge = session.contents[0]["turns"].parts[0].text
        self.assertIn("Grounding correction", nudge)
        self.assertIn("could not be", nudge)
        self.assertIn("ungrounded_figures", ops)
        self.assertIn("ungrounded_figures_revoice", ops)

    async def test_degraded_search_grounded_figures_silent(self):
        res = dict(DEGRADED_RESULT)
        res["answer"] = "GTA gold bar buy 43,400 sell 43,500 THB"
        session, ops = await self._run(
            "web_search", res, INCIDENT_CLAIM)
        self.assertEqual(session.contents, [])
        self.assertNotIn("ungrounded_figures", ops)

    async def test_failed_quote_invented_price_revoces(self):
        session, ops = await self._run(
            "ada_market_quote",
            {"ok": False, "error": "trade-api down"},
            "ราคาทองตอนนี้ 43,400 บาทค่ะ")
        self.assertEqual(len(session.contents), 1)
        self.assertIn("ungrounded_figures_revoice", ops)

    async def test_clean_search_figures_silent(self):
        res = {"ok": True, "provider_used": "gemini",
               "answer": "gold fix 59,100/59,300",
               "sources": [{"title": "GTA", "uri": "https://x"}]}
        session, ops = await self._run(
            "web_search", res,
            "ราคาทองตอนนี้ 59,100 บาทค่ะ")
        self.assertEqual(session.contents, [])
        self.assertNotIn("ungrounded_figures", ops)

    async def test_correction_turn_cannot_rearm(self):
        # reclaim shape: a second figure claim on the boundary after the
        # correction must not send another nudge (_in_revoice stands down).
        runner = MagicMock()
        runner.execute = AsyncMock(return_value=DEGRADED_RESULT)
        provider = GeminiLiveProvider(tool_runner=runner)

        class ReclaimSession(FigureTurnSession):
            async def receive(self):
                yield types.LiveServerMessage(
                    tool_call=types.LiveServerToolCall(function_calls=[
                        types.FunctionCall(
                            id="ws-1", name="web_search",
                            args={"query": "q"})]))
                yield types.LiveServerMessage(
                    server_content=types.LiveServerContent(
                        turn_complete=True))
                for _ in range(2):
                    yield types.LiveServerMessage(
                        server_content=types.LiveServerContent(
                            output_transcription=types.Transcription(
                                text=INCIDENT_CLAIM),
                            turn_complete=True))
                self.provider._closed = True

        session = ReclaimSession(provider, "web_search",
                                 DEGRADED_RESULT, INCIDENT_CLAIM)
        provider._session = session
        provider._emit_ops_event = MagicMock()
        async for _ in provider.events():
            pass
        self.assertEqual(len(session.contents), 1)


if __name__ == "__main__":
    unittest.main()
