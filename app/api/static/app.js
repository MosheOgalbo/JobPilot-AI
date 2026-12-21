const page = document.documentElement;
const log = document.querySelector("#log");
const card = document.querySelector("#card");
const form = document.querySelector("#composer");
const message = document.querySelector("#message");
const send = document.querySelector("#send");
const languageButton = document.querySelector("#language");
const apiKeyInput = document.querySelector("#api-key");
const freshButton = document.querySelector("#fresh");
const memoryNote = document.querySelector("#memory");
const inboxNote = document.querySelector("#inbox");
const usageNote = document.querySelector("#usage");
const title = document.querySelector("#title");

let lang = localStorage.getItem("jobpilot-lang") || "he";
let userId = localStorage.getItem("jobpilot-user");
if (!userId) {
  userId = crypto.randomUUID();
  localStorage.setItem("jobpilot-user", userId);
}
let catalog = {};
let apiKey = sessionStorage.getItem("jobpilot-api-key") || "";
let threadId = localStorage.getItem("jobpilot-thread");
let waiting = false;
let pending = null;

function applyLanguage() {
  page.lang = lang;
  page.dir = lang === "he" ? "rtl" : "ltr";
  title.textContent = text("ui.title");
  message.placeholder = pending && pending.question ? pending.question : text("ui.placeholder");
  send.textContent = text("ui.send");
  languageButton.textContent = text("ui.language");
  freshButton.textContent = text("ui.new_chat");
  apiKeyInput.placeholder = text("ui.api_key");
  document.querySelector("#api-key-label").textContent = text("ui.api_key");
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
  await loadMemory();
});

freshButton.addEventListener("click", async () => {
  threadId = null;
  localStorage.removeItem("jobpilot-thread");
  log.innerHTML = "";
  hideCard();
  await loadMemory();
  message.focus();
});

function showMemory(items) {
  if (!items || !items.length) {
    memoryNote.hidden = true;
    memoryNote.textContent = "";
    return;
  }
  memoryNote.hidden = false;
  memoryNote.textContent = `${text("ui.memory")}: ${items.join(" · ")}`;
}

function userHeaders(extra) {
  const headers = Object.assign({ "x-jobpilot-user": userId }, extra || {});
  if (apiKey) headers["x-jobpilot-key"] = apiKey;
  return headers;
}

function showUsage(data) {
  if (!data) {
    usageNote.hidden = true;
    return;
  }
  usageNote.hidden = false;
  usageNote.textContent = text("ui.usage")
    .replace("{cost}", Number(data.cost_usd || 0).toFixed(4))
    .replace("{runs}", String(data.run_count || 0))
    .replace("{calls}", String(data.model_calls || 0));
}

async function loadMemory() {
  const response = await fetch("/api/memory", { headers: userHeaders() });
  if (!response.ok) return;
  const data = await response.json();
  showMemory(data.items || []);
  await loadInbox();
  await loadUsage();
}

async function loadInbox() {
  const response = await fetch("/api/inbox", { headers: userHeaders() });
  if (!response.ok || !inboxNote) return;
  const data = await response.json();
  const waiting = data.waiting || [];
  const stale = data.stale_applications || [];
  const proposals = data.proposals || [];
  if (!waiting.length && !stale.length && !proposals.length) {
    inboxNote.hidden = true;
    inboxNote.textContent = "";
    return;
  }
  inboxNote.hidden = false;
  const titles = waiting.map((item) => item.title || text("ui.chat_untitled"));
  const proposalTitles = proposals.map((item) => item.summary || `${item.company || ""} · ${item.title || ""}`.trim());
  const parts = [...titles, ...proposalTitles].filter(Boolean);
  inboxNote.textContent = `${text("ui.waiting")}: ${parts.join(" · ") || text("ui.waiting_empty")}`;
}

async function loadUsage() {
  const response = await fetch("/api/usage", { headers: userHeaders() });
  if (!response.ok) return;
  showUsage(await response.json());
}

async function restoreThread() {
  if (!threadId) return;
  const response = await fetch(`/api/threads/${threadId}`, { headers: userHeaders() });
  if (!response.ok) {
    localStorage.removeItem("jobpilot-thread");
    threadId = null;
    return;
  }
  const data = await response.json();
  (data.messages || []).forEach((item) => {
    addBubble(item.role === "user" ? "user" : "assistant", item.content);
  });
  if (data.pending) {
    if (data.pending.question) addBubble("assistant", data.pending.question);
    showCard(data.pending);
  }
  showMemory(data.user_memory || []);
}

function addBubble(role, content) {
  const item = document.createElement("li");
  item.className = `bubble ${role}`;
  item.dir = role === "user" ? "auto" : page.dir;
  if (role === "assistant") item.innerHTML = renderRich(content);
  else item.textContent = content;
  log.append(item);
  item.scrollIntoView({ block: "nearest" });
  return item;
}

function renderRich(content) {
  const escaped = String(content)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
  const linked = escaped.replace(
    /(https?:\/\/[^\s<]+)/g,
    '<a href="$1" target="_blank" rel="noopener noreferrer">$1</a>',
  );
  const bold = linked.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  return bold
    .split("\n")
    .map((line) => (line.startsWith("- ") ? `<div class="md-li">${line.slice(2)}</div>` : line))
    .join("<br>");
}

function addStep(label) {
  const item = document.createElement("li");
  item.className = "step";
  item.textContent = label;
  log.append(item);
}

function showCard(data) {
  pending = data;
  card.hidden = false;
  card.innerHTML = "";
  const heading = document.createElement("h2");
  heading.textContent = data.question || text("approval.title");
  if (data.question) message.placeholder = data.question;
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
    const score = Number.isFinite(job.score) ? ` (${job.score})` : "";
    row.textContent = `${job.title || ""} — ${job.company || ""}${score}`;
    const id = document.createElement("code");
    id.className = "ltr";
    id.dir = "ltr";
    id.textContent = job.job_id || "";
    row.append(" ");
    row.append(id);
    row.addEventListener("click", () => choose("select", { job }));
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
  if (kind === "answer") return text("ui.answer");
  return kind;
}

function hideCard() {
  pending = null;
  card.hidden = true;
  card.innerHTML = "";
  message.placeholder = text("ui.placeholder");
  message.focus();
}

async function answerQuestion() {
  const content = message.value.trim();
  if (waiting || !content || !threadId) {
    message.focus();
    return;
  }
  message.value = "";
  addBubble("user", content);
  hideCard();
  await post(`/api/threads/${threadId}/resume`, { decision: { type: "answer", value: content } });
}

async function choose(kind, data) {
  if (kind === "answer") {
    await answerQuestion();
    return;
  }
  const decision = { type: kind };
  if (kind === "select") {
    const picked = (data.job && data.job.job_id) || (data.jobs && data.jobs[0] && data.jobs[0].job_id);
    if (picked) decision.job_id = picked;
  }
  if (kind === "edit") {
    const subject = window.prompt(text("ui.edit"), "");
    if (!subject) return;
    decision.args = { subject, body: subject + " — edited draft" };
  }
  hideCard();
  await post(`/api/threads/${threadId}/resume`, { decision, user_id: userId });
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (pending && pending.type === "clarify") {
    await answerQuestion();
    return;
  }
  const content = message.value.trim();
  if (!content || waiting) return;
  message.value = "";
  addBubble("user", content);
  const body = { message: content, lang, user_id: userId };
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
        "x-jobpilot-user": userId,
        ...(apiKey ? { "x-jobpilot-key": apiKey } : {}),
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
      if (parsed.event === "start" && parsed.data.thread_id) {
        threadId = parsed.data.thread_id;
        localStorage.setItem("jobpilot-thread", threadId);
      }
      if (parsed.event === "step") addStep(parsed.data.label || parsed.data.node);
      if (parsed.event === "token") answer = parsed.data.text;
      if (parsed.event === "interrupt") {
        if (parsed.data.question) addBubble("assistant", parsed.data.question);
        showCard(parsed.data);
      }
      if (parsed.event === "done") {
        hideCard();
        answer = parsed.data.answer || answer;
      }
      if (parsed.event === "error") addBubble("assistant", parsed.data.message || text("error.internal"));
    });
  }
  if (answer) addBubble("assistant", answer);
  await loadMemory();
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

apiKeyInput.value = apiKey;
apiKeyInput.addEventListener("change", async () => {
  apiKey = apiKeyInput.value.trim();
  sessionStorage.setItem("jobpilot-api-key", apiKey);
  await loadMemory();
});

async function loadAccess() {
  const response = await fetch("/api/access");
  if (!response.ok) return;
  const data = await response.json();
  apiKeyInput.hidden = !data.required;
}

loadAccess().then(loadCatalog).then(restoreThread).then(loadMemory);
