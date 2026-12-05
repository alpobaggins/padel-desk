"use strict";

const work = document.querySelector("#work");
const sidebar = document.querySelector("#sidebar");
const navToggle = document.querySelector("#nav-toggle");
const home = document.querySelector("#home");
const information = document.querySelector("#information");
const infoTitle = document.querySelector("#info-title");
const infoBody = document.querySelector("#info-body");
const conversation = document.querySelector("#conversation");
const conversationTitle = document.querySelector("#conversation-title");
const leadSubject = document.querySelector("#lead-subject");
const history = document.querySelector("#history");
const messages = document.querySelector("#messages");
const choices = document.querySelector("#choices");
const replacement = document.querySelector("#replacement");
const dialogHelp = document.querySelector("#dialog-help");
const composer = document.querySelector("#composer");
const input = document.querySelector("#message");
const send = document.querySelector("#send");
const statusBox = document.querySelector("#status-box");
const status = document.querySelector("#status");
const reconnect = document.querySelector("#reconnect");
const announcement = document.querySelector("#announcement");
const trialButton = document.querySelector("#trial-apply");
const homeQuestion = document.querySelector("#home-question");
const homeQuestionForm = document.querySelector("#home-question-form");
const homeSend = document.querySelector("#home-send");
const questionPrompts = document.querySelector("#question-prompts");
const benefitsTrack = document.querySelector("#benefits-track");
const benefitsControls = document.querySelector("#benefits-controls");
const benefitsPrev = document.querySelector("#benefits-prev");
const benefitsNext = document.querySelector("#benefits-next");
const sectionTitles = {
  home: "Главная", services: "Услуги", faq: "Частые вопросы", lead: "Оставить заявку",
  feedback: "Обратная связь", ai: "ИИ-консультант",
};
const navigation = new Set(["menu", "services", "faq", "lead", "feedback", "ai"]);
let state = null;
let busy = false;

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function control(value, label, style = "button") {
  const button = element("button", label, style);
  button.type = "button";
  button.dataset.choice = value;
  return button;
}

function renderMessage(message, isNew) {
  const panel = Boolean(message.fields);
  const node = element("article", undefined, "message");
  if (message.role === "user") {
    node.classList.add("user");
    node.setAttribute("aria-label", "Вы");
  } else {
    node.setAttribute("aria-label", "Padel House");
  }
  if (message.variant === "notice" || message.variant === "success") node.classList.add(message.variant);
  if (isNew) node.classList.add("message-new");
  if (panel) node.classList.add("panel");
  node.append(element(panel ? "h2" : "p", message.text));

  if (message.fields) {
    const fields = element("dl", undefined, "fields");
    for (const field of message.fields) {
      fields.append(element("dt", field.label), element("dd", field.value));
    }
    node.append(fields);
    if (message.missing.length) {
      node.append(element("p", "Не указано: " + message.missing.join(", ") + ".", "missing"));
    }
  }
  return node;
}

function renderCatalog() {
  const catalog = element("div", undefined, "catalog");
  state.catalog.forEach((service, index) => {
    const card = element("article", undefined, "service");
    const apply = control("start:" + index, "Оставить заявку");
    apply.setAttribute("aria-label", "Оставить заявку: " + service.title);
    card.append(element("h2", service.title), element("p", service.price, "price"),
      element("p", service.body, "details"), apply);
    catalog.append(card);
  });
  const help = element("p", "Не знаете, что выбрать? ", "catalog-help");
  help.append(control("ai", "Спросить консультанта", "text-action"));
  infoBody.replaceChildren(catalog, help);
}

function renderFaq() {
  const categories = element("div", undefined, "categories");
  categories.setAttribute("aria-label", "Категории");
  state.categories.forEach((category, index) => {
    const select = control("faq:" + index, category, "category");
    select.setAttribute("aria-pressed", String(index === state.category));
    categories.append(select);
  });
  infoBody.replaceChildren(categories);
  if (!state.answers) return;

  const answers = element("div", undefined, "faq-body");
  answers.append(element("h2", state.categories[state.category]));
  for (const answer of state.answers) {
    const card = element("article", undefined, "answer");
    card.append(element("h3", answer.title), element("p", answer.body));
    if (answer.action) card.append(control(answer.action.value, answer.action.label, "button primary"));
    answers.append(card);
  }
  const related = element("div", undefined, "related");
  if (state.category === 0 || state.category === 1) related.append(control("services", "Смотреть услуги"));
  if (state.category === 2) related.append(control("ai", "Спросить консультанта"));
  if (state.category === 3) related.append(control("lead", "Оставить заявку"));
  infoBody.append(answers, related);
}

function renderConversation(previous) {
  const sameSection = previous?.section === state.section;
  const oldScroll = history.scrollTop;
  const nearEnd = history.scrollHeight - oldScroll - history.clientHeight < 60;
  const oldLast = sameSection ? JSON.stringify(previous.messages.at(-1)) : null;
  const newest = state.messages.at(-1);
  const hasNew = oldLast !== JSON.stringify(newest);
  conversationTitle.textContent = sectionTitles[state.section];
  leadSubject.textContent = state.lead_subject || "";
  leadSubject.hidden = !state.lead_subject;
  messages.replaceChildren(...state.messages.map((message, index) => (
    renderMessage(message, sameSection && hasNew && index === state.messages.length - 1)
  )));
  replacement.textContent = state.replacement || "";
  replacement.hidden = !state.replacement;
  choices.replaceChildren();
  if (state.section === "ai") {
    choices.append(control("services", "Смотреть услуги"), control("lead", "Оставить заявку"));
  } else {
    for (const action of state.actions) {
      if (navigation.has(action.value)) continue;
      choices.append(control(action.value, action.label, action.value === "confirm" ? "button primary" : "button"));
    }
  }
  choices.hidden = !choices.childElementCount;

  let help = "";
  if (state.section === "ai") help = "Отправка станет доступна после подключения консультанта.";
  if (state.replacement) help = "Выберите, с какой заявкой продолжить.";
  if (state.stage === "done") help = "Чтобы снова написать, начните новую заявку.";
  dialogHelp.textContent = help;
  dialogHelp.hidden = !help;
  if (help) input.setAttribute("aria-describedby", "dialog-help");
  else input.removeAttribute("aria-describedby");
  input.disabled = !state.expects_text;

  history.scrollTop = !sameSection || nearEnd || previous?.replacement !== state.replacement
    ? history.scrollHeight : oldScroll;
  if (sameSection && hasNew && newest?.role === "bot") announcement.textContent = newest.text;
}

function render(next) {
  const previous = state;
  state = next;
  const changedSection = previous?.section !== state.section;
  if (changedSection) input.value = "";
  home.hidden = state.section !== "home";
  information.hidden = !["services", "faq"].includes(state.section);
  conversation.hidden = !["lead", "feedback", "ai"].includes(state.section);
  work.classList.toggle("in-dialog", !conversation.hidden);
  for (const button of sidebar.querySelectorAll("[data-section]")) {
    if (button.dataset.section === state.section) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  }
  document.title = sectionTitles[state.section] + " — Padel Desk";

  if (!home.hidden) {
    document.querySelector("#trial-price").textContent = state.trial.price;
    trialButton.dataset.choice = state.trial.action;
    trialButton.disabled = false;
  } else if (!information.hidden) {
    infoTitle.textContent = sectionTitles[state.section];
    if (state.section === "services") renderCatalog();
    else renderFaq();
  } else {
    renderConversation(previous);
  }
  if (changedSection || state.category !== previous?.category) window.scrollTo(0, 0);
}

function setBusy(next) {
  busy = next;
  updateSend();
  for (const button of document.querySelectorAll("[data-choice]")) {
    button.setAttribute("aria-disabled", String(busy || !state));
  }
}

function updateSend() {
  send.disabled = busy || !state?.expects_text || input.value.trim().length === 0;
  const canAsk = !busy && state?.section === "home";
  homeSend.disabled = !canAsk || homeQuestion.value.trim().length === 0;
  for (const prompt of questionPrompts.querySelectorAll("button")) prompt.disabled = !canAsk;
}

function updateBenefitsControls() {
  const limit = benefitsTrack.scrollWidth - benefitsTrack.clientWidth;
  benefitsControls.hidden = limit <= 1;
  benefitsPrev.disabled = benefitsTrack.scrollLeft <= 1;
  benefitsNext.disabled = benefitsTrack.scrollLeft >= limit - 1;
}

function scrollBenefits(direction) {
  const [first, second] = benefitsTrack.children;
  const distance = second.offsetLeft - first.offsetLeft;
  const behavior = matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth";
  benefitsTrack.scrollBy({left: direction * distance, behavior});
}

function showStatus(text = "", pending = false) {
  status.textContent = text;
  statusBox.classList.toggle("pending", pending);
  statusBox.hidden = !text && reconnect.hidden;
}

async function fetchChat(options = {}) {
  const response = await fetch("/api/chat", {
    cache: "no-store",
    signal: AbortSignal.timeout(10000),
    ...options,
  });
  return {ok: response.ok, statusCode: response.status, data: await response.json()};
}

async function load() {
  if (busy) return;
  setBusy(true);
  reconnect.hidden = true;
  showStatus("Открываем приложение…", true);
  try {
    const result = await fetchChat();
    if (!result.ok) throw new Error();
    render(result.data);
    showStatus();
  } catch {
    showStatus("Не удалось открыть приложение. Попробуйте ещё раз.");
    reconnect.hidden = false;
  } finally {
    setBusy(false);
  }
}

function restoreFocus(previousFocus, sectionChanged, keyboard) {
  if (sectionChanged) {
    const heading = home.hidden ? information.hidden ? conversationTitle : infoTitle : document.querySelector("#home-title");
    heading.focus({preventScroll: true});
  } else if (keyboard && (!previousFocus?.isConnected || !previousFocus.getClientRects().length)) {
    if (!conversation.hidden) {
      const target = state.expects_text ? input : choices.querySelector("button") || conversationTitle;
      target.focus({preventScroll: true});
    } else {
      (infoBody.querySelector('[aria-pressed="true"]') || infoTitle).focus({preventScroll: true});
    }
  }
}

async function submit(kind, value, draftId, keyboard = false) {
  if (!state || busy || !value) return;
  const previousFocus = document.activeElement;
  const previousSection = state.section;
  setBusy(true);
  reconnect.hidden = true;
  const progress = kind === "consult" ? "Открываем консультанта…"
    : kind === "action" && value === "confirm" ? "Сохраняем заявку…" : "Ждём ответ…";
  showStatus(progress, true);
  try {
    const result = await fetchChat({
      method: "POST",
      headers: {"Content-Type": "application/json", "X-Chat-Token": state.token},
      body: JSON.stringify({kind, value, revision: state.revision, draft_id: draftId}),
    });
    if (result.ok) {
      if (kind === "text" && input.value.trim() === value) input.value = "";
      if (kind === "consult" && homeQuestion.value.trim() === value) homeQuestion.value = "";
      render(result.data);
      showStatus(result.data.notice);
      restoreFocus(previousFocus, previousSection !== state.section, keyboard);
    } else {
      if (result.data.state) {
        render(result.data.state);
        restoreFocus(previousFocus, previousSection !== state.section, keyboard);
      } else if (result.statusCode === 409 || result.statusCode === 403) {
        state = null;
        reconnect.hidden = false;
      }
      showStatus(result.data.detail);
    }
  } catch {
    showStatus("Не удалось отправить. Проверьте соединение и повторите действие.");
  } finally {
    setBusy(false);
  }
}

function toggleNavigation(open) {
  sidebar.classList.toggle("open", open);
  navToggle.setAttribute("aria-expanded", String(open));
}

navToggle.addEventListener("click", () => toggleNavigation(!sidebar.classList.contains("open")));
document.addEventListener("keydown", event => {
  if (event.key === "Escape" && sidebar.classList.contains("open")) {
    toggleNavigation(false);
    navToggle.focus();
  }
});
document.querySelector(".shell").addEventListener("click", event => {
  const control = event.target.closest("[data-choice]");
  const action = state?.actions.find(item => item.value === control?.dataset.choice);
  if (action && !busy) {
    const menuWasOpen = sidebar.classList.contains("open");
    if (control.closest(".sidebar")) toggleNavigation(false);
    submit("action", action.value, action.draft_id, event.detail === 0 || menuWasOpen);
  }
});
composer.addEventListener("submit", event => {
  event.preventDefault();
  if (state?.expects_text) submit("text", input.value.trim());
});
input.addEventListener("input", updateSend);
input.addEventListener("keydown", event => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    composer.requestSubmit();
  }
});
homeQuestion.addEventListener("input", updateSend);
homeQuestion.addEventListener("keydown", event => {
  if (event.key === "Enter" && !event.isComposing) {
    event.preventDefault();
    if (!homeSend.disabled) homeQuestionForm.requestSubmit();
  }
});
homeQuestionForm.addEventListener("submit", event => {
  event.preventDefault();
  if (state?.section === "home") submit("consult", homeQuestion.value.trim());
});
questionPrompts.addEventListener("click", event => {
  const button = event.target.closest("button");
  if (button && state?.section === "home") submit("consult", button.textContent);
});
benefitsPrev.addEventListener("click", () => scrollBenefits(-1));
benefitsNext.addEventListener("click", () => scrollBenefits(1));
benefitsTrack.addEventListener("scroll", updateBenefitsControls, {passive: true});
benefitsTrack.addEventListener("keydown", event => {
  if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
    event.preventDefault();
    scrollBenefits(event.key === "ArrowRight" ? 1 : -1);
  }
});
new ResizeObserver(updateBenefitsControls).observe(benefitsTrack);
reconnect.addEventListener("click", load);
load();
