import { paint } from "./art.js";
import { $, escape as esc, icon, copyBtn, markdown, modelTag, codeBlock, fa, bytes } from "./view.js";
const dialog = $("#dialog"),
  body = $("#modal-body"),
  question = $("#question"),
  timeline = $("#timeline");
const state = {
  profile: {},
  models: [],
  chats: [],
  files: [],
  attached: [],
  chat: null,
  model: "",
  controller: null,
  pull: null,
};
const mobile = matchMedia("(max-width:760px)");
// Drafts belong to this tab only. A null key is the unsent new conversation.
const drafts = new Map();
let navigation = 0;
let toastTimer;
let page = "";
const defaults = { temperature: 0.65, max_tokens: 768 };
let prefs = { ...defaults };
try {
  const saved = JSON.parse(localStorage.getItem("prefs"));
  if (saved && Number.isFinite(saved.temperature) && Number.isInteger(saved.max_tokens)) {
    prefs = { temperature: saved.temperature, max_tokens: saved.max_tokens };
  }
} catch {}
const prompts = {
  idea: "مزایا، هزینه و ریسک هر گزینه رو مقایسه کن.",
  code: "این کد رو بررسی کن. اگر خطایی پیدا کردی، با یک ورودی نمونه نشون بده.",
  summary: "نکته‌های اصلی متن رو در سه بند کوتاه بنویس.",
  translate: "این متن رو با حفظ لحن و نام‌های خاص به انگلیسی ترجمه کن.",
};
function toast(message) {
  if (dialog.open) {
    let note = $("#dialog-error");
    if (!note) {
      note = document.createElement("div");
      note.id = "dialog-error";
      note.className = "notice error";
      note.setAttribute("role", "alert");
      body.prepend(note);
    }
    note.textContent = message;
    dialog.scrollTop = 0;
    return;
  }
  clearTimeout(toastTimer);
  $("#toast").textContent = message;
  $("#toast").hidden = false;
  toastTimer = setTimeout(() => ($("#toast").hidden = true), 4100);
}
function modal(title, content, id = "") {
  page = id;
  $("#modal-title").textContent = title;
  body.innerHTML = content;
  $("#toast").hidden = true;
  if (!dialog.open) dialog.showModal();
  dialog.scrollTop = 0;
}
function close() {
  page = "";
  dialog.close();
  body.replaceChildren();
}
dialog.addEventListener("cancel", (e) => {
  e.preventDefault();
  close();
});
dialog.addEventListener("click", (e) => {
  if (e.target === dialog) {
    const b = dialog.getBoundingClientRect();
    if (e.clientX < b.left || e.clientX > b.right || e.clientY < b.top || e.clientY > b.bottom) close();
  }
});
function button(action, title, id = "", kind = "secondary") {
  return (
    '<button class="' +
    kind +
    '" data-action="' +
    action +
    '" data-id="' +
    esc(id) +
    '">' +
    title +
    "</button>"
  );
}
function tool(action, name, title, id) {
  return (
    '<button class="icon" data-action="' +
    action +
    '" title="' +
    title +
    '" aria-label="' +
    title +
    '" data-id="' +
    esc(id) +
    '">' +
    icon(name) +
    "</button>"
  );
}
function confirmAction(title, text, label, callback) {
  modal(
    title,
    "<p>" +
      esc(text) +
      '</p><div class="inline"><button class="danger" id="confirm">' +
      label +
      "</button>" +
      button("close", "انصراف") +
      "</div>",
  );
  $("#confirm").onclick = () => run(callback);
}
async function run(fn) {
  try {
    await fn();
  } catch (err) {
    if (err.name !== "AbortError") toast(err.message || "مشکلی پیش آمد. دوباره تلاش کن.");
  }
}
async function api(path, method = "GET", payload, onData, signal) {
  const headers = { "X-Mamad": "1" };
  if (payload && !(payload instanceof FormData)) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(payload);
  }
  let response;
  try {
    response = await fetch("/api/" + path, { method, headers, body: payload, signal, cache: "no-store" });
  } catch (err) {
    if (err.name === "AbortError") throw err;
    throw Error("ارتباط با سرور برقرار نشد.");
  }
  if (!response.ok) {
    const info = await response.json().catch(() => ({}));
    throw Error(info.detail || "درخواست انجام نشد. دوباره تلاش کن.");
  }
  if (!onData) return response.json();
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let pending = "";
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) return;
      pending += value;
      const lines = pending.split("\n");
      pending = lines.pop();
      for (const line of lines) {
        if (!line.startsWith("data:")) continue;
        const data = line.slice(5).trim();
        if (data === "[DONE]") return;
        const event = JSON.parse(data);
        if (event.error) throw Error(event.error);
        onData(event);
      }
    }
  } finally {
    await reader.cancel().catch(() => {});
  }
}
function toggle() {
  $(".shell").classList.toggle(mobile.matches ? "open" : "collapsed");
}
function hidePanel() {
  $(".shell").classList.remove("open");
}
mobile.onchange = () => {
  $(".shell").classList.remove("collapsed", "open");
};
function drawHistory() {
  const list = state.chats.filter((c) =>
    c.title.toLowerCase().includes($("#search").value.trim().toLowerCase()),
  );
  $("#history").innerHTML =
    list
      .map(
        (c) =>
          '<div class="row ' +
          (c.id === state.chat ? "current" : "") +
          '">' +
          button("thread", icon("chat") + '<span dir="auto">' + esc(c.title) + "</span>", c.id, "thread") +
          tool("edit", "more", "ویرایش گفتگو", c.id) +
          "</div>",
      )
      .join("") ||
    '<div class="empty">' + (state.chats.length ? "گفتگویی پیدا نشد." : "هنوز گفتگویی نداری.") + "</div>";
}
async function history() {
  state.chats = await api("chats");
  drawHistory();
}
function locked() {
  if (!state.controller) return false;
  toast("ابتدا تولید پاسخ رو متوقف کن.");
  return true;
}
function resize() {
  question.style.height = "auto";
  question.style.height = Math.min(innerHeight * 0.22, question.scrollHeight) + "px";
}
function switchConversation(id) {
  if (question.value || state.attached.length) {
    drafts.set(state.chat, { text: question.value, files: [...state.attached] });
  } else drafts.delete(state.chat);
  state.chat = id;
  const saved = drafts.get(id);
  question.value = saved?.text || "";
  state.attached = (saved?.files || []).filter((file) => state.files.some((f) => f.id === file.id));
  drawFiles();
  resize();
}
function fresh() {
  if (locked()) return;
  if (state.chat === null && (question.value || state.attached.length)) {
    if (!confirm("متن و پیوست‌های پیش‌نویس فعلی پاک بشن؟")) return;
    question.value = "";
    state.attached = [];
  }
  navigation++;
  hidePanel();
  close();
  $("#chat").className = "fresh";
  $("#messages").replaceChildren();
  switchConversation(null);
  drawHistory();
  question.focus();
}
function renderSources(refs) {
  return refs
    .map(
      (r, i) =>
        "<details><summary>" +
        fa(i + 1) +
        " · <bdi>" +
        esc(r.name) +
        "</bdi>" +
        (r.name.toLowerCase().endsWith(".pdf") ? " · صفحهٔ " + fa(r.page) : "") +
        '</summary><p dir="auto">' +
        esc(r.excerpt) +
        "</p></details>",
    )
    .join("");
}
function message(role, text = "", id = state.model, refs = [], live = false) {
  const el = document.createElement("article");
  el.className = "turn " + role;
  if (role === "user") {
    el.dir = "auto";
    el.textContent = text;
  } else {
    el.innerHTML =
      '<div class="author"><img src="/assets/mark.svg" alt=""><bdi>Mamad AI</bdi></div><div class="answer" dir="auto"></div><div class="refs"></div><div class="tools">' +
      copyBtn() +
      "<bdi>" +
      esc(id) +
      "</bdi></div>";
    if (live) {
      el.querySelector(".answer").classList.add("live");
      el.querySelector(".tools").hidden = true;
    } else finish(el, text, refs);
  }
  $("#messages").append(el);
  return el;
}
function finish(el, text, refs = [], info = "") {
  const answer = el.querySelector(".answer");
  answer.classList.remove("live");
  answer.innerHTML = markdown(text);
  el.querySelector(".refs").innerHTML = renderSources(refs);
  const tools = el.querySelector(".tools");
  tools.hidden = false;
  if (info) tools.append(document.createTextNode(" · " + info));
  el.source = text;
}
async function thread(id) {
  if (locked()) return;
  const ticket = ++navigation;
  const chat = await api("chats/" + id);
  if (ticket !== navigation || locked()) return;
  hidePanel();
  close();
  $("#messages").replaceChildren();
  $("#chat").className = "";
  switchConversation(id);
  if (state.models.some((m) => m.id === chat.model)) select(chat.model);
  for (const m of chat.messages) message(m.role, m.content, m.model, m.sources);
  drawHistory();
  resize();
  timeline.scrollTop = timeline.scrollHeight;
}
function edit(id) {
  const c = state.chats.find((x) => x.id === id);
  modal(
    "ویرایش گفتگو",
    '<form id="rename"><input aria-label="عنوان گفتگو" required maxlength="80" value="' +
      esc(c.title) +
      '"><button class="primary">ذخیرهٔ عنوان</button></form><br>' +
      button("delete-chat", "حذف گفتگو", id, "link"),
  );
  $("#rename").onsubmit = (e) => {
    e.preventDefault();
    run(async () => {
      await api("chats/" + id, "PATCH", { label: $("#rename input").value });
      close();
      await history();
    });
  };
}
function select(id) {
  state.model = id;
  $("#model-name").innerHTML = modelTag(id);
  $("#picker").hidden = true;
  $(".selector").setAttribute("aria-expanded", "false");
  if (id) localStorage.setItem("model", id);
}
function pick() {
  const picker = $("#picker");
  picker.innerHTML =
    state.models
      .map((m) => button("select", modelTag(m.id) + (m.id === state.model ? icon("check") : ""), m.id, ""))
      .join("") + button("models", icon("grid") + "مدیریت مدل‌ها", "", "");
  picker.hidden = !picker.hidden;
  $(".selector").setAttribute("aria-expanded", String(!picker.hidden));
}
async function refresh() {
  const data = await api("models");
  Object.assign(state, data);
  $("#dot").classList.toggle("online", data.online);
  $("#status").textContent = data.online ? "اتصال محلی" : "موتور آفلاین";
  $(".connection").title = data.engine + " · " + $("#status").textContent;
  const preferred = state.model || localStorage.getItem("model");
  select(data.models.find((m) => m.id === preferred)?.id || data.models[0]?.id || "");
}
function drawModels() {
  const installed = state.models
    .map(
      (m) =>
        '<div class="item"><div class="info">' +
        modelTag(m.id) +
        (m.size ? '<small dir="ltr">' + bytes(m.size) + "</small>" : "") +
        "</div>" +
        (m.id === state.model ? '<span class="badge">فعال</span>' : button("use", "انتخاب", m.id)) +
        "</div>",
    )
    .join("");
  let text =
    '<div class="label"><span>موتور محلی · ' +
    esc(state.engine) +
    "</span>" +
    button("models", "بررسی اتصال", "", "link") +
    "</div>";
  if (!state.online) {
    text +=
      '<div class="notice">موتور محلی در دسترس نیست. ' +
      (state.engine === "ollama"
        ? "برنامهٔ Ollama رو باز کن یا این دستور رو در ترمینال اجرا کن."
        : "وضعیت llama-server رو بررسی کن.") +
      "</div>";
    if (state.engine === "ollama") text += codeBlock("ollama serve", "Terminal");
  } else text += installed || "<p>هنوز مدلی نصب نشده. برای شروع یک مدل دریافت کن.</p>";
  if (state.can_pull) {
    text += "<h3>دریافت مدل</h3><p>دانلود به اینترنت و فضای ذخیره‌سازی نیاز داره. حجم‌ها تقریبی‌اند.</p>";
    text += state.catalog
      .filter((m) => !state.models.some((v) => v.id === m.name))
      .map(
        (m) =>
          '<div class="item"><div class="info">' +
          modelTag(m.name) +
          "<small>" +
          esc(m.about) +
          " · <bdi>" +
          esc(m.size) +
          "</bdi></small></div>" +
          (state.pull?.id === m.name
            ? button("cancel-pull", "توقف")
            : state.pull || !state.online
              ? ""
              : button("pull", icon("download") + "دریافت", m.name)) +
          "</div>",
      )
      .join("");
    if (state.pull) text += '<progress id="progress"></progress>';
  } else if (state.engine === "llama.cpp") {
    text +=
      "<p>در حالت llama.cpp مدل از فایل GGUF روی سرور بارگذاری می‌شه. برای مدیریت دانلودها، برنامه رو در حالت Ollama اجرا کن.</p>";
  } else text += "<p>دریافت مدل از داخل پنل غیرفعاله.</p>";
  modal("مدل‌ها", text, "models");
}
async function models() {
  await refresh();
  drawModels();
}
async function pull(id) {
  if (state.pull) return;
  const ctrl = new AbortController();
  state.pull = { ctrl, id };
  drawModels();
  let done = false;
  try {
    await api(
      "models/pull",
      "POST",
      { label: id },
      (e) => {
        if (e.done) done = true;
        if ($("#progress") && e.total) $("#progress").value = e.completed / e.total;
      },
      ctrl.signal,
    );
    if (!done) throw Error("دانلود ناتمام موند.");
  } finally {
    state.pull = null;
    await refresh();
    if (done && state.models.some((m) => m.id === id)) select(id);
    if (page === "models") drawModels();
  }
}
function busy(value) {
  const btn = $("#send");
  btn.classList.toggle("busy", value);
  btn.innerHTML = icon(value ? "stop" : "up");
  btn.title = value ? "توقف پاسخ" : "ارسال پیام";
  btn.setAttribute("aria-label", btn.title);
  question.readOnly = value;
}
async function send() {
  if (state.controller) {
    state.controller.abort();
    return;
  }
  const input = question.value.trim();
  if (!input) {
    question.focus();
    return;
  }
  if (!state.model) {
    await models();
    return;
  }
  const model = state.model;
  navigation++;
  state.controller = new AbortController();
  busy(true);
  const data = {
    ...prefs,
    message: input,
    model,
    chat_id: state.chat,
    file_ids: state.attached.map((f) => f.id),
  };
  $("#chat").className = "";
  question.value = "";
  resize();
  const prompt = message("user", input);
  const el = message("assistant", "", model, [], true),
    answer = el.querySelector(".answer");
  let output = "",
    result = null;
  timeline.scrollTop = timeline.scrollHeight;
  try {
    await api(
      "chat",
      "POST",
      data,
      (e) => {
        if (e.id) result = e;
        if (!e.text) return;
        const near = timeline.scrollTop + timeline.clientHeight >= timeline.scrollHeight - 95;
        output += e.text;
        answer.textContent = output;
        if (near) timeline.scrollTop = timeline.scrollHeight;
      },
      state.controller.signal,
    );
    if (!result) throw Error("پاسخ کامل دریافت نشد.");
    drafts.delete(state.chat);
    state.chat = result.id;
    finish(el, output, result.sources, result.finish === "length" ? "سقف توکن" : "");
    if (timeline.scrollTop + timeline.clientHeight >= timeline.scrollHeight - 220)
      timeline.scrollTop = timeline.scrollHeight;
  } catch (err) {
    if (output) finish(el, output, [], "ناتمام، ذخیره نشد");
    else {
      el.remove();
      prompt.remove();
      if (!$("#messages").children.length) $("#chat").className = "fresh";
    }
    question.value = input;
    resize();
    throw err;
  } finally {
    state.controller = null;
    busy(false);
    await history();
  }
}

function drawFiles() {
  const count = state.attached.length;
  $("#welcome-title").textContent = count
    ? count === 1
      ? "سؤال از فایل پیوست"
      : "مقایسهٔ " + fa(count) + " فایل"
    : "گفت‌وگو با مدل محلی";
  question.placeholder = count ? "از متن فایل‌های انتخاب‌شده بپرس…" : "سؤالت رو بنویس یا یک فایل پیوست کن…";
  $('[data-prompt="summary"] span').textContent = count ? "خلاصهٔ پیوست‌ها" : "خلاصهٔ متن";
  $("#attached").innerHTML = state.attached
    .map((f) =>
      button(
        "detach",
        icon("file") + '<span class="truncate" dir="auto">' + esc(f.name) + "</span>" + icon("close"),
        f.id,
        "",
      ),
    )
    .join("");
}
function fileList() {
  body.innerHTML =
    '<p>تا ۳ فایل برای چت انتخاب کن. حداکثر حجم هر فایل ۵ مگابایت و سقف PDF متنی ۱۲۰ صفحه است.</p><input hidden type="file" id="file" accept=".txt,.md,.pdf"><div class="inline">' +
    button("browse", icon("plus") + "افزودن فایل", "", "primary") +
    '<small dir="ltr">PDF · TXT · MD</small></div>' +
    (state.files
      .map(
        (f) =>
          '<div class="item"><input type="checkbox" aria-label="انتخاب فایل" id="f-' +
          f.id +
          '" data-file="' +
          f.id +
          '" ' +
          (state.attached.some((a) => a.id === f.id) ? "checked" : "") +
          '><label class="info" for="f-' +
          f.id +
          '"><bdi>' +
          esc(f.name) +
          "</bdi><small><bdi>" +
          bytes(f.size) +
          "</bdi></small></label>" +
          tool("delete-file", "delete", "حذف فایل", f.id) +
          "</div>",
      )
      .join("") || '<div class="empty">هنوز فایلی اضافه نکردی.</div>') +
    "<p>مدل برای هر پیام حداکثر سه بخش مرتبط از متن رو می‌بینه.</p>" +
    button("close", "بازگشت به گفتگو", "", "primary");
  $("#file").onchange = async (e) => {
    const file = e.target.files[0];
    if (!file) return;
    if (file.size > 5 * 1024 * 1024) {
      toast("حجم فایل بیشتر از ۵ مگابایته.");
      return;
    }
    $("#dialog-error")?.remove();
    const form = new FormData();
    form.append("file", file);
    const btn = $('[data-action="browse"]');
    btn.disabled = true;
    btn.textContent = "در حال پردازش…";
    await run(async () => {
      const result = await api("files", "POST", form);
      if (state.attached.length < 3) state.attached.push(result);
      drawFiles();
      state.files.unshift(result);
    });
    if (page === "files") {
      const err = $("#dialog-error")?.textContent;
      fileList();
      if (err) toast(err);
    }
  };
  body.querySelectorAll("[data-file]").forEach(
    (box) =>
      (box.onchange = () => {
        const id = box.dataset.file;
        if (box.checked && state.attached.length === 3) {
          box.checked = false;
          toast("فقط ۳ فایل رو می‌تونی هم‌زمان انتخاب کنی.");
          return;
        }
        if (box.checked) state.attached.push(state.files.find((f) => f.id === id));
        else state.attached = state.attached.filter((f) => f.id !== id);
        drawFiles();
      }),
  );
}
async function files() {
  if (locked()) return;
  state.files = await api("files");
  state.attached = state.attached.filter((a) => state.files.some((f) => a.id === f.id));
  drawFiles();
  modal("فایل‌های من", "", "files");
  fileList();
}
async function keys() {
  const list = await api("keys");
  const code =
    "from openai import OpenAI\nimport os\n\nclient = OpenAI(\n    base_url=" +
    JSON.stringify(location.origin + "/v1") +
    ',\n    api_key=os.environ["MAMAD_KEY"],\n)\nreply = client.chat.completions.create(\n    model=' +
    JSON.stringify(state.model || "qwen2.5:0.5b") +
    ',\n    messages=[{"role":"user", "content":"سلام!"}],\n)\nprint(reply.choices[0].message.content)';
  modal(
    "کلیدهای API",
    '<p>برای استفاده از مدل‌های نصب‌شده در برنامه‌های خودت، یک کلید شخصی بساز. اون رو در اختیار دیگران قرار نده.</p><form class="inline" id="issue"><input placeholder="نام کلید" required maxlength="80" aria-label="نام کلید"><button class="primary">ساخت کلید</button></form>' +
      list
        .map(
          (k) =>
            '<div class="item"><div class="info"><bdi>' +
            esc(k.label) +
            '</bdi><small dir="ltr">' +
            esc(k.prefix) +
            "…</small></div>" +
            button("revoke", "لغو کلید", k.id) +
            "</div>",
        )
        .join("") +
      "<h3>اتصال از پایتون</h3><p>بستهٔ openai رو نصب کن و متغیر محیطی MAMAD_KEY رو با کلیدی که ساختی تنظیم کن. این نمونه برای اجرای محلیه.</p>" +
      codeBlock(code, "Python"),
    "keys",
  );
  $("#issue").onsubmit = (e) => {
    e.preventDefault();
    run(async () => {
      const data = await api("keys", "POST", { label: $("#issue input").value });
      modal(
        "کلید جدید",
        "<p>این کلید فقط یک‌بار نمایش داده می‌شه. قبل از بستن، اون رو در جای امنی ذخیره کن.</p>" +
          codeBlock(data.key, "Mamad AI") +
          button("keys", "انجام شد", "", "primary"),
      );
    });
  };
}
async function usage() {
  const { days, limit, recent } = await api("usage");
  const sum = (f) => days.reduce((a, b) => a + b[f], 0);
  const max = Math.max(1, ...days.map((d) => d.requests));
  const status = { ok: "کامل", failed: "خطا", stopped: "متوقف", running: "در حال اجرا" };
  const labels = { requests: "درخواست", input: "توکن ورودی", output: "توکن خروجی" };
  modal(
    "آمار مصرف",
    "<p>هفت روز گذشته بر اساس زمان UTC" +
      (days.some((d) => d.estimated) ? " · بخشی از تعداد توکن‌ها تخمینیه" : "") +
      '</p><div class="counters">' +
      Object.entries(labels)
        .map(([k, label]) => "<div><small>" + label + "</small><b>" + fa(sum(k)) + "</b></div>")
        .join("") +
      '</div><h3>درخواست‌های روزانه</h3><div class="week" dir="ltr">' +
      days
        .map(
          (d) =>
            "<div>" +
            fa(d.requests) +
            '<i style="height:' +
            (3 + (d.requests * 70) / max) +
            'px"></i><small>' +
            new Date(d.day).toLocaleDateString("fa-IR", {
              day: "numeric",
              month: "numeric",
              timeZone: "UTC",
            }) +
            "</small></div>",
        )
        .join("") +
      "</div><p>سقف روزانه · " +
      (limit ? fa(limit) : "بدون محدودیت") +
      "</p><h3>فعالیت‌های اخیر</h3>" +
      (recent
        .map(
          (r) =>
            '<div class="item"><div class="info"><bdi>' +
            esc(r.model) +
            "</bdi><small>" +
            (r.source === "chat" ? "چت" : "API") +
            " · " +
            new Date(r.created * 1000).toLocaleString("fa-IR") +
            "</small></div><small>" +
            fa(r.generated) +
            ' توکن</small><span class="badge">' +
            status[r.status] +
            "</span></div>",
        )
        .join("") || '<div class="empty">درخواستی ثبت نشده.</div>'),
  );
}
function settings() {
  modal(
    "تنظیمات پاسخ",
    '<form id="prefs"><label>میزان خلاقیت · <output>' +
      prefs.temperature +
      '</output></label><input aria-label="خلاقیت" type="range" min="0" max="2" step=".05" value="' +
      prefs.temperature +
      '"><small>مقدار کمتر برای پاسخ‌های دقیق‌تر و قابل‌پیش‌بینی‌تر مناسبه.</small><label>حداکثر توکن پاسخ<input type="number" dir="ltr" min="1" max="4096" required value="' +
      prefs.max_tokens +
      '"></label><button class="primary">ذخیرهٔ تنظیمات</button></form><br>' +
      button("defaults", "بازنشانی تنظیمات", "", "link"),
  );
  $("#prefs input").oninput = (e) => ($("#prefs output").textContent = e.target.value);
  $("#prefs").onsubmit = (e) => {
    e.preventDefault();
    prefs = {
      temperature: Number($("#prefs input").value),
      max_tokens: Number($('#prefs input[type="number"]').value),
    };
    localStorage.setItem("prefs", JSON.stringify(prefs));
    close();
  };
}
function account(mode = "register") {
  if (locked()) return;
  if (state.profile.name) {
    modal(
      "حساب محلی",
      "<p>با نام <bdi>" +
        esc(state.profile.name) +
        "</bdi> وارد شدی. داده‌ها روی همین سرور ذخیره می‌شن.</p>" +
        button("logout", "خروج از حساب", "", "danger"),
    );
    return;
  }
  const login = mode === "login";
  modal(
    login ? "ورود به حساب" : "ساخت حساب محلی",
    "<p>" +
      (login
        ? "ورود به حساب دیگه، دسترسی به داده‌های مهمان فعلی رو از این مرورگر قطع می‌کنه. برای حفظشون اول حساب بساز."
        : "با ساخت حساب، گفتگوها و فایل‌های مهمان به همین نام ثبت می‌شن. نشست مهمان ۳۰ روزه است. پاک کردن کوکی، دسترسی مهمان رو از بین می‌بره.") +
      '</p><form id="auth"><label>نام کاربری<input dir="ltr" name="name" autocomplete="username" required pattern="[a-zA-Z0-9._\\-]{3,32}" placeholder="mamad"></label><small>۳ تا ۳۲ حرف انگلیسی، عدد، نقطه، خط تیره یا زیرخط</small><label>رمز عبور<input dir="ltr" name="password" type="password" required minlength="8" maxlength="128" autocomplete="' +
      (login ? "current-password" : "new-password") +
      '"></label><small>حداقل ۸ نویسه</small><button class="primary">' +
      (login ? "ورود" : "ساخت حساب") +
      "</button></form><br>" +
      button(
        login ? "account" : "login",
        login ? "ساخت حساب جدید" : "قبلاً حساب ساختی؟ وارد شو.",
        "",
        "link",
      ),
  );
  $("#auth").onsubmit = (e) => {
    e.preventDefault();
    const values = Object.fromEntries(new FormData(e.target));
    run(async () => {
      await api(mode, "POST", values);
      location.reload();
    });
  };
}
async function copy(el) {
  const value = el.closest(".code")?.querySelector("code").textContent ?? el.closest(".turn")?.source;
  if (!value) return;
  try {
    await navigator.clipboard.writeText(value);
  } catch {
    const area = document.createElement("textarea");
    area.value = value;
    (dialog.open ? body : document.body).append(area);
    area.select();
    const ok = document.execCommand("copy");
    area.remove();
    if (!ok) throw Error("کپی خودکار ممکن نشد.");
  }
  el.innerHTML = icon("check");
  setTimeout(() => (el.innerHTML = icon("copy")), 1400);
}
const actions = {
  toggle,
  new: fresh,
  edit,
  thread,
  account: () => account(),
  login: () => account("login"),
  logout: async () => {
    await api("logout", "POST");
    location.reload();
  },
  files,
  attach: files,
  browse: () => $("#file").click(),
  detach: (id) => {
    if (locked()) return;
    state.attached = state.attached.filter((f) => f.id !== id);
    drawFiles();
  },
  models,
  pick,
  select,
  use: (id) => {
    select(id);
    close();
  },
  pull,
  "cancel-pull": () => state.pull?.ctrl.abort(),
  close,
  settings,
  keys,
  usage,
  copy: (_, el) => copy(el),
  search: () => {
    const el = $("#search");
    el.hidden = !el.hidden;
    el.value = "";
    drawHistory();
    if (!el.hidden) el.focus();
  },
  defaults: () => {
    prefs = { ...defaults };
    localStorage.removeItem("prefs");
    settings();
  },
  "delete-chat": (id) => {
    if (locked()) return;
    confirmAction("حذف گفتگو", "پیام‌ها و منابع ذخیره‌شدهٔ این گفتگو حذف می‌شن.", "حذف", async () => {
      await api("chats/" + id, "DELETE");
      close();
      if (id === state.chat) fresh();
      drafts.delete(id);
      await history();
    });
  },
  "delete-file": (id) =>
    confirmAction(
      "حذف فایل",
      "بخش‌هایی که قبلاً در پاسخ‌ها ذخیره شدن تا زمان حذف گفتگو باقی می‌مونن.",
      "حذف",
      async () => {
        await api("files/" + id, "DELETE");
        await files();
      },
    ),
  revoke: (id) =>
    confirmAction(
      "لغو کلید",
      "برنامه‌هایی که از این کلید استفاده می‌کنن دسترسی‌شون رو از دست می‌دن.",
      "لغو کلید",
      async () => {
        await api("keys/" + id, "DELETE");
        await keys();
      },
    ),
};
document.addEventListener("click", (e) => {
  const el = e.target.closest("[data-action],[data-prompt]");
  if (!e.target.closest(".selector")) {
    $("#picker").hidden = true;
    $(".selector").setAttribute("aria-expanded", "false");
  }
  if (!el) return;
  if (el.dataset.prompt) {
    const key = el.dataset.prompt;
    const prefix =
      key === "summary" && state.attached.length
        ? "هر فایل پیوست رو جداگانه خلاصه کن و کنار هر نکته شمارهٔ منبع رو بنویس."
        : prompts[key];
    const text = question.value;
    if (!text.startsWith(prefix)) {
      const next = prefix + "\n\n" + text;
      if (next.length > question.maxLength) return toast("برای افزودن راهنما، پیام رو کمی کوتاه‌تر کن.");
      question.value = next;
    }
    resize();
    question.focus();
    return;
  }
  const fn = actions[el.dataset.action];
  if (fn) run(() => fn(el.dataset.id, el));
});
question.oninput = resize;
$("#search").oninput = drawHistory;
question.onkeydown = (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing && !state.controller && !mobile.matches) {
    e.preventDefault();
    run(send);
  }
};
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !dialog.open) {
    $("#picker").hidden = true;
    hidePanel();
  }
});
$("#composer").onsubmit = (e) => {
  e.preventDefault();
  run(send);
};
document.querySelectorAll("[data-icon]").forEach((el) => {
  el.innerHTML = icon(el.dataset.icon);
  if (el.title) el.setAttribute("aria-label", el.title);
});
paint($("#ribbon"));
run(async () => {
  state.profile = await api("session", "POST");
  if (state.profile.name) {
    $("#name").textContent = state.profile.name;
    $("#account-hint").textContent = "حساب محلی";
  }
  await Promise.all([history(), refresh()]);
});
