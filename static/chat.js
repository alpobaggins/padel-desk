"use strict";

const work = document.querySelector("#work");
const sidebar = document.querySelector("#sidebar");
const navToggle = document.querySelector("#nav-toggle");
const home = document.querySelector("#home");
const information = document.querySelector("#information");
const infoTitle = document.querySelector("#info-title");
const infoBody = document.querySelector("#info-body");
const conversation = document.querySelector("#conversation");
const conversationReturn = document.querySelector("#conversation-return");
const conversationTitle = document.querySelector("#conversation-title");
const leadSubject = document.querySelector("#lead-subject");
const leadRate = document.querySelector("#lead-rate");
const leadProgress = document.querySelector("#lead-progress");
const servicePicker = document.querySelector("#service-picker");
const history = document.querySelector("#history");
const assistantWelcome = document.querySelector("#assistant-welcome");
const messages = document.querySelector("#messages");
const choices = document.querySelector("#choices");
const replacement = document.querySelector("#replacement");
const dialogHelp = document.querySelector("#dialog-help");
const composer = document.querySelector("#composer");
const input = document.querySelector("#message");
const send = document.querySelector("#send");
const aiFootnote = document.querySelector("#ai-footnote");
const feedbackView = document.querySelector("#feedback-view");
const feedbackTitle = document.querySelector("#feedback-title");
const feedbackForm = document.querySelector("#feedback-form");
const feedbackInput = document.querySelector("#feedback-input");
const feedbackSend = document.querySelector("#feedback-send");
const feedbackSuccess = document.querySelector("#feedback-success");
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
  home: "Главная", services: "Услуги", faq: "Частые вопросы", lead: "Запись",
  feedback: "Обратная связь", ai: "ИИ-консультант",
};
const navigation = new Set(["menu", "services", "faq", "lead", "feedback", "ai"]);
let state = null;
let busy = false;
let assistantPoll;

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

const iconNamespace = "http://www.w3.org/2000/svg";
const serviceIcons = ["padel-court", "racket", "players", "flag", "trophy"];
const faqLabels = ["Услуги", "Стоимость и оплата", "Тренировки", "Правила и инфраструктура"];
const progressSteps = ["details", "contact", "review"];

function icon(name, className) {
  const svg = document.createElementNS(iconNamespace, "svg");
  const use = document.createElementNS(iconNamespace, "use");
  svg.setAttribute("aria-hidden", "true");
  if (className) svg.setAttribute("class", className);
  use.setAttribute("href", "/static/icons.svg#" + name);
  svg.append(use);
  return svg;
}

function iconTile(name, className = "icon-tile") {
  const tile = element("span", undefined, className);
  if (name === "club") {
    const crest = element("img");
    crest.src = "/static/court.svg";
    crest.alt = "";
    crest.width = 32;
    crest.height = 32;
    tile.append(crest);
  } else {
    tile.append(icon(name));
  }
  return tile;
}

function directionalAction(value, label, style = "button") {
  const button = control(value, label, style);
  button.append(icon("forward", "action-arrow"));
  return button;
}

function returnAction(action) {
  const button = control(action.value, undefined, "dialog-return");
  button.append(icon("back"), element("span", action.label));
  return button;
}

function pricing(service) {
  if (!service.rates) return element("p", service.price, "price");
  const list = element("dl", undefined, "price-lines");
  for (const rate of service.rates) {
    list.append(element("dt", rate.label), element("dd", rate.price));
  }
  return list;
}

function renderDraft(message) {
  const card = element("article", undefined, "lead-draft");
  const header = element("header", undefined, "card-heading");
  const title = element("div");
  title.append(element("h2", message.text), element("p", "Проверьте данные перед отправкой."));
  header.append(iconTile("file"), title);
  const fields = element("dl", undefined, "fields");
  for (const field of message.fields) {
    fields.append(element("dt", field.label), element("dd", field.value));
  }
  card.append(header, fields);
  if (message.missing.length) {
    card.append(element("p", "Не указано: " + message.missing.join(", ") + ".", "missing"));
  }
  if (message.service) {
    const rate = element("div", undefined, "draft-rate");
    rate.append(element("p", "Ориентир стоимости", "rate-label"), pricing(message.service));
    if (message.service.rates) {
      rate.append(element("p", "Аренда корта оплачивается дополнительно.", "rate-note"));
    }
    card.append(rate);
  }
  card.append(element("p", "Администратор свяжется с вами, чтобы уточнить детали и подтвердить возможность бронирования.", "draft-note"));
  return card;
}

function addEmphasis(node, text) {
  for (const [index, part] of text.split(/\*\*([^*\n]+)\*\*/).entries()) {
    node.append(index % 2 ? element("strong", part) : document.createTextNode(part));
  }
}

function renderAssistantText(bubble, text) {
  const lines = text.split(/\r?\n/);
  let list;
  let paragraph;
  for (const line of lines) {
    const item = line.match(/^\s*(?:[-*•]|\d+\.)\s+(.+)$/);
    if (item) {
      if (!list) {
        list = element("ul");
        bubble.append(list);
      }
      const entry = element("li");
      addEmphasis(entry, item[1]);
      list.append(entry);
      paragraph = null;
    } else {
      list = null;
      if (!line.trim()) {
        paragraph = null;
        continue;
      }
      if (!paragraph) {
        paragraph = element("p");
        bubble.append(paragraph);
      } else {
        paragraph.append(document.createTextNode("\n"));
      }
      addEmphasis(paragraph, line);
    }
  }
}

function renderMessage(message, isNew, grouped) {
  if (message.fields) return renderDraft(message);
  const user = message.role === "user";
  const assistant = state.section === "ai";
  const sender = assistant ? "ИИ-консультант" : "Padel House";
  const row = element("article", undefined, user ? "message-row user-row" : "message-row");
  row.setAttribute("aria-label", user ? "Вы" : sender);
  if (isNew) row.classList.add("message-new");
  const bubble = element("div", undefined, user ? "message user" : "message");
  if (message.variant === "notice") bubble.classList.add("notice");
  if (assistant && !user && !message.variant) renderAssistantText(bubble, message.text);
  else bubble.append(element("p", message.text));
  if (user) {
    row.append(bubble);
  } else {
    const content = element("div", undefined, "incoming");
    if (!grouped) {
      row.append(iconTile(assistant ? "spark" : "club", "message-avatar"));
      content.append(element("p", sender, "sender"));
    } else {
      row.classList.add("grouped");
    }
    content.append(bubble);
    row.append(content);
  }
  return row;
}

function renderCatalog() {
  const catalog = element("div", undefined, "catalog");
  state.catalog.forEach((service, index) => {
    const card = element("article", undefined, "service");
    const header = element("div", undefined, "card-heading");
    header.append(iconTile(serviceIcons[index]), element("h2", service.title));
    const apply = directionalAction("start:" + index, "Записаться");
    apply.setAttribute("aria-label", "Записаться: " + service.title);
    const details = service.rates ? service.body.replace(", аренда", " · аренда") : service.body;
    card.append(header, catalogPrice(service), element("p", details, "details"), apply);
    catalog.append(card);
  });
  catalog.append(consultationInvitation("Не знаете, что выбрать?",
    "Поможем подобрать занятие с учётом вашего опыта и целей.", "catalog-invitation"));
  infoBody.replaceChildren(catalog);
}

function catalogPrice(service) {
  const unit = service.price.match(/ (с человека|за участника)$/);
  if (!unit) return pricing(service);
  const price = element("p", service.price.slice(0, unit.index) + " ", "price");
  price.append(element("span", unit[1], "price-unit"));
  return price;
}

function consultationInvitation(title, description, className) {
  const card = element("aside", undefined, "consultation-invitation " + className);
  const copy = element("div");
  copy.append(element("h2", title), element("p", description));
  card.append(iconTile("spark"), copy, directionalAction("ai", "Спросить консультанта", "button"));
  return card;
}

function renderFaq() {
  const categories = element("div", undefined, "categories");
  categories.setAttribute("role", "tablist");
  categories.setAttribute("aria-label", "Категории");
  state.categories.forEach((category, index) => {
    const select = control("faq:" + index, faqLabels[index] || category, "category");
    const selected = index === state.category;
    select.id = "faq-tab-" + index;
    select.setAttribute("role", "tab");
    select.setAttribute("aria-label", category);
    select.setAttribute("aria-selected", String(selected));
    select.setAttribute("aria-controls", "faq-answers");
    select.tabIndex = selected ? 0 : -1;
    categories.append(select);
  });
  infoBody.replaceChildren(categories);
  if (!state.answers) return;

  const answers = element("div", undefined, "faq-body");
  answers.id = "faq-answers";
  answers.setAttribute("role", "tabpanel");
  answers.setAttribute("aria-labelledby", "faq-tab-" + state.category);
  for (const [index, answer] of state.answers.entries()) {
    const card = element("details", undefined, "faq-accordion");
    const summary = element("summary");
    const body = element("div", undefined, "faq-content");
    body.id = "faq-answer-" + index;
    summary.setAttribute("aria-controls", body.id);
    summary.setAttribute("aria-expanded", "false");
    summary.append(element("span", answer.title), icon("arrow", "accordion-arrow"));
    body.append(element("p", answer.body));
    if (answer.action) body.append(directionalAction(answer.action.value, answer.action.label, "button"));
    card.append(summary, body);
    summary.addEventListener("keydown", event => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        if (!event.repeat) card.open = !card.open;
      }
    });
    card.addEventListener("toggle", () => summary.setAttribute("aria-expanded", String(card.open)));
    answers.append(card);
  }
  infoBody.append(answers, consultationInvitation("Не нашли ответ?", "Наш консультант поможет разобраться.", "faq-invitation"));
}

function renderServicePicker() {
  servicePicker.replaceChildren();
  if (state.replacement) return;
  const resume = state.actions.find(action => action.value === "lead:resume");
  if (resume) {
    const card = element("div", undefined, "dialog-resume");
    const details = element("div");
    details.append(element("strong", state.lead_resume.service), element("p", state.lead_resume.step));
    card.append(details, directionalAction(resume.value, resume.label));
    servicePicker.append(card);
  }
  const services = element("div", undefined, "picker-options");
  const other = element("div", undefined, "picker-options");
  for (const action of state.actions) {
    const isService = action.value.startsWith("service:");
    if (!isService && !["corporate", "other"].includes(action.value)) continue;
    const symbol = isService ? serviceIcons[Number(action.value.split(":")[1])]
      : action.value === "corporate" ? "briefcase" : "question";
    const option = control(action.value, undefined, "picker-option");
    option.append(iconTile(symbol), element("span", action.label), icon("forward", "action-arrow"));
    (isService ? services : other).append(option);
  }
  servicePicker.append(element("h2", "Услуги"), services, element("h2", "Другие обращения"), other);
}

function updateLeadHeader() {
  leadSubject.textContent = state.lead_subject || "";
  leadSubject.hidden = !state.lead_subject;
  leadRate.replaceChildren();
  leadRate.hidden = !state.lead_service;
  if (state.lead_service) {
    if (state.lead_service.rates) {
      for (const rate of state.lead_service.rates) {
        leadRate.append(element("span", rate.label + " — " + rate.price, "rate-piece"));
      }
      leadRate.append(element("span", "аренда корта отдельно", "rate-note"));
    } else {
      leadRate.textContent = state.lead_service.price;
    }
  }
  leadProgress.hidden = !state.lead_progress;
  const current = progressSteps.indexOf(state.lead_progress);
  for (const [index, step] of [...leadProgress.children].entries()) {
    step.classList.toggle("step-complete", index < current);
    if (index === current) step.setAttribute("aria-current", "step");
    else step.removeAttribute("aria-current");
  }
}

function renderAssistantWelcome() {
  const welcome = element("div", undefined, "assistant-welcome-card");
  welcome.append(iconTile("spark"), element("h2", "Ваш помощник в Padel House"),
    element("p", "Помогу выбрать тренировку, отвечу на вопросы о клубе и подскажу, как записаться."));
  const options = element("div", undefined, "assistant-options");
  for (const [index, label] of state.assistant_intents.entries()) {
    const button = element("button", undefined, "assistant-option");
    button.type = "button";
    button.dataset.intent = label;
    button.append(iconTile(["flag", "racket", "coins", "file"][index]),
      element("span", label.replace(/\.$/, "")), icon("forward", "action-arrow"));
    options.append(button);
  }
  const topicLabel = element("p", "Или выберите тему", "assistant-topic-label");
  const note = element("p", state.assistant_available ? "Консультант отвечает на основе информации о клубе."
    : "ИИ-консультант пока недоступен. Вы можете посмотреть услуги или перейти к записи.",
  "assistant-availability");
  note.id = "assistant-availability";
  assistantWelcome.replaceChildren(welcome, composer, topicLabel, options, note);
  const resume = state.actions.find(action => action.value === "ai:resume");
  if (resume) assistantWelcome.append(directionalAction(resume.value, resume.label, "button assistant-resume"));
}

function renderOutcome(message, assistant) {
  const panel = element("article", undefined, "outcome lead-outcome");
  panel.tabIndex = -1;
  panel.append(iconTile("check"), element("h2", message.text), element("p", message.description));
  const actions = element("div", undefined, "outcome-actions");
  const followup = assistant ? ["ai:continue", "Продолжить диалог", "bubble"] : ["new", "Новая запись", "plus"];
  for (const [value, label, symbol] of [["menu", "На главную", "home"], followup]) {
    const button = control(value);
    button.append(icon(symbol), element("span", label));
    actions.append(button);
  }
  panel.append(actions);
  return panel;
}

function renderConversation(previous) {
  const sameSection = previous?.section === state.section;
  const oldScroll = history.scrollTop;
  const nearEnd = history.scrollHeight - oldScroll - history.clientHeight < 60;
  const oldLast = sameSection ? JSON.stringify(previous.messages.at(-1)) : null;
  const newest = state.messages.at(-1);
  const hasNew = oldLast !== JSON.stringify(newest);
  const assistant = state.section === "ai";
  const picking = state.stage === "choose";
  const reviewing = state.stage === "draft";
  const done = state.stage === "done";
  const outcome = done && newest?.variant === "success" && (!assistant || state.assistant_active);
  conversationTitle.textContent = sectionTitles[state.section];
  const back = state.actions.find(action => action.value === (assistant ? "ai:topics" : "lead:pick"));
  conversationReturn.replaceChildren(...(back ? [returnAction(back)] : []));
  conversationReturn.hidden = !back;
  updateLeadHeader();

  servicePicker.hidden = !picking;
  history.hidden = picking;
  composer.hidden = (reviewing || done) && (!assistant || state.assistant_active)
    || !assistant && (picking || state.stage === "edit_select");
  assistantWelcome.hidden = !assistant || state.assistant_active;
  aiFootnote.hidden = !assistant || !state.assistant_active;
  history.append(replacement, choices);
  if (picking) {
    renderServicePicker();
    if (state.replacement) servicePicker.append(replacement, choices);
  }
  if (!assistantWelcome.hidden) renderAssistantWelcome();
  else {
    if (composer.parentElement !== conversation) aiFootnote.before(composer);
    assistantWelcome.replaceChildren();
  }

  const visible = assistant && !state.assistant_active || picking
    ? []
    : state.messages.filter((message, index) => !message.fields || (reviewing && index === state.messages.length - 1));
  if (outcome) {
    messages.replaceChildren(renderOutcome(newest, assistant));
  } else {
    messages.replaceChildren(...visible.map((message, index) => {
      const prior = visible[index - 1];
      const grouped = message.role === "bot" && prior?.role === "bot" && !prior.fields;
      return renderMessage(message, sameSection && hasNew && index === visible.length - 1, grouped);
    }));
  }
  if (assistant && state.assistant_active && state.assistant_pending) {
    const pending = renderMessage({text: "Консультант готовит ответ…", variant: "notice"}, false, false);
    pending.classList.add("assistant-pending");
    pending.setAttribute("role", "status");
    messages.append(pending);
  }
  replacement.textContent = state.replacement || "";
  replacement.hidden = !state.replacement;
  choices.replaceChildren();
  if ((!assistant || state.assistant_active) && (!picking || state.replacement) && !outcome) {
    for (const action of state.actions) {
      if (navigation.has(action.value) || action === back) continue;
      const style = ["confirm", "ai:confirm"].includes(action.value) ? "button primary" : "button";
      choices.append(control(action.value, action.label, style));
    }
    if (assistant && !reviewing && (!state.assistant_available || state.actions.some(a => a.value === "ai:retry"))) {
      choices.append(directionalAction("services", "Смотреть услуги"), directionalAction("lead", "Перейти к записи"));
    }
  }
  choices.hidden = !choices.childElementCount;
  if (reviewing && !state.replacement) messages.querySelector(".lead-draft")?.append(choices);

  let help = state.lead_help || "";
  if (state.replacement && !composer.hidden) help = "Выберите, с какой заявкой продолжить.";
  dialogHelp.textContent = help;
  dialogHelp.hidden = !help;
  if (!assistantWelcome.hidden) input.setAttribute("aria-describedby", "assistant-availability");
  else if (help) input.setAttribute("aria-describedby", "dialog-help");
  else input.removeAttribute("aria-describedby");
  input.disabled = !state.expects_text;
  input.placeholder = assistant ? "Задайте вопрос о клубе..." : state.lead_placeholder || "Напишите сообщение...";

  const openingDialog = assistant ? state.assistant_active && !previous?.assistant_active
    : !picking && previous?.stage === "choose";
  if (outcome || picking || (assistant && !state.assistant_active)) history.scrollTop = 0;
  else if (assistant && reviewing && (hasNew || openingDialog || !sameSection)) {
    const draft = messages.querySelector(".lead-draft");
    if (draft) history.scrollTop += draft.getBoundingClientRect().top - history.getBoundingClientRect().top - 7;
  }
  else if (openingDialog || !sameSection || nearEnd || previous?.replacement !== state.replacement) {
    history.scrollTop = history.scrollHeight;
  } else {
    history.scrollTop = oldScroll;
  }
  if (sameSection && hasNew && newest?.role === "bot") announcement.textContent = newest.text;
}

function renderFeedback() {
  const saved = state.messages.at(-1)?.variant === "success";
  feedbackForm.hidden = saved;
  feedbackSuccess.hidden = !saved;
}

function render(next) {
  const previous = state;
  state = next;
  const changedSection = previous?.section !== state.section;
  if (changedSection) input.value = "";
  home.hidden = state.section !== "home";
  information.hidden = !["services", "faq"].includes(state.section);
  conversation.hidden = !["lead", "ai"].includes(state.section);
  feedbackView.hidden = state.section !== "feedback";
  work.dataset.view = state.section;
  work.classList.toggle("in-dialog", !conversation.hidden && state.stage !== "choose");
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
  } else if (!feedbackView.hidden) {
    renderFeedback();
  } else {
    renderConversation(previous);
  }
  if (changedSection || state.category !== previous?.category) window.scrollTo(0, 0);
}

function setBusy(next) {
  busy = next;
  updateSend();
  for (const button of document.querySelectorAll("[data-choice], [data-intent]")) {
    button.setAttribute("aria-disabled", String(busy || !state
      || button.hasAttribute("data-intent") && state.assistant_pending));
  }
  scheduleAssistantPoll();
}

function updateSend() {
  send.disabled = busy || !state?.expects_text || input.value.trim().length === 0;
  feedbackSend.disabled = busy || state?.section !== "feedback" || feedbackInput.value.trim().length === 0;
  const canAsk = !busy && state?.section === "home" && !state?.assistant_pending;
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

function scheduleAssistantPoll() {
  clearTimeout(assistantPoll);
  if (!busy && state?.section === "ai" && state.assistant_pending) {
    assistantPoll = setTimeout(refreshAssistant, 400);
  }
}

async function refreshAssistant() {
  const before = state;
  try {
    const result = await fetchChat();
    if (result.ok && !busy && state === before && (
      result.data.revision !== before.revision || !result.data.assistant_pending
    )) {
      render(result.data);
      setBusy(false);
    }
  } catch {
    // The question is already on the server. Polling can resume after a temporary connection error.
  } finally {
    scheduleAssistantPoll();
  }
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
    const heading = !home.hidden ? document.querySelector("#home-title")
      : !information.hidden ? infoTitle : !feedbackView.hidden ? feedbackTitle : conversationTitle;
    heading.focus({preventScroll: true});
  } else if (state.section === "feedback" && !feedbackSuccess.hidden) {
    feedbackSuccess.focus({preventScroll: true});
  } else if (keyboard && (!previousFocus?.isConnected || !previousFocus.getClientRects().length)) {
    if (!conversation.hidden) {
      const target = messages.querySelector(".lead-outcome")
        || (!composer.hidden && state.expects_text ? input : choices.querySelector("button"))
        || (!servicePicker.hidden && servicePicker.querySelector("button"))
        || (!assistantWelcome.hidden && assistantWelcome.querySelector("button")) || conversationTitle;
      target.focus({preventScroll: true});
    } else {
      (infoBody.querySelector('[role="tab"][aria-selected="true"]') || infoTitle).focus({preventScroll: true});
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
    : kind === "action" && ["confirm", "ai:confirm"].includes(value) ? "Сохраняем заявку…" : "Ждём ответ…";
  showStatus(progress, true);
  try {
    const result = await fetchChat({
      method: "POST",
      headers: {"Content-Type": "application/json", "X-Chat-Token": state.token},
      body: JSON.stringify({kind, value, revision: state.revision, draft_id: draftId}),
    });
    if (result.ok) {
      if (kind === "text") {
        const field = previousSection === "feedback" ? feedbackInput : input;
        if (field.value.trim() === value) field.value = "";
      }
      if (kind === "consult" && homeQuestion.value.trim() === value) homeQuestion.value = "";
      if (kind === "action" && (["skip", "replace", "new", "cancel"].includes(value) || value.startsWith("coach:"))) {
        input.value = "";
      }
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
  const intent = event.target.closest("[data-intent]");
  if (intent && state?.section === "ai" && !busy && !state.assistant_pending) {
    submit("consult", intent.dataset.intent, undefined, event.detail === 0);
    return;
  }
  const control = event.target.closest("[data-choice]");
  const action = state?.actions.find(item => item.value === control?.dataset.choice);
  if (action && !busy) {
    const menuWasOpen = sidebar.classList.contains("open");
    if (control.closest(".sidebar")) toggleNavigation(false);
    submit("action", action.value, action.draft_id, event.detail === 0 || menuWasOpen || action.value.startsWith("faq:"));
  }
});
infoBody.addEventListener("keydown", event => {
  const tab = event.target.closest('[role="tab"]');
  if (!tab || state?.section !== "faq" || busy) return;
  const last = state.categories.length - 1;
  let index = state.category;
  if (event.key === "ArrowRight") index = (index + 1) % (last + 1);
  else if (event.key === "ArrowLeft") index = (index + last) % (last + 1);
  else if (event.key === "Home") index = 0;
  else if (event.key === "End") index = last;
  else return;
  event.preventDefault();
  if (index !== state.category) submit("action", "faq:" + index, undefined, true);
});
feedbackForm.addEventListener("submit", event => {
  event.preventDefault();
  if (state?.section === "feedback") submit("text", feedbackInput.value.trim());
});
feedbackInput.addEventListener("input", updateSend);
document.querySelector("#feedback-again").addEventListener("click", () => {
  feedbackSuccess.hidden = true;
  feedbackForm.hidden = false;
  feedbackInput.focus();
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
