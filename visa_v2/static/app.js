"use strict";

const element = (id) => document.getElementById(id);
const make = (tag, text, className) => {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
};
const number = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 });
const themeSelect = element("theme");
let preferredTheme = "auto";
try { preferredTheme = localStorage.getItem("visa-theme") || "auto"; } catch { /* Optional preference storage. */ }
function setTheme(theme) {
  const choice = ["auto", "light", "dark"].includes(theme) ? theme : "auto";
  document.documentElement.dataset.theme = choice;
  themeSelect.value = choice;
}
setTheme(preferredTheme);
themeSelect.addEventListener("change", () => {
  setTheme(themeSelect.value);
  try { localStorage.setItem("visa-theme", themeSelect.value); } catch { /* The current theme still applies. */ }
});
const plainQuestions = {
  third_country_national: "Есть ли у вас только гражданство стран за пределами ЕС, ЕЭЗ и Швейцарии?",
  qualification_recognized_germany: "Подтверждена ли ваша квалификация в Германии?",
  qualification_recognized_origin: "Есть ли подтверждение, что диплом признаётся в стране обучения?",
  education_type: "Какое образование вы хотите использовать?",
  tertiary_level_6: "Есть ли подтверждение, что программа соответствует уровню высшего образования?",
  ahk_qualification: "Есть ли у вас диплом от немецкой торговой палаты за рубежом?",
  partial_recognition: "Получили ли вы решение о том, что для признания диплома нужно доучиться или сдать экзамен?",
  qualified_job: "Требует ли эта работа диплома или профессионального образования?",
  regulated_profession: "Нужно ли специальное разрешение, чтобы работать по этой профессии в Германии?",
  practice_permission: "Выдали ли вам разрешение на работу по профессии или подтвердили, что выдадут?",
  job_duration_months: "На сколько месяцев заключён договор?",
  gross_annual_salary_eur: "Какая годовая зарплата до налогов указана в договоре, в евро?",
  shortage_occupation: "Есть ли ваша должность в списке профессий, для которых подходит более низкий порог зарплаты?",
  shortage_qualification: "Есть ли ваша квалификация в списке дефицитных профессий для карты возможностей?",
  it_job: "Относится ли ваша должность к IT-специалистам или руководителям IT?",
  it_experience_years_last_7: "Сколько лет вы работали IT-специалистом или руководителем IT за последние семь лет?",
  it_experience_at_degree_level: "Требует ли эта работа опыта на уровне высшего образования?",
  relevant_experience_years_last_5: "Сколько лет за последние пять лет вы работали в похожей должности?",
  previous_stay_germany: "Жили ли вы в Германии законно не меньше шести месяцев подряд за последние пять лет?",
  first_issuance: "Получаете ли вы такой рабочий вид на жительство впервые?",
  first_ba_approval: "Должна ли немецкая служба занятости впервые согласовать вашу работу по этому маршруту?",
  pension_threshold_exception: "Подтвердило ли ведомство, что к вам применяется исключение из пенсионных требований?",
  tariff_employer: "Действует ли у работодателя коллективный договор?",
  salary_tariff_compliant: "Соответствуют ли зарплата и условия коллективному договору?",
  declaration_of_commitment: "Есть ли официальное обязательство другого человека покрыть ваши расходы?",
  recognition_partnership_agreement: "Подписал ли работодатель соглашение помочь вам с признанием диплома?",
  recognition_job_exception: "Разрешило ли ведомство работать помощником до выдачи профессиональной лицензии?",
  recognition_measure: "Приняли ли вас на программу или экзамен для признания диплома?",
  measure_language: "Подтверждён ли немецкий на уровне, который требует эта программа?",
  measure_funds: "Можете ли вы подтвердить средства на время программы?",
  training_offer: "Есть ли у вас подтверждённое место профессионального обучения?",
  training_language_exception: "Подтвердило ли учебное заведение, что отдельный сертификат B1 не нужен?",
  training_funds: "Можете ли вы подтвердить средства на весь срок профессионального обучения?",
};
const fieldLabels = { institution: "Учебное заведение", qualification_name: "Квалификация", field_of_study: "Специальность",
  course_description: "Описание курса",
  study_country: "Страна обучения", study_period: "Период обучения", graduate_date: "Дата выпуска",
  training_duration_years: "Нормативный срок, лет", ects_credits: "Объём программы", employer: "Работодатель", role: "Должность", start: "Начало", end: "Окончание" };
const languageKeys = new Set(["english_level", "german_level"]);
const officialDomains = [
  "make-it-in-germany.com", "auswaertiges-amt.de", "diplo.de", "kmk.org",
  "gesetze-im-internet.de", "anerkennung-in-deutschland.de", "arbeitsagentur.de", "bmas.de",
];
const documentStates = {
  ready: "Добавлен", queued: "В очереди", processing: "Обрабатывается",
  analyzed: "Обработан", error: "Ошибка обработки",
};
const documentKinds = {
  cv: "Резюме", degree: "Диплом", language_certificate: "Языковой сертификат",
  course_certificate: "Сертификат курса",
  job_offer: "Предложение работы", recognition: "Документ о признании",
  employment_reference: "Справка о работе", passport: "Паспорт", other: "Другой документ",
};
const routeStates = {
  eligible: ["По сведениям условия выполнены", "passed"],
  needs_information: ["Нужно уточнить", "unknown"],
  not_eligible: ["Есть невыполненные условия", "failed"],
};
const requirementStates = {
  met: ["Выполнено", "passed"],
  unmet: ["Не выполнено", "failed"],
  unknown: ["Не подтверждено", "unknown"],
  not_applicable: ["Не требуется", "neutral"],
};

let workspace = { documents: [], candidates: [], conflicts: [], answers: {} };
let currentStep = "upload";
let interaction = null;
let loaded = false;
let resultsVisited = false;
let exportingPdf = false;
let openRouteList = false;
let pollTimer;
let pollErrors = 0;
const answerDraft = new Map();
const questionMeta = new Map();
const openQuestionGroups = new Set();

function notice(message, tone) {
  const node = element("notice");
  node.textContent = message;
  node.hidden = !message;
  if (tone) node.dataset.tone = tone;
  else delete node.dataset.tone;
}

async function request(path, { method = "GET", headers = {}, body } = {}) {
  const requestHeaders = { ...headers };
  if (method !== "GET") requestHeaders["X-Visa-Workspace"] = "1";
  const response = await fetch(path, { method, headers: requestHeaders, body, cache: "no-store" });
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const message = typeof data?.detail === "string" ? data.detail :
      typeof data?.error === "string" ? data.error : "";
    throw new Error(message || `Запрос не выполнен (HTTP ${response.status}).`);
  }
  if (!data || !Array.isArray(data.documents)) throw new Error("Не удалось получить рабочее пространство.");
  return data;
}

function hasAnalysis() {
  return workspace.documents.some((document) => ["analyzed", "error"].includes(document.status));
}

function reviewAvailable() {
  return hasAnalysis() || Object.keys(workspace.answers || {}).length > 0;
}

function stepAvailable(step) {
  if (step === "upload") return !workspace.busy && interaction !== "analysis";
  if (step === "analysis") return Boolean(workspace.busy || hasAnalysis() || interaction === "analysis");
  if (step === "review") return reviewAvailable() && !workspace.busy && interaction !== "analysis";
  return step === "results" && resultsVisited && reviewAvailable() && !workspace.busy && interaction !== "analysis";
}

function renderSteps() {
  for (const button of document.querySelectorAll("#steps button")) {
    const step = button.dataset.step;
    const current = step === currentStep;
    button.disabled = !current && (!stepAvailable(step) || Boolean(interaction));
    if (current) button.setAttribute("aria-current", "step");
    else button.removeAttribute("aria-current");
    element(`${step}-panel`).hidden = !current;
  }
}

function goTo(step, historyMode = "push") {
  if (step !== currentStep && !stepAvailable(step)) return;
  if (historyMode === "replace") history.replaceState({ visaStep: step }, "");
  else if (historyMode === "push" && step !== currentStep) history.pushState({ visaStep: step }, "");
  currentStep = step;
  render();
  element(`${step}-title`).focus({ preventScroll: true });
  element("steps").scrollIntoView({ block: "start" });
}

function setWorkspace(data) {
  workspace = data;
  questionMeta.clear();
  for (const question of workspace.question_fields || workspace.assessment?.questions || []) {
    questionMeta.set(question.key, question);
  }
  for (const question of workspace.assessment?.scope_questions || []) questionMeta.set(question.key, question);
}

function compactFileSize(bytes) {
  if (!Number.isFinite(bytes)) return "";
  return bytes < 1024 * 1024 ?
    `${number.format(Math.ceil(bytes / 1024))} КБ` :
    `${number.format(Math.round(bytes / (1024 * 1024) * 10) / 10)} МБ`;
}

function action(text, className, onClick) {
  const button = make("button", text, className);
  button.type = "button";
  button.addEventListener("click", onClick);
  return button;
}

function statusLabel(status, states) {
  const [text, tone] = states[status] || ["Нужно уточнить", "unknown"];
  const badge = make("span", text, "status");
  badge.dataset.state = tone;
  return badge;
}

function fileRow(document, removable) {
  const row = make("li", undefined, "document-row");
  const info = make("div");
  const meta = make("div", undefined, "document-meta");
  for (const value of [compactFileSize(document.size), documentStates[document.status], documentKinds[document.kind]]) {
    if (value) meta.append(make("span", value));
  }
  if (document.page_count > 0) meta.append(make("span", `Страниц: ${number.format(document.page_count)}`));
  info.append(make("strong", document.name, "document-title"), meta);
  if (document.error) info.append(make("p", document.error, "micro document-error"));
  for (const warning of document.warnings || []) info.append(make("p", warning, "micro document-warning"));
  row.append(info);
  if (removable) {
    const remove = action("Удалить", "text-button", () => mutate(
      `/api/documents/${encodeURIComponent(document.id)}`, { method: "DELETE" },
    ));
    remove.setAttribute("aria-label", `Удалить файл ${document.name}`);
    remove.disabled = Boolean(interaction) || workspace.busy;
    row.append(remove);
  }
  return row;
}

function renderUpload() {
  const files = workspace.documents;
  element("document-list").replaceChildren(...files.map((document) => fileRow(document, true)));
  element("file-input").disabled = !loaded || !workspace.can_upload || workspace.busy || Boolean(interaction);
  const analyze = element("analyze");
  const hasFilesToAnalyze = files.some((document) => document.status === "ready");
  analyze.disabled = !loaded || Boolean(interaction) || workspace.busy ||
    (!hasFilesToAnalyze && !reviewAvailable());
  analyze.textContent = hasFilesToAnalyze || !reviewAvailable() ? "Запустить анализ" : "Проверить сведения";
  if (interaction !== "files") {
    element("upload-status").textContent = files.length ? `Файлов добавлено: ${number.format(files.length)}` : "";
  }
}

function renderAnalysis() {
  const files = workspace.documents;
  const completed = files.filter((document) => ["analyzed", "error"].includes(document.status)).length;
  element("analysis-status").textContent = workspace.busy || interaction === "analysis" ?
    `Обработано ${completed} из ${files.length}. Окно можно оставить открытым.` :
    `Обработка завершена. Файлов проверено: ${completed}.`;
  const progress = element("analysis-progress");
  progress.max = Math.max(files.length, 1);
  progress.value = completed;
  element("analysis-documents").replaceChildren(...files.map((document) => fileRow(document, false)));
  element("analysis-back").disabled = !stepAvailable("upload");
  element("analysis-next").disabled = !stepAvailable("review");
}

function displayValue(value) {
  if (value === true) return "Да";
  if (value === false) return "Нет";
  if (typeof value === "number") return number.format(value);
  if (Array.isArray(value)) return value.map(displayValue).join(", ");
  const known = {
    academic: "Высшее образование", vocational: "Профессиональное образование",
    none: "Не указан", native: "Родной язык", present: "По настоящее время",
  };
  if (typeof value === "string") return Object.hasOwn(known, value) ? known[value] : value;
  return "";
}

function showField(key, value) {
  if (key === "ects_credits" && typeof value === "number") return `${number.format(value)} ECTS`;
  if (key === "study_period" && typeof value === "string") return value.replace("/", " — ");
  if (languageKeys.has(key) && !isLanguageLevel(value)) return "Уровень не указан";
  return displayValue(value);
}

function isLanguageLevel(value) {
  return typeof value === "string" && /^(?:[ABC][12]|native|none)$/.test(value);
}

function hasUsableAnswer(key) {
  return Object.hasOwn(workspace.answers || {}, key) && (!languageKeys.has(key) || isLanguageLevel(workspace.answers[key]));
}

function evidenceList(evidence) {
  const list = make("ul", undefined, "evidence-list");
  for (const source of evidence || []) {
    const item = make("li", [source.name, source.location].filter(Boolean).join(" · "));
    if (source.quote) item.append(make("blockquote", source.quote));
    list.append(item);
  }
  return list;
}

async function reviewPatch(body) {
  const focused = document.activeElement;
  const anchor = focused.closest?.(".candidate")?.id || focused.id;
  const saved = await mutate("/api/review", {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (anchor) element(anchor)?.focus({ preventScroll: true });
  return saved;
}

function decisionActions(entry) {
  const controls = make("div", undefined, "candidate-actions");
  const decide = (state) => reviewPatch({ decisions: { [entry.id]: state } });
  const options = entry.status === "confirmed" || entry.status === "rejected" ?
    [["Изменить решение", "pending", "secondary-button"]] :
    [["Подтвердить", "confirmed", "primary-button"], ["Отклонить", "rejected", "secondary-button"]];
  for (const [label, value, style] of options) {
    const button = action(label, style, () => decide(value));
    button.disabled = Boolean(interaction);
    controls.append(button);
  }
  if (entry.editable_fields?.length) {
    const edit = action("Исправить", "text-button", () => openEditor(entry));
    edit.disabled = Boolean(interaction);
    controls.append(edit);
  }
  return controls;
}

function candidateCard(entry, valueText = displayValue(entry.value)) {
  const card = make("article", undefined, "candidate");
  card.id = `candidate-${entry.id}`;
  card.tabIndex = -1;
  const info = make("div", undefined, "candidate-content");
  const value = entry.key ? showField(entry.key, entry.value) : valueText;
  info.append(make("h4", entry.label), make("p", value, "fact-value"));
  if (entry.key === "study_period" && entry.duration_months) {
    const [low, high] = entry.duration_months;
    const elapsed = low === high ? number.format(low) : `${number.format(low)}–${number.format(high)}`;
    info.append(make("p", `По указанным датам: ${elapsed} мес. Нормативный срок указывается отдельно при наличии в источнике.`, "micro"));
  }
  const provenance = make("div", undefined, "provenance");
  const hasDocument = entry.evidence?.some((source) => source.level === "record");
  if (entry.basis !== "user") {
    provenance.append(make("span", hasDocument ? "Документ" : "Со слов в резюме", "origin-label"));
  }
  if (entry.original) provenance.append(make("span", "Ваша правка", "origin-label user-origin"));
  if (entry.status === "confirmed") provenance.append(make("span", "Сверено вами", "candidate-decision"));
  if (entry.status === "rejected") info.append(make("span", "Отклонено вами", "candidate-decision rejected"));
  if (entry.basis === "derived") info.append(make("p", "Рассчитано по сведениям из документов", "micro"));
  info.append(provenance);
  if (entry.evidence?.length) info.append(detailSection("Источник", evidenceList(entry.evidence)));
  card.append(info, decisionActions(entry));
  return card;
}

function credentialCard(entry) {
  const fields = entry.fields;
  const card = candidateCard({ ...entry, value: "" });
  const detail = make("dl", undefined, "credential-details");
  for (const key of ["institution", "study_country", "field_of_study", "graduate_date", "training_duration_years", "ects_credits", "study_period", "course_description"]) {
    if (fields[key] === undefined) continue;
    const value = showField(key, fields[key]);
    const row = make("div");
    const shown = make("dd", value);
    if (entry.field_basis?.[key] === "user") shown.append(make("span", "Ваша правка", "origin-label user-origin"));
    else if (entry.field_basis?.[key] === "claim" && entry.formally_documented) shown.append(make("span", "Резюме", "origin-label"));
    row.append(make("dt", fieldLabels[key]), shown);
    detail.append(row);
  }
  if (entry.category === "incomplete") detail.prepend(make("p", "Незавершённое образование · без диплома", "origin-label"));
  if (fields.study_period && fields.training_duration_years === undefined && entry.duration_months) {
    const [low, high] = entry.duration_months;
    card.firstElementChild.append(make("p", `По указанным датам: ${low === high ? low : `${low}–${high}`} мес.`, "micro"));
  }
  card.querySelector(".fact-value").replaceWith(detail);
  return card;
}

let editing = null;

function fieldDefinition(entry, key) {
  if (key === "ects_credits") return { type: "number", min: 0.01, max: 1500, step: 0.01, label: fieldLabels[key] };
  const known = questionMeta.get(key);
  if (known && ["number", "enum"].includes(known.type)) return known;
  return { type: "text", label: fieldLabels[key] || entry.label };
}

function openEditor(entry) {
  const grid = element("edit-fields");
  grid.replaceChildren();
  const formValues = entry.fields || (entry.key ? { [entry.key]: entry.value } : entry);
  editing = { entry, controls: new Map() };
  for (const key of entry.editable_fields) {
    const id = `edit-${key}`;
    const spec = fieldDefinition(entry, key);
    const field = make("div", undefined, "question-field");
    const control = make(spec.type === "enum" ? "select" : "input", undefined, "form-control");
    const caption = fieldLabels[key] || entry.label;
    control.id = id;
    if (spec.type === "enum") {
      appendOption(control, "", "Выбрать значение");
      for (const value of spec.options) appendOption(control, value, spec.option_labels[value]);
    } else if (spec.type === "number") {
      control.type = "number";
      control.min = spec.min;
      control.max = spec.max;
      control.step = spec.step;
    } else {
      control.type = "text";
      control.maxLength = 240;
      if (["start", "end", "graduate_date", "birth_date"].includes(key)) {
        control.placeholder = key === "end" ? "ГГГГ-ММ-ДД или present" : "ГГГГ-ММ-ДД";
      } else if (key === "study_period") control.placeholder = "ГГГГ/ГГГГ";
    }
    const initial = formValues[key];
    control.value = initial ?? "";
    field.append(actionLabel(caption, id), control);
    if (entry.original && Object.hasOwn(entry.original, key)) {
      const original = entry.original[key];
      const restore = action(original == null ? "Убрать правку" : `Вернуть исходное значение (${displayValue(original)})`,
        "text-button restore-field", () => { control.value = original ?? ""; control.focus(); });
      field.append(restore);
    }
    editing.controls.set(key, { control, initial, spec });
    grid.append(field);
  }
  element("edit-error").hidden = true;
  element("edit-dialog").showModal();
}

async function saveCorrection(event) {
  event.preventDefault();
  const { entry, controls } = editing;
  const updates = {};
  for (const [key, { control, initial, spec }] of controls) {
    if (control.value === String(initial ?? "")) continue;
    const value = control.value.trim() === "" ? null : spec.type === "number" ? control.valueAsNumber : control.value.trim();
    updates[key] = value === entry.original?.[key] ? null : value;
  }
  if (!Object.keys(updates).length) {
    element("edit-dialog").close();
    return;
  }
  element("edit-save").disabled = true;
  const saved = await reviewPatch({ corrections: { [entry.id]: updates } });
  element("edit-save").disabled = false;
  if (saved) {
    element("edit-dialog").close();
    element(`candidate-${entry.id}`)?.focus({ preventScroll: true });
  } else {
    const error = element("edit-error");
    error.textContent = element("notice").textContent;
    error.hidden = false;
    notice("");
  }
}

function missingMonths(period) {
  const form = make("form", undefined, "months-form");
  form.append(make("p", "Уточните месяцы работы", "months-title"));
  const controls = make("div", undefined, "month-controls");
  const dateFormat = new Intl.DateTimeFormat("ru-RU", { month: "long", timeZone: "UTC" });
  for (const key of period.missing_months) {
    const select = make("select", undefined, "form-control");
    select.id = `month-${key}-${period.id}`;
    select.name = key;
    select.disabled = Boolean(interaction);
    appendOption(select, "", "Выбрать месяц");
    for (let month = 1; month <= 12; month++) {
      appendOption(select, String(month).padStart(2, "0"), dateFormat.format(new Date(Date.UTC(2020, month - 1))));
    }
    const row = make("div", undefined, "question-field");
    row.append(actionLabel(`${key === "start" ? "Начало" : "Окончание"} · ${period[key]}`, select.id), select);
    controls.append(row);
  }
  const submit = make("button", "Сохранить месяцы", "secondary-button");
  submit.type = "submit";
  submit.disabled = Boolean(interaction);
  form.append(controls, submit);
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const updates = Object.fromEntries([...new FormData(form)].filter(([, value]) => value)
      .map(([key, month]) => [key, `${period[key]}-${month}`]));
    if (Object.keys(updates).length) reviewPatch({ corrections: { [period.id]: updates } });
  });
  return form;
}

function periodCard(period, internship = false) {
  const dateRange = [period.start, displayValue(period.end)].filter(Boolean).join(" — ");
  const roles = period.roles?.join(" / ") || period.role;
  const card = candidateCard({ ...period, label: period.employer || "Период работы", value: [roles, dateRange].filter(Boolean).join(" · ") });
  if (period.status === "pending" && period.end === "present") {
    card.firstElementChild.append(make("p", "Подтвердите этот период, если работа продолжается.", "micro"));
  }
  if (!internship && period.status !== "rejected" && period.missing_months?.length) {
    card.firstElementChild.append(missingMonths(period));
  }
  if (!internship && period.status === "confirmed") {
    const filters = make("div", undefined, "period-uses");
    for (const [category, label] of [["future", "Опыт по предлагаемой работе в Германии"],
      ["it", "IT-профессия ISCO-08 133 или 25"], ["qualification", "Опыт по квалификации из диплома"]]) {
      const filter = make("div", undefined, "question-field");
      const field = make("select", undefined, "form-control");
      const fieldId = `relevance-${category}-${period.id}`;
      field.id = fieldId;
      filter.append(actionLabel(label, fieldId));
      appendOption(field, "", "Не знаю");
      appendOption(field, "true", "Да");
      appendOption(field, "false", "Нет");
      field.value = String((category === "future" ? period.relevant : period.uses?.[category]) ?? "");
      field.disabled = Boolean(interaction);
      field.addEventListener("change", () => {
        const data = { [period.id]: field.value === "" ? null : field.value === "true" };
        reviewPatch(category === "future" ? { relevance: data } : { experience_use: { [category]: data } });
      });
      filter.append(field);
      filters.append(filter);
    }
    card.firstElementChild.append(detailSection("Уточнить для визовых маршрутов", filters));
  }
  return card;
}

function renderProfile() {
  const summary = element("profile-summary");
  summary.replaceChildren();
  const candidates = (workspace.candidates || []).filter((item) => item.status !== "rejected");
  const credentials = (workspace.credentials || []).filter((item) => item.status !== "rejected");
  const conflicts = new Set((workspace.conflicts || []).flatMap((item) => item.candidate_ids));
  const visible = [];
  function addItem(title, values, entry, basis) {
    const row = make("div", undefined, "profile-item");
    if (entry?.category) row.dataset.credentialCategory = entry.category;
    const body = make("div");
    body.append(make("h3", title));
    const content = make("div", undefined, "profile-fields");
    for (const [label, value] of values) content.append(make("span", label ? `${label} — ${displayValue(value)}` : displayValue(value)));
    body.append(content);
    if (entry?.category === "incomplete") body.append(make("span", "Незавершённое образование · без диплома", "origin-label"));
    if (entry?.category === "course") body.append(make("span", "Профессиональный курс", "origin-label"));
    if (basis) body.append(make("span", { record: "Документ", claim: "Резюме", user: "Вы указали", mixed: "С учётом вашей правки" }[basis],
      ["user", "mixed"].includes(basis) ? "origin-label user-origin" : "origin-label"));
    row.append(body);
    if (entry?.editable_fields?.length) {
      const edit = action("Исправить", "text-button", () => openEditor(entry));
      edit.setAttribute("aria-label", `Исправить: ${title}`);
      edit.disabled = Boolean(interaction);
      row.append(edit);
    }
    summary.append(row);
    if (entry?.status === "pending" && !conflicts.has(entry.id)) visible.push(entry.id);
  }
  for (const entry of credentials) {
    const keys = ["institution", "field_of_study", "study_country", "graduate_date", "training_duration_years", "ects_credits"];
    if (["incomplete", "course"].includes(entry.category)) keys.push("study_period");
    const fields = keys
      .filter((key) => entry.fields[key] !== undefined)
      .map((key) => [fieldLabels[key], showField(key, entry.fields[key])]);
    addItem(entry.fields.qualification_name || "Образование", fields, entry, entry.original ? "mixed" : entry.formally_documented ? "record" : "claim");
  }
  for (const [key, title] of [["english_level", "Английский"], ["german_level", "Немецкий"],
    ["gross_annual_salary_eur", "Годовая зарплата"], ["job_title", "Предлагаемая должность"]]) {
    if (hasUsableAnswer(key)) {
      addItem(title, [["", showField(key, workspace.answers[key])]], null, "user");
      continue;
    }
    const records = candidates.filter((item) => item.key === key);
    if (records.length === 1) {
      const item = records[0];
      addItem(title, [["", showField(key, item.value)]], item, item.basis === "user" ? "user" : item.evidence.some((source) => source.level === "record") ? "record" : "claim");
    } else if (records.length > 1) addItem(title, [["", "Сверьте разные значения в источниках"]]);
  }
  const experience = workspace.experience || {};
  if (experience.periods?.length) {
    addItem("Опыт работы", [["Периоды", experience.periods.length], ["Учтено полных месяцев", experience.total_months],
      ["Из них по справкам работодателей", experience.documented_months ?? 0]]);
  }
  if (visible.length) {
    const controls = make("div", undefined, "profile-actions");
    const confirm = action("Подтвердить показанные сведения", "secondary-button", () =>
      reviewPatch({ decisions: Object.fromEntries(visible.map((id) => [id, "confirmed"])) }));
    confirm.disabled = Boolean(interaction);
    controls.append(confirm);
    summary.append(controls);
  }
  if (!summary.childElementCount) summary.append(make("p", "Основные сведения появятся после анализа документов.", "muted"));
}

function renderReview() {
  const candidates = workspace.candidates || [];
  const credentials = workspace.credentials || [];
  const internships = workspace.internships || [];
  renderProfile();
  const goal = questionMeta.get("visa_goal");
  if (goal) element("profile-goal").replaceChildren(questionField(goal));
  const candidateList = element("candidate-list");
  candidateList.replaceChildren(...candidates.map(candidateCard));
  if (!candidates.length && !credentials.length && !internships.length && !workspace.experience?.periods?.length) {
    candidateList.append(make("p", "Подтверждаемых сведений пока нет. Дополните профиль ответами ниже или добавьте другие документы.", "muted"));
  }
  element("conflict-list").replaceChildren(...(workspace.conflicts || []).map((conflict) => {
    const message = make("p", `Разные сведения: ${conflict.label}. Сверьте источники и выберите верное значение.`, "notice");
    message.dataset.tone = "warning";
    return message;
  }));
  const conflicting = new Set((workspace.conflicts || []).flatMap((item) => item.candidate_ids));
  const reviewable = candidates.filter((item) => item.status === "pending" && !conflicting.has(item.id));
  const bulk = element("bulk-review");
  bulk.hidden = reviewable.length < 2;
  bulk.replaceChildren();
  if (!bulk.hidden) {
    const confirm = action(`Подтвердить сверенные поля (${reviewable.length})`, "secondary-button", () =>
      reviewPatch({ decisions: Object.fromEntries(reviewable.map((item) => [item.id, "confirmed"])) }));
    confirm.disabled = Boolean(interaction);
    bulk.append(confirm);
  }
  const education = credentials.filter((item) => item.category !== "course");
  const courses = credentials.filter((item) => item.category === "course");
  for (const [section, entries, card] of [["education", education, credentialCard], ["course", courses, credentialCard],
    ["internship", internships, (entry) => periodCard(entry, true)]]) {
    element(`${section}-section`).hidden = !entries.length;
    element(`${section}-list`).replaceChildren(...entries.map(card));
  }
  renderQuestions();
  const experience = workspace.experience;
  const periods = experience?.periods || [];
  element("experience-section").hidden = !periods.length;
  const experienceList = element("experience-list");
  experienceList.replaceChildren();
  if (periods.length) {
    experienceList.append(make("p", `Учтено полных месяцев: ${number.format(experience.total_months || 0)}`, "experience-total"));
    if (periods.some((period) => period.status !== "rejected" && period.missing_months?.length)) {
      experienceList.append(make("p", "Пока месяцы неизвестны, расчёт использует минимальный подтверждаемый срок.", "micro"));
    }
    experienceList.append(...periods.map((period) => periodCard(period)));
  }
  element("analysis-summary").replaceChildren(...workspace.documents.map((document) => fileRow(document, false)));
  element("analysis-details").hidden = !workspace.documents.length;
  if (!candidates.length && workspace.documents.some((document) => document.error || document.warnings?.length)) {
    element("analysis-details").open = true;
  }
  element("review-back").disabled = Boolean(interaction);
  element("review-next").disabled = Boolean(interaction);
}

function actionLabel(text, id) {
  const label = make("label", text);
  label.htmlFor = id;
  return label;
}

function appendOption(select, value, text) {
  const option = make("option", text);
  option.value = value;
  select.append(option);
}

function questionField(question, requirement) {
  const field = make("div", undefined, "question-field");
  const id = `question-${question.key}`;
  const isSelect = ["boolean", "enum", "select"].includes(question.type);
  const control = make(isSelect ? "select" : "input", undefined, "form-control");
  control.id = id;
  control.name = question.key;
  control.disabled = Boolean(interaction);
  if (isSelect) {
    appendOption(control, "", question.key === "visa_goal" ? "Определить автоматически" : "Не знаю");
    const options = question.type === "boolean" ? ["true", "false"] : question.options || [];
    for (const option of options) {
      const labels = question.type === "boolean" ? { true: "Да", false: "Нет" } : question.option_labels || {};
      appendOption(control, option, labels[option] || option);
    }
  } else {
    control.type = question.type === "number" ? "number" : "text";
    for (const attribute of ["min", "max", "step"]) {
      if (question[attribute] !== undefined) control[attribute] = question[attribute];
    }
  }
  const value = answerDraft.has(question.key) ? answerDraft.get(question.key) : workspace.answers?.[question.key];
  control.value = value ?? "";
  control.addEventListener("input", () => {
    let value = control.value;
    if (value === "") value = null;
    else if (question.type === "number") value = control.valueAsNumber;
    else if (question.type === "boolean") value = value === "true";
    answerDraft.set(question.key, value);
    element("question-feedback").textContent = "";
  });
  field.append(actionLabel(plainQuestions[question.key] || question.label, id), control);
  if (plainQuestions[question.key] || requirement) {
    const help = make("div");
    if (plainQuestions[question.key]) help.append(make("p", question.label));
    if (requirement?.detail) help.append(make("p", requirement.detail));
    if (requirement) addSource(help, requirement);
    const details = detailSection("Что имеется в виду?", help);
    details.className = "question-help";
    field.append(details);
  }
  if (Object.hasOwn(workspace.answers || {}, question.key)) {
    field.append(make("span", "Ваш ответ", "origin-label user-origin"));
  } else if (["german_level", "english_level"].includes(question.key)) {
    const claim = workspace.candidates?.find((item) => item.key === question.key && item.status !== "rejected");
    if (claim) field.append(make("small", `Указано при проверке: ${showField(question.key, claim.value)}.`, "micro"));
  }
  return field;
}

function promisingRoutes(assessment) {
  return (assessment.routes || []).slice(0, 3);
}

function relevantQuestions(assessment) {
  const routes = promisingRoutes(assessment).filter((route) => route.status === "needs_information");
  if (assessment.scope === "outside_scope") return [];
  if (assessment.scope === "unknown") return (assessment.scope_questions || []).map((question) => [question, null]);
  const questions = new Map();
  const gateways = new Set(["job_offer", "training_offer", "admission", "recognition_measure"]);
  for (const route of routes) {
    const requirements = route.requirements || [];
    const gate = (route.next_questions || []).find((question) => gateways.has(question.key));
    const ordered = gate ? [gate] : route.questions || [];
    const dependencies = new Set(requirements.filter((item) => item.status === "unknown" && !item.authority_review)
      .flatMap((item) => item.question_keys || []));
    for (const question of ordered) {
      if (!dependencies.has(question.key) || questions.has(question.key)) continue;
      const requirement = requirements.find((item) => item.question_keys?.includes(question.key));
      questions.set(question.key, [question, requirement]);
    }
  }
  return [...questions.values()];
}

function renderQuestions() {
  const assessment = workspace.assessment || {};
  const resolved = new Set(workspace.resolved_fields || []);
  const saved = new Set(Object.keys(workspace.answers || {}));
  const pending = relevantQuestions(assessment).filter(([question]) => !resolved.has(question.key) &&
    !workspace.pending_fields?.[question.key]?.length);
  const items = new Map(pending.map(([q, requirement]) => [q.key, questionField(q, requirement)]));
  for (const key of answerDraft.keys()) {
    if (key !== "visa_goal" && !saved.has(key) && !items.has(key) && questionMeta.has(key)) items.set(key, questionField(questionMeta.get(key)));
  }
  const main = element("question-list");
  main.replaceChildren(...[...items.values()].slice(0, 6));
  const extras = element("question-groups");
  extras.replaceChildren();
  const optional = [...items.values()].slice(6);
  const savedFields = [...saved].filter((key) => key !== "visa_goal" && questionMeta.has(key)).map((key) => questionField(questionMeta.get(key)));
  for (const [id, label, fields] of [["relevant", "Другие уточнения по этим маршрутам", optional],
    ["saved", "Ваши ответы", savedFields]]) {
    if (!fields.length) continue;
    const grid = make("div", undefined, "questions-grid");
    grid.append(...fields);
    const group = detailSection(label, grid, openQuestionGroups.has(id));
    group.id = "questions-" + id;
    group.classList.add("question-group");
    group.addEventListener("toggle", () => {
      if (!group.isConnected) return;
      if (group.open) openQuestionGroups.add(id);
      else openQuestionGroups.delete(id);
    });
    extras.append(group);
  }
  const hasQuestions = Boolean(items.size);
  element("question-heading").hidden = !hasQuestions;
  element("questions-section").hidden = !hasQuestions && !savedFields.length;
  element("question-actions").hidden = !hasQuestions && !savedFields.length;
  element("question-actions").querySelector("button").disabled = Boolean(interaction);
}

function officialLink(value, title, checkedOn) {
  if (!value || typeof value !== "string") return null;
  let url;
  try {
    url = new URL(value);
  } catch {
    return null;
  }
  if (url.protocol !== "https:" || url.username || url.password ||
    !officialDomains.some((domain) => url.hostname === domain || url.hostname.endsWith(`.${domain}`))) return null;
  const link = make("a", title || "Официальный источник", "source-link");
  link.href = url.href;
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  const group = make("div");
  group.append(link);
  if (checkedOn) group.append(make("span", ` · проверено ${checkedOn}`, "micro"));
  return group;
}

function addSource(container, entry) {
  const source = officialLink(entry.source || entry.url, entry.source_title, entry.checked_on);
  if (source) container.append(source);
}

function detailSection(label, contents, open = false) {
  const details = make("details", undefined, "disclosure");
  details.open = open;
  details.append(make("summary", label), contents);
  return details;
}

function requirementList(requirements) {
  const list = make("ul", undefined, "requirement-list");
  for (const requirement of requirements) {
    const row = make("li");
    const header = make("div", undefined, "requirement-head");
    header.append(make("strong", requirement.label), statusLabel(requirement.status, requirementStates));
    row.append(header);
    if (requirement.detail) row.append(make("p", requirement.detail));
    if (requirement.document) row.append(make("p", requirement.document, "micro"));
    if (requirement.authority_review) row.append(make("p", "Окончательно проверяет ведомство", "micro"));
    addSource(row, requirement);
    list.append(row);
  }
  return list;
}

function routeCosts(costs) {
  const list = make("ul", undefined, "requirement-list");
  for (const cost of costs) {
    const row = make("li");
    let amount = "";
    if (typeof cost.amount_eur === "number") {
      amount = ` — ${number.format(cost.amount_eur)}`;
      if (typeof cost.amount_max_eur === "number") amount += `–${number.format(cost.amount_max_eur)}`;
      amount += " €";
    }
    row.append(make("strong", cost.label + amount));
    if (cost.detail) row.append(make("p", cost.detail));
    addSource(row, cost);
    list.append(row);
  }
  return list;
}

function pointRange(minimum, maximum) {
  return minimum === maximum ? number.format(minimum) : `${number.format(minimum)}–${number.format(maximum)}`;
}

function pointsDetails(points) {
  const content = make("div");
  const list = make("ul", undefined, "requirement-list");
  for (const criterion of points.items || []) {
    const item = make("li");
    if (criterion.language_key) {
      item.dataset.language = criterion.language_key;
      const candidates = (workspace.candidates || []).filter((entry) => entry.key === criterion.language_key && entry.status !== "rejected" && isLanguageLevel(entry.value));
      const level = criterion.language_level;
      const cvLevel = candidates.length === 1 ? candidates[0].value : null;
      item.append(make("strong", criterion.label));
      if (isLanguageLevel(level)) item.append(make("p", `Уровень в расчёте: ${showField(criterion.language_key, level)}`));
      else if (cvLevel) item.append(make("p", `Уровень в профиле: ${showField(criterion.language_key, cvLevel)}`));
      item.append(make("p", `Баллы: ${pointRange(criterion.min, criterion.max)}`));
    } else item.append(make("strong", `${criterion.label} — ${pointRange(criterion.min, criterion.max)}`));
    addSource(item, criterion);
    list.append(item);
  }
  if (points.experience_conflict) content.append(make("p", "Проверьте указанные годы работы за последние 5 и 7 лет.", "muted"));
  content.append(list);
  return detailSection(`Баллы Chancenkarte: ${pointRange(points.min, points.max)} из необходимых ${points.required}`, content);
}

function conditionTitle(label) {
  return label.replace(/\s*\([^)]*(?:§|ISCO|ISCED|BeschV|EQF)[^)]*\)/giu, "")
    .replace(/квалификационн(?:ые|ых) меры/giu, "обучение или экзамен для признания диплома");
}

function routeCard(route, index, points) {
  const card = make("article", undefined, "route-card surface");
  card.dataset.routeId = route.id;
  const header = make("div", undefined, "route-header");
  const title = make("div", undefined, "route-title");
  title.append(make("h3", conditionTitle(route.title)));
  if (route.status_detail) title.append(make("p", route.status_detail, "muted"));
  header.append(title, statusLabel(route.status, routeStates));
  card.append(header);
  const missing = (route.requirements || []).filter((item) => !item.authority_review && ["unknown", "unmet"].includes(item.status));
  if (index >= 0 && missing.length) {
    const gap = make("div", undefined, "route-gaps");
    const list = make("ul");
    for (const item of missing) {
      const label = conditionTitle(item.label);
      list.append(make("li", item.status === "unmet" ? `${label} — условие не выполнено` : label));
    }
    gap.append(make("strong", "Чего не хватает"), list);
    card.append(gap);
  }
  if (route.steps?.length) {
    const list = make("ol");
    for (const step of route.steps) list.append(make("li", conditionTitle(step)));
    if (index > 0) card.append(make("p", conditionTitle(route.steps[0]), "micro route-first-step"));
    card.append(detailSection("План действий", list, index === 0));
  }
  if (route.id === "opportunity_points" && points) card.append(pointsDetails(points));
  if (route.requirements?.length) {
    const details = make("div");
    details.append(requirementList(route.requirements));
    addSource(details, route);
    card.append(detailSection("Требования и источники", details));
  }
  if (route.documents?.length) card.append(detailSection("Документы", requirementList(route.documents)));
  if (route.costs?.length) card.append(detailSection("Расходы и подтверждение средств", routeCosts(route.costs)));
  const actionable = new Set(relevantQuestions(workspace.assessment || {}).map(([question]) => question.key));
  if (index >= 0 && route.questions?.some((question) => actionable.has(question.key))) {
    const clarify = action("Уточнить сведения", "text-button standalone-actions", () => {
      goTo("review");
      const field = route.questions.map(({ key }) => element(`question-${key}`)).find(Boolean);
      const group = field?.closest("details");
      if (group) group.open = true;
      (field || element("review-title")).focus();
    });
    card.append(clarify);
  }
  return card;
}

function renderThresholds(schedule) {
  const details = element("threshold-schedule");
  details.replaceChildren(make("summary", "Пороги по датам"));
  const euro = (value) => `${number.format(value)} €`;
  for (const entry of schedule || []) {
    const [standard, reduced, experience, pension] = entry.annual_eur.map(euro);
    const dateRange = make("h4", `${entry.from} — ${entry.through}`);
    const prefix = entry.verified ? "В год" : "Расчёт на год по одобренной базе, публикация ещё не подтверждена";
    const salaries = make("p", `${prefix}. Blue Card — ${standard} / ${reduced} (пониженный). По опыту — ${experience}. Порог для применимых случаев с 45 лет — ${pension}.`);
    const funds = entry.monthly_eur?.map(euro);
    details.append(dateRange, salaries, make("p", funds ?
      `В месяц. Chancenkarte и поиск Ausbildung — ${funds[0]}. Учёба в вузе — ${funds[1]}.` :
      "Суммы для подтверждения средств на проживание на 2027 год не проверены."));
    addSource(details, entry);
  }
}

function renderResults() {
  const assessment = workspace.assessment || {};
  element("assessment-note").textContent = assessment.checked_on ?
    `Официальные требования проверены ${assessment.checked_on}.` :
    "Предварительная оценка по вашим сведениям.";
  element("scope-note").textContent = assessment.scope_label || "";
  element("scope-note").hidden = !assessment.scope_label || assessment.scope === "within_scope";
  renderThresholds(assessment.threshold_schedule);
  const routes = assessment.routes || [];
  const primary = promisingRoutes(assessment);
  const suggested = new Set(primary.map((route) => route.id));
  const list = element("route-list");
  const remaining = routes.filter((route) => !suggested.has(route.id));
  list.replaceChildren(...primary.map((route, index) => routeCard(route, index, assessment.opportunity_points)));
  if (remaining.length) {
    const alternatives = make("div", undefined, "route-list");
    alternatives.append(...remaining.map((route) => routeCard(route, -1, assessment.opportunity_points)));
    const more = detailSection(`Остальные маршруты (${remaining.length})`, alternatives, openRouteList);
    more.id = "other-routes";
    more.classList.add("alternate-routes");
    more.addEventListener("toggle", () => {
      if (!printing && more.isConnected) openRouteList = more.open;
    });
    list.append(more);
  }
  if (!routes.length) element("route-list").append(make("p", "Маршруты недоступны для этого набора сведений.", "muted"));
  const sources = [];
  for (const entry of assessment.official_links || []) {
    const link = officialLink(entry.url, entry.label, entry.checked_on);
    if (link) {
      const item = make("li");
      item.append(link);
      sources.push(item);
    }
  }
  element("source-list").replaceChildren(...sources);
  element("sources-section").hidden = !sources.length;
  element("pdf").disabled = !routes.length || exportingPdf;
}

function render() {
  renderSteps();
  const somethingToReset = workspace.documents.length || Object.keys(workspace.answers || {}).length;
  element("reset").disabled = !loaded || !somethingToReset || Boolean(interaction) || workspace.busy;
  if (currentStep === "upload") renderUpload();
  else if (currentStep === "analysis") renderAnalysis();
  else if (currentStep === "review") renderReview();
  else if (currentStep === "results") renderResults();
}

async function downloadPdf() {
  if (exportingPdf) return;
  exportingPdf = true;
  element("pdf").disabled = true;
  notice("");
  const format = element("pdf-format").value;
  try {
    const response = await fetch(`/api/report.pdf?format=${encodeURIComponent(format)}`, { cache: "no-store" });
    if (!response.ok) {
      const error = await response.json().catch(() => null);
      throw new Error(typeof error?.detail === "string" ? error.detail : "Не удалось сформировать PDF.");
    }
    const url = URL.createObjectURL(await response.blob());
    const link = make("a");
    link.href = url;
    link.download = `Germany-Visa-AI-${format}.pdf`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch (error) {
    notice(error.message, "error");
  } finally {
    exportingPdf = false;
    element("pdf").disabled = !(workspace.assessment?.routes?.length);
  }
}

async function mutate(path, options) {
  if (interaction || workspace.busy) return false;
  interaction = "update";
  notice("");
  render();
  try {
    setWorkspace(await request(path, options));
    return true;
  } catch (error) {
    notice(error.message, "error");
    return false;
  } finally {
    interaction = null;
    render();
  }
}

async function addFiles(files) {
  if (!files.length || interaction || workspace.busy || !workspace.can_upload) return;
  interaction = "files";
  notice("");
  render();
  const errors = [];
  for (const [index, file] of files.entries()) {
    element("upload-status").textContent = `Добавление файла ${index + 1} из ${files.length}`;
    try {
      setWorkspace(await request("/api/documents", {
        method: "POST",
        headers: {
          "Content-Type": "application/octet-stream",
          "X-Document-Name": encodeURIComponent(file.name),
        },
        body: file,
      }));
    } catch (error) {
      errors.push(`${file.name} — ${error.message}`);
    }
  }
  resultsVisited = false;
  interaction = null;
  if (errors.length) notice(errors.join("\n"), "error");
  render();
}

function schedulePoll(delay = 900) {
  clearTimeout(pollTimer);
  pollTimer = setTimeout(poll, delay);
}

async function poll() {
  try {
    setWorkspace(await request("/api/workspace"));
    pollErrors = 0;
    notice("");
    if (workspace.busy) schedulePoll();
    else if (currentStep === "analysis" && reviewAvailable()) {
      goTo("review", "replace");
      return;
    }
    render();
  } catch (error) {
    pollErrors += 1;
    notice(`Не удалось обновить состояние анализа. Повторяем запрос. ${error.message}`, "warning");
    schedulePoll(Math.min(2500 * pollErrors, 12_000));
  }
}

async function analyze() {
  if (interaction || workspace.busy) return;
  if (!workspace.documents.some((document) => document.status === "ready")) {
    goTo("review");
    return;
  }
  interaction = "analysis";
  resultsVisited = false;
  notice("");
  goTo("analysis");
  try {
    setWorkspace(await request("/api/analyze", { method: "POST" }));
    interaction = null;
    if (workspace.busy) schedulePoll();
    else if (reviewAvailable()) goTo("review");
    else goTo("upload");
  } catch (error) {
    interaction = null;
    goTo("upload");
    notice(error.message, "error");
  }
  render();
}

async function saveAnswers() {
  if (!answerDraft.size) return true;
  const fields = [...answerDraft.keys()];
  for (const key of fields) {
    const question = questionMeta.get(key);
    const value = answerDraft.get(key);
    if (question?.type === "number" && value !== null &&
      (!Number.isFinite(value) || (question.min !== undefined && value < question.min) ||
        (question.max !== undefined && value > question.max))) {
      notice(`Проверьте значение в вопросе «${question.label}».`, "error");
      return false;
    }
  }
  const ok = await reviewPatch({ answers: Object.fromEntries(answerDraft) });
  if (ok) {
    for (const key of fields) answerDraft.delete(key);
    render();
    element("question-feedback").textContent = "Ответы сохранены";
  }
  return ok;
}

async function openResults() {
  if (!element("question-form").reportValidity() || !(await saveAnswers())) return;
  resultsVisited = true;
  goTo("results");
}

async function initialize() {
  try {
    setWorkspace(await request("/api/workspace"));
    loaded = true;
    if (workspace.busy) {
      currentStep = "analysis";
      schedulePoll();
    } else if (reviewAvailable() && !workspace.documents.some((document) => document.status === "ready")) {
      currentStep = "review";
    }
  } catch (error) {
    notice(`Не удалось открыть рабочее пространство. ${error.message} Обновите страницу.`, "error");
  }
  render();
  history.replaceState({ visaStep: currentStep }, "");
}

window.addEventListener("popstate", (event) => {
  const step = event.state?.visaStep;
  if (step && !interaction && stepAvailable(step)) goTo(step, "skip");
});

element("file-input").addEventListener("change", (event) => {
  const input = event.currentTarget;
  const files = Array.from(input.files || []);
  input.value = "";
  addFiles(files);
});
const drop = element("drop-zone");
drop.addEventListener("dragover", (event) => {
  event.preventDefault();
  if (!element("file-input").disabled) drop.classList.add("dragging");
});
drop.addEventListener("dragleave", (event) => {
  if (!drop.contains(event.relatedTarget)) drop.classList.remove("dragging");
});
drop.addEventListener("drop", (event) => {
  event.preventDefault();
  drop.classList.remove("dragging");
  addFiles(Array.from(event.dataTransfer?.files || []));
});
document.addEventListener("dragover", (event) => {
  if (Array.from(event.dataTransfer?.types || []).includes("Files")) event.preventDefault();
});
document.addEventListener("drop", (event) => {
  if (event.dataTransfer?.files?.length) event.preventDefault();
});

for (const button of document.querySelectorAll("#steps button")) {
  button.addEventListener("click", () => {
    if (button.dataset.step === "results" && currentStep === "review") openResults();
    else goTo(button.dataset.step);
  });
}
element("analyze").addEventListener("click", analyze);
element("analysis-back").addEventListener("click", () => goTo("upload"));
element("analysis-next").addEventListener("click", () => goTo("review"));
element("review-back").addEventListener("click", () => goTo("upload"));
element("review-next").addEventListener("click", openResults);
element("results-back").addEventListener("click", () => goTo("review"));
element("question-form").addEventListener("submit", (event) => {
  event.preventDefault();
  saveAnswers();
});
element("edit-form").addEventListener("submit", saveCorrection);
element("edit-cancel").addEventListener("click", () => element("edit-dialog").close());
element("edit-dialog").addEventListener("close", () => { editing = null; });
element("pdf").addEventListener("click", downloadPdf);
let closedDetails = [];
let printing = false;
window.addEventListener("beforeprint", () => {
  printing = true;
  closedDetails = [...document.querySelectorAll("#results-panel details:not([open])")];
  for (const details of closedDetails) details.open = true;
});
window.addEventListener("afterprint", () => {
  for (const details of closedDetails) details.open = false;
  closedDetails = [];
  printing = false;
});

const resetDialog = element("reset-dialog");
element("reset").addEventListener("click", () => {
  resetDialog.returnValue = "";
  resetDialog.showModal();
});
resetDialog.addEventListener("close", async () => {
  if (resetDialog.returnValue !== "reset") return;
  if (!(await mutate("/api/workspace", { method: "DELETE" }))) return;
  answerDraft.clear();
  element("question-feedback").textContent = "";
  questionMeta.clear();
  openQuestionGroups.clear();
  openRouteList = false;
  resultsVisited = false;
  goTo("upload");
});

initialize();
