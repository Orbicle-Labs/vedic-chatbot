// The chat page. Sends the question to POST /v1/ask and renders the server-sent events
// listed in docs/ARCHITECTURE.md. Holds no key and no business rule.

const conversation = document.getElementById("conversation");
const form = document.getElementById("ask");
const input = document.getElementById("question");
const send = document.getElementById("send");
const dialog = document.getElementById("mantra-dialog");
const dialogBody = document.getElementById("mantra-body");

const TURNS_KEPT = 3;
const history = [];
const sessionId = crypto.randomUUID ? crypto.randomUUID().replace(/-/g, "") : String(Date.now());

const STAGES = {
  plan: "प्रश्न समझ रहे हैं · Understanding the question",
  search: "मन्त्र खोज रहे हैं · Searching the mantras",
  select: "भाष्य चुन रहे हैं · Choosing the commentaries",
  write: "उत्तर लिख रहे हैं · Writing the answer",
  check: "हर बिंदु जाँच रहे हैं · Checking each point",
};

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key === "class") node.className = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value);
  }
  for (const child of children) {
    if (child !== null && child !== undefined) node.append(child);
  }
  return node;
}

// ---------------------------------------------------------------- one turn

function newTurn(question) {
  const progress = el("div", { class: "progress" });
  const body = el("div", { class: "body" });
  const answer = el("div", { class: "answer" }, progress, body);
  const turn = el("section", { class: "turn" }, el("div", { class: "question" }, question), answer);
  conversation.append(turn);
  turn.scrollIntoView({ behavior: "smooth", block: "start" });
  return { progress, body, points: null, partial: null, mantraIds: [], requestId: null };
}

function showCards(view, event) {
  if (event.note) view.body.append(el("p", { class: "note" }, event.note));
  const cards = el("div", { class: "cards" });
  for (const card of event.mantras) {
    view.mantraIds.push(card.mantra_id);
    cards.append(
      el(
        "button",
        { class: "card", type: "button", onclick: () => openMantra(card.mantra_id) },
        el("strong", {}, card.reference.display),
        card.devata ? el("span", {}, card.devata) : null,
        el("span", { class: "text" }, card.text),
      ),
    );
  }
  view.body.append(cards);
}

function showPoint(view, point) {
  if (!view.points) {
    view.points = el("ol", { class: "points" });
    view.body.append(view.points);
  }
  if (view.partial) {
    view.partial.remove();
    view.partial = null;
  }
  const quotes = el("div", { hidden: "" });
  for (const quote of point.quotes) {
    const reference = quote.reference.url
      ? el("a", { href: quote.reference.url, target: "_blank", rel: "noopener" }, quote.reference.display)
      : el("span", {}, quote.reference.display);
    quotes.append(
      el(
        "blockquote",
        { lang: quote.lang },
        quote.text,
        el("cite", {}, `${quote.commentator} · `, reference),
      ),
    );
  }
  const who = point.quotes.map((q) => q.commentator).join(", ");
  const toggle = el(
    "button",
    {
      class: "quote-toggle",
      type: "button",
      onclick: () => {
        quotes.hidden = !quotes.hidden;
      },
    },
    `${who} — उद्धरण देखें · show quote`,
  );
  view.points.append(el("li", {}, el("p", { class: "claim" }, point.claim), toggle, quotes));
}

function showPartial(view, text) {
  if (!view.points) {
    view.points = el("ol", { class: "points" });
    view.body.append(view.points);
  }
  if (!view.partial) {
    view.partial = el("li", { class: "partial" });
    view.points.append(view.partial);
  }
  view.partial.textContent = text;
}

function showRelated(view, references) {
  if (!references.length) return;
  const line = el("p", { class: "related" }, "संबंधित मन्त्र · Related: ");
  for (const reference of references) {
    line.append(
      el("button", { type: "button", onclick: () => openMantra(reference.mantra_id) }, reference.display),
    );
  }
  view.body.append(line);
}

function showFeedback(view) {
  const box = el("div", { class: "feedback" }, "उपयोगी? · Helpful?");
  const rate = (rating) => async () => {
    box.textContent = "धन्यवाद · Thank you";
    await fetch("/v1/feedback", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ request_id: view.requestId, rating }),
    }).catch(() => {});
  };
  box.append(
    el("button", { type: "button", onclick: rate(1) }, "👍"),
    el("button", { type: "button", onclick: rate(-1) }, "👎"),
  );
  view.body.append(box);
}

function handle(view, type, event) {
  switch (type) {
    case "stage":
      view.progress.textContent = event.status === "start" ? `${STAGES[event.stage] || event.stage} …` : "";
      break;
    case "mantras":
      showCards(view, event);
      break;
    case "point_delta":
      showPartial(view, event.text);
      break;
    case "point":
      showPoint(view, event.point);
      break;
    case "related":
      showRelated(view, event.references);
      break;
    case "done":
      view.progress.textContent = "";
      view.requestId = event.request_id;
      if (view.partial) view.partial.remove();
      if (event.message) view.body.append(el("p", { class: "message" }, event.message));
      if (event.decision === "answered" || event.decision === "approved") showFeedback(view);
      break;
    case "error":
      view.progress.textContent = "";
      view.body.append(el("p", { class: "message" }, event.message));
      break;
  }
}

// ---------------------------------------------------------------- the stream

async function ask(question) {
  const view = newTurn(question);
  send.disabled = true;
  try {
    const response = await fetch("/v1/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
      body: JSON.stringify({ question, session_id: sessionId, history: history.slice(-TURNS_KEPT) }),
    });
    if (!response.ok || !response.body) throw new Error(`HTTP ${response.status}`);
    const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
    let buffer = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += value;
      let end;
      while ((end = buffer.indexOf("\n\n")) >= 0) {
        const block = buffer.slice(0, end);
        buffer = buffer.slice(end + 2);
        let type = "message";
        let data = "";
        for (const line of block.split("\n")) {
          if (line.startsWith("event: ")) type = line.slice(7);
          else if (line.startsWith("data: ")) data += line.slice(6);
        }
        if (data) handle(view, type, JSON.parse(data));
      }
    }
  } catch (error) {
    handle(view, "error", { message: "कुछ गड़बड़ हुई। कृपया फिर से पूछें। · Something went wrong. Please ask again." });
  } finally {
    send.disabled = false;
    history.push({ question, mantra_ids: view.mantraIds.slice(0, 10) });
  }
}

// ---------------------------------------------------------------- all commentaries on a mantra

async function openMantra(mantraId) {
  dialogBody.replaceChildren(el("p", {}, "…"));
  dialog.showModal();
  try {
    const response = await fetch(`/v1/mantras/${mantraId}`);
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const page = await response.json();
    const nodes = [
      el("h2", {}, page.reference.display),
      el("p", { class: "mantra", lang: "sa" }, page.mantra.text_accented || page.mantra.text),
    ];
    for (const commentary of page.commentaries) {
      const details = el("details", {}, el("summary", {}, `${commentary.commentator} (${commentary.lang})`));
      for (const field of commentary.fields) {
        details.append(
          el("div", { class: "field-role" }, field.column),
          el("div", { class: "field-text", lang: field.lang }, field.text),
        );
      }
      nodes.push(details);
    }
    dialogBody.replaceChildren(...nodes);
  } catch (error) {
    dialogBody.replaceChildren(el("p", {}, "यह मन्त्र अभी नहीं खुल सका · Could not open this mantra."));
  }
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  const question = input.value.trim();
  if (!question || send.disabled) return;
  input.value = "";
  ask(question);
});

input.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    form.requestSubmit();
  }
});
