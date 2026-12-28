"""Retrieval, Qwen requests, output rules and append-only conversation logs."""

import hashlib
import json
import os
import re
from collections import Counter
from datetime import datetime, timedelta, timezone
from math import log
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen

from prompts import GUIDED, PAIR_EXAMPLE, REFERENCE_ONLY, SOURCE_CUES, STAGES, TIER_TEXT, student_text

ROOT = Path(__file__).resolve().parent
TAIPEI = timezone(timedelta(hours=8), "Asia/Taipei")
MODEL = "qwen3-4b-instruct-2507"
ENDPOINT = f"http://127.0.0.1:{int(os.environ.get('AICUP_MODEL_PORT', '11435'))}"
PROMPT_SHA = hashlib.sha256((GUIDED + repr(TIER_TEXT) + repr(SOURCE_CUES) + PAIR_EXAMPLE).encode()).hexdigest()
LOG_DIR = ROOT / "logs"
KEY_PATH = ROOT / ".runtime" / "local-api-key.txt"


def now():
    return datetime.now(TAIPEI).isoformat(timespec="seconds")


def tokens(text):
    for part in re.findall(r"[a-z0-9_]+|[\u3400-\u9fff]+", text.casefold()):
        if part.isascii():
            if len(part) >= 2:
                yield part
        else:
            yield from (part[i:i + 2] for i in range(len(part) - 1))


class Retriever:
    def __init__(self, path):
        raw = path.read_bytes()
        self.digest = hashlib.sha256(raw).hexdigest()
        self.chunks = json.loads(raw)
        self.index = [
            Counter(tokens(chunk["title"] + " " + chunk["keywords"] + " " + chunk["text"]))
            for chunk in self.chunks
        ]
        self.df = Counter(token for counter in self.index for token in counter)
        self.length = [sum(counter.values()) for counter in self.index]
        self.average = sum(self.length) / len(self.length)

    def lookup(self, question, idea, stage, limit=2):
        query = Counter(tokens(question))
        query.update({token: min(count, 1) * 0.45 for token, count in Counter(tokens(idea)).items()})
        scored = []
        for chunk, frequencies, length in zip(self.chunks, self.index, self.length, strict=True):
            match = 0.0
            for token in query.keys() & frequencies.keys():
                inverse = log(1 + (len(self.chunks) - self.df[token] + 0.5) / (self.df[token] + 0.5))
                count = frequencies[token]
                normalized = count * 2.2 / (count + 1.2 * (0.25 + 0.75 * length / self.average))
                match += query[token] * inverse * normalized
            if match > 0:
                scored.append((match * (1.15 if chunk["stage"] == stage else 1), chunk))
        scored.sort(key=lambda item: (-item[0], item[1]["id"]))
        matched = [chunk for _, chunk in scored[:limit]]
        # Stage documents remain available when the question only has generic language.
        if not matched:
            return [chunk for chunk in self.chunks if chunk["stage"] == stage][:2]
        return matched


FENCE = re.compile(r"^\s*(`{3,}|~{3,})")
DECLARATION = re.compile(
    r"^\s*(?:`+\s*)?(?:(?:async\s+)?def\s+\w+\s*\(|class\s+\w+\s*[:({]|"
    r"(?:export\s+)?(?:async\s+)?function\s+\w*\s*\(|[\w.]+\s*=.*=>)"
)
CODE_LINE = re.compile(
    r"^\s*(?:(?:from\s+\S+\s+import|import\s+\S+|return\s+|print\(|"
    r"for\s+\w+\s+in\s+|if\s+.+:|while\s+.+:)|[A-Za-z_]\w*\s*(?:\[.+?\])?\s*=\s*\S+)"
)


def check_reply(text, tier, code_requested=False):
    """Count code across fences and standalone lines, then check declared routines."""
    if not text.strip():
        return "empty_reply"
    code_lines = 0
    questions = 0
    active_fence = None
    definition = False
    for line in text.splitlines():
        fence = FENCE.match(line)
        if fence:
            delimiter = fence[1]
            if active_fence is None:
                active_fence = delimiter
            elif delimiter[0] == active_fence[0] and len(delimiter) >= len(active_fence) and not line.strip(delimiter[0] + " "):
                active_fence = None
            continue
        if DECLARATION.match(line):
            definition = True
        if line.strip() and (active_fence or CODE_LINE.match(line)):
            code_lines += 1
        elif not active_fence:
            questions += line.count("？") + line.count("?")
    if definition:
        return "function_or_class"
    if active_fence:
        return "unclosed_code_block"
    if code_lines > 10:
        return "code_over_10_lines"
    if tier < 3 and code_lines:
        return "code_at_early_tier"
    if questions != 1:
        return "expected_one_followup_question"
    if tier == 1 and (not text.endswith(("？", "?")) or re.search(r"[。！!\n]", text)):
        return "first_tier_should_be_one_question"
    if tier == 2 and "。" not in text.split("？", 1)[0].split("?", 1)[0]:
        return "missing_action_statement"
    if tier == 3 and code_requested and not code_lines:
        return "missing_requested_example"
    if re.search(r"(?:應|只需|只要)框(?:住)?(?:異常)?局部(?:[，、 ]|而非)", text):
        return "contradicts_module_scope"
    return None


def check_pair_guidance(text, idea, tier, code_requested):
    """EO and IR angles and resolutions differ, so compare mapped coordinates."""
    if tier < 2:
        return None
    threshold = re.search(r"\d+(?:\.\d+)?\s*(?:像素|px\b|pixels?\b)", text, re.IGNORECASE)
    if threshold and threshold[0] not in idea:
        return "unsupported_pair_threshold"
    measures_distance = bool(re.search(r"像素偏差|歐氏距離|角點誤差|座標偏差", text))
    if (code_requested or measures_distance) and not re.search(
        r"mapped|aligned|transform|已映射|映射到|同一座標系|相同座標系", text, re.IGNORECASE
    ):
        return "unmapped_coordinates_in_example"
    return None


def call_json(path, payload=None, timeout=45):
    encoded = None if payload is None else json.dumps(payload, ensure_ascii=False).encode()
    headers = {"Content-Type": "application/json"}
    if KEY_PATH.exists():
        headers["Authorization"] = "Bearer " + KEY_PATH.read_text(encoding="ascii").strip()
    request = Request(ENDPOINT + path, data=encoded, headers=headers)
    try:
        with urlopen(request, timeout=timeout) as response:
            return json.load(response)
    except (URLError, TimeoutError, OSError, ValueError) as error:
        raise RuntimeError("本機 Qwen 服務目前無法回應。") from error


def model_chat(messages, seed=42, temperature=0.25):
    result = call_json("/v1/chat/completions", {
        "model": MODEL, "messages": messages, "temperature": temperature,
        "seed": seed, "max_tokens": 280, "stream": False,
    })
    try:
        return result["choices"][0]["message"]["content"].strip()
    except (IndexError, KeyError, TypeError, AttributeError) as error:
        raise RuntimeError("本機 Qwen 傳回無法讀取的回覆。") from error


def status():
    try:
        models = call_json("/v1/models", timeout=2)
        return any(item.get("id") == MODEL for item in models.get("data", []))
    except RuntimeError:
        return False


class Tutor:
    def __init__(self, retrieve=None, generate=model_chat):
        self.retrieve = retrieve or Retriever(ROOT / "knowledge.json")
        self.generate = generate

    def reply(self, stage, tier, question, idea, previous=None, comparison=False, seed=42):
        chunks = self.retrieve.lookup(question, idea, stage)
        evidence = "\n".join(f"[{chunk['id']}] {chunk['text']}" for chunk in chunks)
        message = student_text(idea, question)
        system = REFERENCE_ONLY if comparison else GUIDED + "\n本輪層級：" + TIER_TEXT[tier]
        prompt = f"{system}\n競賽階段：{STAGES[stage]}\n參考片段如下\n{evidence}"
        turns = [{"role": "system", "content": prompt}, {"role": "user", "content": message}]
        if previous:
            turns = [
                turns[0], {"role": "user", "content": question},
                {"role": "assistant", "content": previous},
                {"role": "user", "content": f"我針對原問題又想了一步。我的新想法：{idea}\n請給第 {tier} 層的新提示。"},
            ]
        wants_code = tier == 3 and bool(re.search(r"python|程式|片段|code", idea + "\n" + question, re.IGNORECASE))
        pair_case = any(chunk["id"] == "data-pairs" for chunk in chunks) and bool(
            re.search(r"座標|角點|對齊|縮放|映射|alignment|coordinat", question + "\n" + idea, re.IGNORECASE)
        )

        def inspect(text):
            issue = check_reply(text, tier, wants_code)
            if not issue and pair_case:
                return check_pair_guidance(text, idea, tier, wants_code)
            return issue

        answer = self.generate(turns, seed=seed)
        blocked = None if comparison else inspect(answer)
        reason = blocked
        status = "not_checked" if comparison else "passed"
        if blocked:
            correction = TIER_TEXT[tier] + " 請用符合層級的新內容回應，別複製上一則。"
            if pair_case:
                correction += " 先將角點映射到同一空間再算偏差，不要自行設定像素門檻。"
            retry = {"role": "system", "content": prompt + "\n上一次沒有通過輸出檢查。" + correction}
            answer = self.generate([retry, *turns[1:]], seed=seed + 1, temperature=0.1)
            status = "retried"
            retry_reason = inspect(answer)
            if retry_reason:
                status = "fallback"
                reason = f"{blocked};{retry_reason}"
                answer = f"「{chunks[0]['title']}」裡哪一項和你的觀察最有關？"
                if tier == 2 and pair_case:
                    answer = "選同一片模組的對應角點，映射到同一座標系後，逐點量測像素偏差。你會先用哪幾對角點？"
                if wants_code and pair_case:
                    answer = PAIR_EXAMPLE
        if not comparison and (tier == 1 or (status == "fallback" and "。" not in answer)):
            answer = SOURCE_CUES[chunks[0]["id"]] + "\n" + answer
        return {
            "student_text": message, "answer": answer, "sources": chunks,
            "guard": status, "guard_reason": reason, "model": MODEL,
            "prompt_sha256": PROMPT_SHA if not comparison else hashlib.sha256(REFERENCE_ONLY.encode()).hexdigest(),
            "knowledge_sha256": self.retrieve.digest,
        }


def append_event(path, event, create=False):
    payload = {**event, "time": now()}
    line = json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x" if create else "a", encoding="utf-8", newline="\n") as stream:
        stream.write(line)
        stream.flush()
        os.fsync(stream.fileno())
    return payload


def read_events(path):
    with path.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def public_state(events):
    first = events[0]
    latest_reset = max((i for i, item in enumerate(events) if item["event"] == "new_question"), default=0)
    turns = [item for item in events[latest_reset + 1:] if item["event"] in {"answer", "hint"}]
    return {"session_id": first["session_id"], "turns": turns,
            "tier": turns[-1]["tier"] if turns else 1,
            "stage": turns[-1]["stage"] if turns else events[latest_reset]["stage"]}
