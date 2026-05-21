const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => document.querySelectorAll(sel);

let cachedEmails = [];
let draftStore = new Map();
let pendingSend = null;

function showToast(msg, ms = 3000) {
  const el = $("#toast");
  el.textContent = msg;
  el.hidden = false;
  setTimeout(() => (el.hidden = true), ms);
}

function setLoading(btn, loading, label = "Loading…") {
  if (!btn) return;
  btn.disabled = loading;
  btn.dataset.originalText ??= btn.textContent;
  btn.textContent = loading ? label : btn.dataset.originalText;
}

async function api(path, options = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const d = data.detail;
    const msg =
      typeof d === "string" ? d : Array.isArray(d) ? d.map((x) => x.msg || x).join(", ") : res.statusText;
    throw new Error(msg || "Request failed");
  }
  return data;
}

function formatDate(iso) {
  if (!iso) return "";
  try {
    return new Date(iso).toLocaleString(undefined, {
      month: "short",
      day: "numeric",
      hour: "numeric",
      minute: "2-digit",
    });
  } catch {
    return iso;
  }
}

function formatEventTime(start, allDay) {
  if (allDay) return "All day";
  if (!start) return "";
  try {
    const d = new Date(start);
    if (Number.isNaN(d.getTime())) return start.slice(11, 16) || start;
    return d.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
  } catch {
    return start;
  }
}

function cleanSnippet(s) {
  return (s || "").replace(/[\u034f\u200c-\u200f]/g, " ").replace(/\s+/g, " ").trim();
}

function parseSender(raw) {
  const s = (raw || "").trim();
  const m = s.match(/^(.+?)\s*<([^>]+)>$/);
  if (m) return { name: m[1].replace(/^["']|["']$/g, "").trim(), email: m[2].trim() };
  if (s.includes("@")) return { name: s.split("@")[0], email: s };
  return { name: s || "Unknown", email: "" };
}

function senderInitial(name) {
  const ch = (name || "?").replace(/[^a-zA-Z0-9]/g, "").charAt(0);
  return (ch || "?").toUpperCase();
}

function previewText(body, snippet, maxLen = 160) {
  const text = cleanSnippet(body || snippet || "");
  if (!text) return "";
  if (text.length <= maxLen) return text;
  const cut = text.slice(0, maxLen);
  const lastSpace = cut.lastIndexOf(" ");
  return (lastSpace > 80 ? cut.slice(0, lastSpace) : cut).trim() + "…";
}

function formatBody(body, snippet) {
  const text = (body || snippet || "").trim();
  if (!text) return "";
  return cleanSnippet(text)
    .replace(/([.!?])\s+(?=[A-Z])/g, "$1\n\n")
    .slice(0, 4000);
}

function escapeHtml(str) {
  const d = document.createElement("div");
  d.textContent = str ?? "";
  return d.innerHTML;
}

/** Turn briefing text (plain or markdown) into styled HTML. */
function renderBriefing(raw) {
  const text = (raw || "").trim();
  if (!text) return "";

  const lines = text.replace(/\r\n/g, "\n").split("\n");
  const parts = [];
  let listOpen = false;

  const closeList = () => {
    if (listOpen) {
      parts.push("</ul>");
      listOpen = false;
    }
  };

  const openList = () => {
    if (!listOpen) {
      parts.push('<ul class="briefing-list">');
      listOpen = true;
    }
  };

  const inlineFormat = (s) => {
    let out = escapeHtml(s);
    out = out.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
    out = out.replace(/\*([^*]+)\*/g, "<em>$1</em>");
    return out;
  };

  const isBullet = (line) => /^[\s]*[-*•]\s+/.test(line);
  const bulletContent = (line) => line.replace(/^[\s]*[-*•]\s+/, "").trim();

  for (const line of lines) {
    const trimmed = line.trim();
    if (!trimmed) {
      closeList();
      continue;
    }

    if (/^[-]{3,}$/.test(trimmed) || trimmed === "---") {
      closeList();
      parts.push('<hr class="briefing-divider" />');
      continue;
    }

    const boldOnly = trimmed.match(/^\*\*([^*]+)\*\*$/);
    if (boldOnly) {
      closeList();
      const label = boldOnly[1].trim();
      if (/^good morning/i.test(label)) {
        parts.push(`<p class="briefing-greeting">${escapeHtml(label)}</p>`);
      } else {
        const isMain = /^(INBOX|NEWS)$/i.test(label);
        const clean = label.replace(/\s*\(\d+\)\s*$/i, "").trim();
        parts.push(
          `<h3 class="briefing-heading${isMain ? " briefing-heading--main" : ""}">${escapeHtml(clean)}</h3>`
        );
      }
      continue;
    }

    const heading = trimmed.replace(/^#+\s*/, "").replace(/\*\*/g, "").trim();

    if (/^(INBOX|NEWS|CALENDAR|IMPORTANT|ACTION NEEDED|PROMOTIONAL)/i.test(heading)) {
      closeList();
      const label = heading.replace(/\s*\(\d+\)\s*$/i, "").trim();
      const isMain = /^(INBOX|NEWS)$/i.test(label);
      parts.push(
        `<h3 class="briefing-heading${isMain ? " briefing-heading--main" : ""}">${escapeHtml(label)}</h3>`
      );
      continue;
    }

    if (isBullet(trimmed)) {
      openList();
      parts.push(`<li>${inlineFormat(bulletContent(trimmed))}</li>`);
      continue;
    }

    if (/^\*\*[^*]+\*\*\s*[-–—]\s*/.test(trimmed) || /^\*\*[^*]+:\*\*/.test(trimmed)) {
      openList();
      const cleaned = trimmed
        .replace(/^\*\*([^*]+)\*\*\s*[-–—:]\s*/, "$1 — ")
        .replace(/^\*\*([^*]+):\*\*\s*/, "$1 — ");
      parts.push(`<li>${inlineFormat(cleaned)}</li>`);
      continue;
    }

    closeList();
    parts.push(`<p class="briefing-line">${inlineFormat(trimmed)}</p>`);
  }

  closeList();
  return parts.join("");
}

function removeDraftCard(emailId) {
  draftStore.delete(emailId);
  const card = document.querySelector(`.draft-card[data-id="${CSS.escape(emailId)}"]`);
  if (card) {
    card.classList.add("draft-card--exit");
    setTimeout(() => card.remove(), 280);
  }
  const container = $("#draft-replies-list");
  if (container && !container.querySelector(".draft-card:not(.draft-card--sent)")) {
    const hasSent = container.querySelector(".draft-card--sent");
    if (!hasSent) {
      container.innerHTML = '<p class="empty">No pending replies.</p>';
    }
  }
}

function markDraftSent(emailId) {
  const card = document.querySelector(`.draft-card[data-id="${CSS.escape(emailId)}"]`);
  if (!card) return;
  card.classList.add("draft-card--sent");
  card.innerHTML = `
    <div class="sent-banner">
      <span class="sent-icon">✓</span>
      <div>
        <strong>Sent</strong>
        <p class="muted">${escapeHtml(draftStore.get(emailId)?.subject || "Reply delivered")}</p>
      </div>
      <button class="btn-ghost-sm btn-dismiss-sent" type="button">Close</button>
    </div>`;
  card.querySelector(".btn-dismiss-sent")?.addEventListener("click", () => removeDraftCard(emailId));
  draftStore.delete(emailId);
}

function buildDraftCard(d) {
  const email = cachedEmails.find((e) => e.id === d.email_id);
  const full = { ...d, original_body: email?.body || email?.snippet || "" };
  draftStore.set(d.email_id, full);

  const card = document.createElement("article");
  card.className = "draft-card";
  card.dataset.id = d.email_id;

  card.innerHTML = `
    <div class="draft-header">
      <span class="badge">${escapeHtml(d.reason)}</span>
      <button type="button" class="btn-icon btn-skip" title="Dismiss">×</button>
    </div>
    <h3 class="draft-subject">${escapeHtml(d.subject)}</h3>
    <p class="draft-meta">${escapeHtml(d.sender)}</p>
    ${
      full.original_body
        ? `<blockquote class="draft-original">${escapeHtml(previewText(full.original_body, "", 200))}</blockquote>`
        : ""
    }
    <textarea class="draft-text" rows="5"></textarea>
    <div class="draft-ai" hidden>
      <div class="draft-ai-messages"></div>
      <form class="draft-ai-form">
        <input type="text" placeholder="e.g. make it shorter, more formal…" autocomplete="off" />
        <button type="submit" class="btn btn-pill btn-dark" style="width:auto;margin:0;padding:0.5rem 1rem;font-size:0.82rem">Apply</button>
      </form>
    </div>
    <div class="draft-actions">
      <button type="button" class="btn btn-pill btn-ghost btn-ai-toggle">✨ Edit with AI</button>
      <button type="button" class="btn btn-pill btn-dark btn-review-send">Review & send</button>
    </div>`;

  const textarea = card.querySelector(".draft-text");
  textarea.value = d.draft_reply;

  card.querySelector(".btn-skip").addEventListener("click", () => removeDraftCard(d.email_id));

  const aiPanel = card.querySelector(".draft-ai");
  const aiMessages = card.querySelector(".draft-ai-messages");
  const aiForm = card.querySelector(".draft-ai-form");
  const aiInput = aiForm.querySelector("input");
  const aiToggle = card.querySelector(".btn-ai-toggle");

  aiToggle.addEventListener("click", () => {
    const open = !aiPanel.hidden;
    aiPanel.hidden = open;
    aiToggle.textContent = open ? "✨ Edit with AI" : "Hide AI editor";
    if (!open) aiInput.focus();
  });

  aiForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const instruction = aiInput.value.trim();
    if (!instruction) return;

    const submitBtn = aiForm.querySelector("button");
    setLoading(submitBtn, true, "…");
    aiMessages.innerHTML = '<p class="ai-msg user">' + escapeHtml(instruction) + "</p>";
    aiMessages.innerHTML += '<p class="ai-msg bot muted">Updating draft…</p>';

    try {
      const data = await api("/api/emails/revise-draft", {
        method: "POST",
        body: JSON.stringify({
          message_id: d.email_id,
          current_draft: textarea.value,
          instruction,
          subject: d.subject,
          sender: d.sender,
          original_body: full.original_body,
        }),
      });
      textarea.value = data.draft;
      aiMessages.lastElementChild.textContent = "Draft updated.";
      aiMessages.lastElementChild.classList.remove("muted");
      aiInput.value = "";
      showToast("Draft updated");
    } catch (err) {
      aiMessages.lastElementChild.textContent = err.message;
      aiMessages.lastElementChild.style.color = "var(--danger)";
    } finally {
      setLoading(submitBtn, false);
    }
  });

  card.querySelector(".btn-review-send").addEventListener("click", () => {
    openSendModal(full, textarea.value);
  });

  return card;
}

function renderDraftReplies(drafts) {
  const container = $("#draft-replies-list");
  container.innerHTML = "";

  if (!drafts.length) {
    container.innerHTML = '<p class="empty">No replies needed — you\'re caught up.</p>';
    return;
  }

  const heading = document.createElement("p");
  heading.className = "draft-section-title";
  heading.textContent = `${drafts.length} need a response`;
  container.appendChild(heading);

  drafts.forEach((d) => container.appendChild(buildDraftCard(d)));
}

function showModalReview() {
  $("#modal-review").hidden = false;
  $("#modal-success").hidden = true;
}

function showModalSuccess(subject) {
  $("#modal-review").hidden = true;
  $("#modal-success").hidden = false;
  $("#modal-success-subject").textContent = subject;
}

function openSendModal(draft, body) {
  pendingSend = { ...draft, body };
  showModalReview();
  $("#modal-subject").textContent = draft.subject;
  $("#modal-to").textContent = draft.sender;
  $("#modal-draft").value = body;
  $("#send-modal").hidden = false;
}

function closeSendModal() {
  $("#send-modal").hidden = true;
  pendingSend = null;
  showModalReview();
}

async function confirmSendReply() {
  if (!pendingSend) return;
  const body = $("#modal-draft").value.trim();
  if (!body) {
    showToast("Reply is empty");
    return;
  }

  const btn = $("#modal-send-btn");
  setLoading(btn, true, "Sending…");
  try {
    await api("/api/emails/send-reply", {
      method: "POST",
      body: JSON.stringify({
        message_id: pendingSend.email_id,
        thread_id: pendingSend.thread_id,
        body,
      }),
    });
    const subject = pendingSend.subject;
    const emailId = pendingSend.email_id;
    showModalSuccess(subject);
    markDraftSent(emailId);
  } catch (err) {
    showToast(err.message, 5000);
  } finally {
    setLoading(btn, false);
  }
}

function onModalDone() {
  if (pendingSend) removeDraftCard(pendingSend.email_id);
  closeSendModal();
}

async function loadDraftReplies() {
  const container = $("#draft-replies-list");
  container.innerHTML = '<p class="loading">Finding emails that need a reply…</p>';
  const data = await api("/api/emails/draft-replies", { method: "POST" });
  renderDraftReplies(data.drafts);
  showToast(data.count ? `${data.count} draft(s) ready` : "No replies needed");
  return data;
}

function renderEmails(emails) {
  cachedEmails = emails;
  $("#email-count").textContent = emails.length;

  const list = $("#email-list");
  if (!emails.length) {
    list.innerHTML = '<p class="empty">No emails in the last 24 hours.</p>';
    return;
  }

  list.innerHTML = emails
    .map((e) => {
      const { name, email } = parseSender(e.sender);
      const preview = previewText(e.body, e.snippet);
      const fullBody = formatBody(e.body, e.snippet);
      const initial = senderInitial(name);
      return `
    <details class="email-item">
      <summary class="email-summary">
        <div class="email-avatar" aria-hidden="true">${escapeHtml(initial)}</div>
        <div class="email-main">
          <div class="email-row-top">
            <span class="email-from">${escapeHtml(name)}</span>
            <span class="email-date">${escapeHtml(formatDate(e.date))}</span>
          </div>
          <div class="email-subject">${escapeHtml(e.subject || "(no subject)")}</div>
          <p class="email-preview">${escapeHtml(preview)}</p>
        </div>
        <svg class="email-chevron" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M9 18l6-6-6-6"/></svg>
      </summary>
      <div class="email-expanded">
        ${email ? `<p class="email-meta-line">${escapeHtml(email)}</p>` : ""}
        <div class="email-body">${escapeHtml(fullBody)}</div>
      </div>
    </details>`;
    })
    .join("");
}

function renderNews(headlines) {
  const list = $("#news-list");
  if (!headlines.length) {
    list.innerHTML = '<p class="empty">No headlines right now. Tap Refresh.</p>';
    return;
  }

  const arrowSvg = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M9 18l6-6-6-6"/></svg>`;

  list.innerHTML = headlines
    .map((h) => {
      const time = formatDate(h.published);
      return `
    <a class="feed-card" href="${escapeHtml(h.link)}" target="_blank" rel="noopener noreferrer">
      <div class="feed-body">
        <h3 class="feed-title">${escapeHtml(h.title)}</h3>
        ${time ? `<p class="feed-meta">${escapeHtml(time)}</p>` : ""}
      </div>
      <div class="feed-footer">
        <span class="feed-source-tag">${escapeHtml(h.source)}</span>
        <span class="feed-action" aria-hidden="true">${arrowSvg}</span>
      </div>
    </a>`;
    })
    .join("");
}

function renderCalendar(today) {
  const list = $("#calendar-list");
  if (!today.length) {
    list.innerHTML = '<p class="empty">No events today — enjoy the free time.</p>';
    return;
  }

  list.innerHTML = today
    .map((e) => {
      const time = formatEventTime(e.start, e.all_day);
      const timeClass = e.all_day ? "cal-time cal-time--allday" : "cal-time";
      return `
    <article class="cal-card">
      <span class="${timeClass}">${escapeHtml(time)}</span>
      <div class="cal-body">
        <h3 class="cal-title">${escapeHtml(e.title)}</h3>
        ${e.location ? `<p class="cal-location">${escapeHtml(e.location)}</p>` : ""}
      </div>
    </article>`;
    })
    .join("");
}

async function loadCalendar() {
  const list = $("#calendar-list");
  list.innerHTML = '<p class="muted loading-inline">Loading calendar…</p>';
  try {
    const data = await api("/api/calendar");
    renderCalendar(data.today);
    return data;
  } catch (err) {
    const msg = err.message || "";
    if (msg === "Not Found" || msg.includes("404")) {
      list.innerHTML =
        '<p class="empty">Calendar API route missing — stop the server (Ctrl+C), run <strong>python run_ui.py</strong> again, then refresh.</p>';
    } else if (
      msg.includes("not connected") ||
      msg.includes("not authorized") ||
      msg.includes("permission") ||
      msg.includes("token.json")
    ) {
      list.innerHTML =
        '<p class="empty">Calendar needs sign-in on your PC: delete <strong>token.json</strong>, run <strong>python fetch_calendar.py</strong>, then refresh.</p>';
    } else {
      list.innerHTML = `<p class="empty">${escapeHtml(msg)}</p>`;
    }
    throw err;
  }
}

async function loadNews() {
  const list = $("#news-list");
  list.innerHTML = '<p class="muted loading-inline">Loading headlines…</p>';
  const data = await api("/api/news");
  renderNews(data.headlines);
  return data;
}

function setGreeting() {
  const hour = new Date().getHours();
  let text = "Good evening";
  if (hour < 12) text = "Good morning";
  else if (hour < 17) text = "Good afternoon";
  const el = $("#greeting");
  if (el) el.textContent = text;
}

const PANEL_TITLES = {
  home: "Home",
  emails: "Mail",
  chat: "Chat",
  more: "Profile",
};

async function loadStatus() {
  setGreeting();
  const s = await api("/api/status");
  $("#phone-url").textContent = s.phone_url;

  const ok = s.gmail_connected && s.gemini_configured;
  const dot = $("#status-dot");
  if (dot) {
    dot.classList.toggle("status-dot--ok", ok);
    dot.classList.toggle("status-dot--warn", !ok && (s.gmail_connected || s.gemini_configured));
  }

  let line = s.gmail_connected ? "Gmail connected" : "Gmail not connected";
  if (s.gmail_connected && !s.gmail_can_send) line += " · Re-auth on PC to send";
  if (s.gemini_configured) line += " · Gemini ready";
  $("#status-line").textContent = line;

  const profileSub = $("#profile-sub");
  if (profileSub) profileSub.textContent = line;

  $("#gmail-status").textContent = s.gmail_can_send
    ? "Connected"
    : s.gmail_connected
      ? "Read only"
      : "Offline";
  $("#gemini-status").textContent = s.gemini_configured ? "Ready" : "Setup needed";
  const calEl = $("#calendar-status");
  if (calEl) {
    calEl.textContent = s.calendar_connected ? "Connected" : "Re-auth needed";
  }
}

async function loadEmails() {
  const data = await api("/api/emails");
  renderEmails(data.emails);
  showToast(`Loaded ${data.count} emails`);
  return data;
}

async function summarize() {
  const card = $("#summary-card");
  const text = $("#summary-text");
  card.hidden = false;
  text.innerHTML = '<p class="briefing-line muted">Summarizing… (may take 30–60s)</p>';
  card.scrollIntoView({ behavior: "smooth", block: "nearest" });
  try {
    const data = await api("/api/summarize", { method: "POST" });
    text.innerHTML = renderBriefing(data.summary);
    showToast("Briefing ready");
  } catch (err) {
    const msg =
      err.message === "Failed to fetch" || err.name === "TypeError"
        ? "Could not reach the server. Keep run_ui.py running on your PC and stay on the same Wi‑Fi."
        : err.message || "Briefing failed";
    text.innerHTML = `<p class="briefing-line" style="color:var(--danger)">${escapeHtml(msg)}</p>`;
    showToast(msg, 5000);
    throw err;
  }
}

function switchPanel(name) {
  $$(".panel").forEach((p) => p.classList.remove("active"));
  $(`#panel-${name}`)?.classList.add("active");
  const title = $("#page-title");
  if (title) title.textContent = PANEL_TITLES[name] || "Home";
  const greeting = $("#greeting");
  if (greeting) greeting.hidden = name !== "home";
  const backBtn = $("#btn-back-home");
  if (backBtn) backBtn.hidden = name === "home";
}

function appendChat(role, text) {
  const box = $("#chat-messages");
  box.querySelector(".chat-placeholder, .muted")?.remove();
  const el = document.createElement("div");
  el.className = `chat-bubble ${role}`;
  el.textContent = text;
  box.appendChild(el);
  box.scrollTop = box.scrollHeight;
}

async function sendChat(message) {
  appendChat("user", message);
  appendChat("bot", "…");
  const pending = $("#chat-messages").querySelectorAll(".chat-bubble.bot");
  const bubble = pending[pending.length - 1];
  try {
    const data = await api("/api/chat", { method: "POST", body: JSON.stringify({ message }) });
    bubble.textContent = data.reply;
  } catch (err) {
    bubble.textContent = err.message;
    bubble.style.color = "var(--danger)";
  }
}

$("#btn-back-home")?.addEventListener("click", () => switchPanel("home"));

$("#btn-bento-inbox")?.addEventListener("click", async (e) => {
  const btn = e.currentTarget;
  btn.disabled = true;
  try {
    await loadEmails();
    switchPanel("emails");
    showToast("Inbox refreshed");
  } catch (err) {
    showToast(err.message, 5000);
    switchPanel("emails");
  } finally {
    btn.disabled = false;
  }
});

$("#btn-bento-briefing")?.addEventListener("click", async (e) => {
  const btn = e.currentTarget;
  btn.disabled = true;
  try {
    await summarize();
    switchPanel("home");
  } catch {
    /* error shown in briefing card + toast */
  } finally {
    btn.disabled = false;
  }
});

$("#btn-emails-refresh")?.addEventListener("click", async (e) => {
  setLoading(e.target, true);
  try {
    await loadEmails();
  } catch (err) {
    showToast(err.message, 5000);
  } finally {
    setLoading(e.target, false);
  }
});

$("#btn-refresh-calendar")?.addEventListener("click", async (e) => {
  setLoading(e.target, true);
  try {
    await loadCalendar();
    showToast("Calendar updated");
  } catch (err) {
    if (!err.message?.includes("not connected")) showToast(err.message, 5000);
  } finally {
    setLoading(e.target, false);
  }
});

$("#btn-refresh-news")?.addEventListener("click", async (e) => {
  setLoading(e.target, true);
  try {
    await loadNews();
    showToast("Headlines updated");
  } catch (err) {
    showToast(err.message, 5000);
    $("#news-list").innerHTML = `<p class="empty">${escapeHtml(err.message)}</p>`;
  } finally {
    setLoading(e.target, false);
  }
});

$("#btn-draft-replies")?.addEventListener("click", async (e) => {
  setLoading(e.target, true, "Analyzing…");
  try {
    if (!cachedEmails.length) await loadEmails();
    await loadDraftReplies();
  } catch (err) {
    showToast(err.message, 5000);
    $("#draft-replies-list").innerHTML = "";
  } finally {
    setLoading(e.target, false);
  }
});

$("#modal-send-btn")?.addEventListener("click", confirmSendReply);
$("#modal-done-btn")?.addEventListener("click", onModalDone);
$$("[data-close-modal]").forEach((el) => el.addEventListener("click", closeSendModal));

$("#chat-form")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const input = $("#chat-input");
  const msg = input.value.trim();
  if (!msg) return;
  input.value = "";
  await sendChat(msg);
});

(async function init() {
  try {
    await loadStatus();
  } catch (err) {
    showToast(err.message, 5000);
  }
  $("#email-list").innerHTML = '<p class="empty">Expand to load, or tap Refresh</p>';
  loadCalendar().catch(() => {});
  loadNews().catch((err) => {
    $("#news-list").innerHTML = `<p class="empty">${escapeHtml(err.message)}</p>`;
  });
})();
