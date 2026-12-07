const page = document.documentElement;
const log = document.querySelector("#log");
const card = document.querySelector("#card");
const form = document.querySelector("#composer");
const message = document.querySelector("#message");
const send = document.querySelector("#send");
const languageButton = document.querySelector("#language");
const title = document.querySelector("#title");

let lang = localStorage.getItem("jobpilot-lang") || "he";
let catalog = {};
let threadId = null;
let waiting = false;

function applyLanguage() {
  page.lang = lang;
  page.dir = lang === "he" ? "rtl" : "ltr";
  title.textContent = text("ui.title");
  message.placeholder = text("ui.placeholder");
  send.textContent = text("ui.send");
  languageButton.textContent = text("ui.language");
  document.querySelector("#prompt-label").textContent = text("ui.placeholder");
}

function text(key) {
  return catalog[key] || key;
}

async function loadCatalog() {
  const response = await fetch(`/api/messages/${lang}`);
  catalog = await response.json();
  applyLanguage();
}

languageButton.addEventListener("click", async () => {
  lang = lang === "he" ? "en" : "he";
  localStorage.setItem("jobpilot-lang", lang);
  await loadCatalog();
});

function addBubble(role, content) {
  const item = document.createElement("li");
  item.className = `bubble ${role}`;
  item.dir = role === "user" ? "auto" : page.dir;
  item.textContent = content;
  log.append(item);
  item.scrollIntoView({ block: "nearest" });
  return item;
}

function addStep(label) {
  const item = document.createElement("li");
  item.className = "step";
  item.textContent = label;
  log.append(item);
}

function showCard(data) {
  card.hidden = false;
  card.innerHTML = "";
  const heading = document.createElement("h2");
  heading.textContent = data.question || text("approval.title");
  card.append(heading);
  (data.actions || []).forEach((action) => {
    const row = document.createElement("p");
    row.textContent = action.preview || action.tool || "";
    const args = document.createElement("code");
    args.className = "ltr";
    args.dir = "ltr";
    args.textContent = JSON.stringify(action.args || {});
    row.append(" ");
    row.append(args);
    card.append(row);
  });
  (data.jobs || []).forEach((job) => {
    const row = document.createElement("p");
    row.textContent = `${job.title || ""} — ${job.company || ""}`;
    const id = document.createElement("code");
    id.className = "ltr";
    id.dir = "ltr";
    id.textContent = job.job_id || "";
    row.append(" ");
    row.append(id);
    card.append(row);
  });
  const actions = document.createElement("div");
  actions.className = "actions";
  const allowed = data.allowed_decisions || [];
  allowed.forEach((kind, index) => {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = labelFor(kind);
    if (index > 0) button.className = "secondary";
    button.addEventListener("click", () => choose(kind, data));
    actions.append(button);
  });
  card.append(actions);
  const first = actions.querySelector("button");
  if (first) first.focus();
}

function labelFor(kind) {
  if (kind === "approve" || kind === "select") return text("approval.approve");
  if (kind === "reject" || kind === "cancel") return text("approval.reject");
  if (kind === "edit") return text("ui.edit");
  if (kind === "answer") return text("ui.send");
  return kind;
}

function hideCard() {
  card.hidden = true;
  card.innerHTML = "";
  message.focus();
}

async function choose(kind, data) {
  const decision = { type: kind };
  if (kind === "select" && data.jobs && data.jobs[0]) decision.job_id = data.jobs[0].job_id;
  if (kind === "answer") decision.value = message.value.trim();
  if (kind === "edit") {
    const subject = window.prompt(text("ui.edit"), "");
    if (!subject) return;
    decision.args = { subject, body: subject + " — edited draft" };
  }
  hideCard();
  await post(`/api/threads/${threadId}/resume`, { decision });
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const content = message.value.trim();
  if (!content || waiting) return;
  message.value = "";
  addBubble("user", content);
  const body = { message: content, lang };
  if (threadId) body.thread_id = threadId;
  await post("/api/chat", body);
});

async function post(url, body) {
  waiting = true;
  send.disabled = true;
  try {
    const response = await fetch(url, {
      method: "POST",
      headers: {
        "content-type": "application/json",
        accept: "text/event-stream",
        "accept-language": lang,
      },
      body: JSON.stringify(body),
    });
    if (!response.ok) {
      const problem = await response.json();
      addBubble("assistant", problem.message || text("error.internal"));
      return;
    }
    await readStream(response);
  } finally {
    waiting = false;
    send.disabled = false;
  }
}

async function readStream(response) {
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let answer = null;
  while (true) {
    const chunk = await reader.read();
    if (chunk.done) break;
    buffer += decoder.decode(chunk.value, { stream: true });
    const blocks = buffer.split("\n\n");
    buffer = blocks.pop() || "";
    blocks.forEach((block) => {
      const parsed = parseEvent(block);
      if (!parsed) return;
      if (parsed.event === "start" && parsed.data.thread_id) threadId = parsed.data.thread_id;
      if (parsed.event === "step") addStep(parsed.data.label || parsed.data.node);
      if (parsed.event === "token") answer = parsed.data.text;
      if (parsed.event === "interrupt") showCard(parsed.data);
      if (parsed.event === "done") answer = parsed.data.answer || answer;
      if (parsed.event === "error") addBubble("assistant", parsed.data.message || text("error.internal"));
    });
  }
  if (answer) addBubble("assistant", answer);
}

function parseEvent(block) {
  const fields = {};
  block.split("\n").forEach((line) => {
    if (!line || line.startsWith(":")) return;
    const mark = line.indexOf(": ");
    if (mark === -1) return;
    fields[line.slice(0, mark)] = line.slice(mark + 2);
  });
  if (!fields.data) return null;
  return { event: fields.event || "message", data: JSON.parse(fields.data) };
}

loadCatalog();
