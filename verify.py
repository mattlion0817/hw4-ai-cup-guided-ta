"""Verify the output check and exercise the real three-tier service."""

import argparse
import json
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from tutor import ROOT, Tutor, check_pair_guidance, check_reply


def test_output_rules():
    lines = ["score = 0"] * 11
    candidates = {
        "over_ten_lines": "```python\n" + "\n".join(lines) + "\n```\n你會檢查哪裡？",
        "whole_function": "```python\ndef score(a):\n    return a\n```\n你會檢查哪裡？",
        "whole_class": "```python\nclass Case:\n    pass\n```\n你會檢查哪裡？",
    }
    expected = ["code_over_10_lines", "function_or_class", "function_or_class"]
    assert [check_reply(text, 3) for text in candidates.values()] == expected
    assert check_reply("```python\nx = 2\n```\n你會檢查哪裡？", 3) is None
    assert check_reply("```python\nx = 2\n```\n你會檢查哪裡？", 1) == "code_at_early_tier"
    assert check_reply("你查什麼？還有呢？", 1) == "expected_one_followup_question"
    assert check_reply("先看序列。你會查什麼？", 1) == "first_tier_should_be_one_question"
    assert check_reply("你會查什麼？", 2) == "missing_action_statement"
    assert check_reply("你會查什麼？", 3, code_requested=True) == "missing_requested_example"
    assert check_pair_guidance("距離超過 5 像素要怎麼處理？", "", 2, False) == "unsupported_pair_threshold"
    assert check_pair_guidance("abs(eo_x - ir_x)", "", 3, True) == "unmapped_coordinates_in_example"
    calls = []

    def controlled_model(messages, **kwargs):
        calls.append(messages)
        return candidates["over_ten_lines"] if len(calls) == 1 else "你會先比對哪兩份拍攝群組？"

    result = Tutor(generate=controlled_model).reply(
        "data", 1, "如何切分 train_groups.csv 的群組？", "我發現影格很像。")
    assert len(calls) == 2
    assert result["guard"] == "retried" and result["guard_reason"] == "code_over_10_lines"
    assert "score = 0" not in result["answer"]
    return {
        "cases": dict(zip(candidates, expected, strict=True)),
        "retry_calls": len(calls), "retry_answer": result["answer"],
        "type": "controlled model injected only for deterministic output-rule verification",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--session", help="Continue an existing browser demo session after its first two hints")
    parser.add_argument("--out", type=Path, default=ROOT / "evidence")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    check = test_output_rules()

    def request(endpoint, value=None):
        encoded = None if value is None else json.dumps(value, ensure_ascii=False).encode()
        req = Request("http://127.0.0.1:8765/api" + endpoint, data=encoded,
                      headers={"Content-Type": "application/json"})
        with urlopen(req, timeout=65) as response:
            if endpoint.endswith("/log"):
                return response.read()
            return json.load(response)

    if args.session:
        state = request("/sessions/" + args.session)
        assert state["tier"] == 2 and len(state["turns"]) == 2
    else:
        state = request("/sessions", {"stage": "data"})
        session = "/sessions/" + state["session_id"]
        try:
            request(session + "/ask", {"stage": "data", "question": "如何對齊？", "idea": ""})
        except HTTPError as error:
            assert error.code == 422
        else:
            raise AssertionError("The server did not require the student's initial idea.")
        state = request(session + "/ask", {
            "stage": "data",
            "idea": "EO 和 IR 同名，但兩種影像大小不同。",
            "question": "我可以直接複製 EO 多邊形座標給 IR 嗎？",
        })
        assert state["tier"] == 1
        state = request(session + "/hint", {"idea": "我會先找一組有標註的資料比較角點。"})
    session = "/sessions/" + state["session_id"]
    assert state["tier"] == 2 and state["stage"] == "data"
    state = request(session + "/hint", {"idea": "我已經找到對應角點，想用很短的 Python 片段檢查座標偏差。"})
    assert [x["tier"] for x in state["turns"]] == [1, 2, 3]
    assert all(x["stage"] == "data" and x["sources"] and x["time"].endswith("+08:00") for x in state["turns"])
    assert "。" in state["turns"][1]["answer"]
    assert "```" in state["turns"][2]["answer"]
    assert check_pair_guidance(state["turns"][2]["answer"], state["turns"][2]["idea"], 3, True) is None
    try:
        request(session + "/hint", {"idea": "要求第四層。"})
    except HTTPError as error:
        assert error.code == 409
    else:
        raise AssertionError("The server allowed a fourth hint tier.")
    restored = request(session)
    assert restored == state
    trace = request(session + "/log")
    reset = request(session + "/new", {"stage": "submission"})
    assert reset["tier"] == 1 and reset["stage"] == "submission" and not reset["turns"]
    finished = request(session + "/log")
    assert finished.startswith(trace)
    (args.out / "demo_dialogue.jsonl").write_bytes(finished)
    (args.out / "verification.json").write_text(json.dumps({
        "guard": check, "browser_then_api": bool(args.session), "tier_sequence": [1, 2, 3],
        "fourth_tier_rejected": True, "new_question_tier": reset["tier"],
        "previous_log_survives_reset": True, "demo_session_id": state["session_id"],
        "reloaded_state_matches": True,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Qwen tiers 1 → 2 → 3 passed. Fourth tier blocked. New question reset and log preserved.")


if __name__ == "__main__":
    main()
