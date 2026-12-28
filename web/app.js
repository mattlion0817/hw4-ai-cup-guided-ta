"use strict";

const byId = (id) => document.getElementById(id);
const fields = Object.fromEntries([
  "model-status", "stage", "new-question", "messages", "composer", "idea", "question",
  "question-field", "notice", "send", "more", "tier-list", "sources", "download",
].map((id) => [id, byId(id)]));
const sessionKey = "aicup-guided-ta-session";
const tierNames = ["方向", "具體提示", "短範例"];

let state;
let busy = false;
let modelReady = false;

async function api(endpoint, data) {
  const options = data === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data),
  };
  const response = await fetch("/api" + endpoint, options);
  const body = await response.json();
  if (!response.ok) {
    throw new Error(typeof body.detail === "string" ? body.detail : "請檢查想法和問題欄位。");
  }
  return body;
}

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text) node.textContent = text;
  return node;
}

function formatAnswer(node, answer) {
  const blocks = answer.split(/(?:^```[^\n]*\n|^```\s*$)/m);
  blocks.forEach((text, index) => {
    if (text.trim()) node.append(element(index % 2 ? "pre" : "p", text.trim()));
  });
}

function render() {
  const turns = state?.turns ?? [];
  const last = turns.at(-1);
  const tier = state?.tier ?? 1;
  fields.messages.replaceChildren();
  for (const entry of turns) {
    const student = element("article", "", "message student");
    student.append(element("small", entry.tier === 1 ? "我的提問" : "我補充的想法"),
      element("p", entry.tier === 1 ? entry.student_text : entry.idea));
    const assistant = element("article", "", "message assistant");
    assistant.append(element("small", "助教 · " + tierNames[entry.tier - 1]));
    formatAnswer(assistant, entry.answer);
    fields.messages.append(student, assistant);
  }
  fields.messages.scrollTop = fields.messages.scrollHeight;
  for (const step of fields["tier-list"].children) {
    if (Number(step.dataset.tier) === tier) step.setAttribute("aria-current", "step");
    else step.removeAttribute("aria-current");
  }
  fields.stage.disabled = busy || Boolean(last);
  fields["new-question"].disabled = busy || !state;
  fields["question-field"].hidden = Boolean(last);
  fields.question.required = !last;
  fields.question.disabled = busy || Boolean(last);
  fields.idea.disabled = busy || tier === 3;
  fields.idea.required = tier < 3;
  fields.send.hidden = Boolean(last);
  fields.more.hidden = !last;
  fields.more.disabled = busy || !modelReady || tier === 3;
  fields.send.disabled = busy || !modelReady || !state;
  fields.sources.replaceChildren();
  if (last) {
    for (const source of last.sources) {
      const reference = element("details");
      reference.append(element("summary", source.title), element("p", source.text));
      if (source.url) {
        const link = element("a", source.source);
        link.href = source.url;
        link.target = "_blank";
        link.rel = "noopener";
        reference.append(link);
      } else {
        reference.append(element("p", source.source));
      }
      fields.sources.append(reference);
    }
  } else {
    fields.sources.append(element("p", "開始提問後，這裡會列出檢索到的競賽資料。"));
  }
  fields.download.hidden = !state;
  if (state) fields.download.href = "/api/sessions/" + state.session_id + "/log";
}

async function run(action) {
  if (busy) return;
  busy = true;
  fields.notice.textContent = "處理中…";
  render();
  try {
    await action();
    fields.notice.textContent = state?.tier === 3 ? "已到第 3 層。可用「新問題」開始下一題。" : "";
  } catch (error) {
    fields.notice.textContent = error.message;
  } finally {
    busy = false;
    render();
  }
}

async function updateModel() {
  try {
    const model = await api("/status");
    modelReady = model.ready;
  } catch {
    modelReady = false;
  }
  fields["model-status"].dataset.ready = String(modelReady);
  fields["model-status"].textContent = modelReady ? "本機 Qwen3-4B 已連線" : "本機 Qwen 尚未連線";
  render();
}

fields.composer.addEventListener("submit", (event) => {
  event.preventDefault();
  run(async () => {
    const payload = { idea: fields.idea.value.trim() };
    const followUp = state.turns.length > 0;
    if (!followUp) {
      payload.stage = fields.stage.value;
      payload.question = fields.question.value.trim();
    }
    state = await api("/sessions/" + state.session_id + (followUp ? "/hint" : "/ask"), payload);
  });
});

fields["new-question"].addEventListener("click", () => {
  run(async () => {
    state = await api("/sessions/" + state.session_id + "/new", { stage: fields.stage.value });
    fields.idea.value = "";
    fields.question.value = "";
  });
});

async function init() {
  await run(async () => {
    const saved = localStorage.getItem(sessionKey);
    if (saved) {
      try {
        state = await api("/sessions/" + saved);
      } catch {
        localStorage.removeItem(sessionKey);
      }
    }
    if (!state) {
      state = await api("/sessions", { stage: "task" });
      localStorage.setItem(sessionKey, state.session_id);
    }
    fields.stage.value = state.stage;
    if (state.turns.length) fields.idea.value = state.turns.at(-1).idea;
  });
  await updateModel();
  setInterval(updateModel, 12000);
}

init();
