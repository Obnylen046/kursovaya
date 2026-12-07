"use strict";

const byId = (id) => document.getElementById(id);
const demo = [
  ["volume", 10, "Повернуть регулятор громкости"],
  ["menu", 10, "Нажать MENU"],
  ["menu", 10, "Повторить пакет MENU до отпускания"],
  ["release", 10, "Отпустить MENU"],
  ["lost", 10, "Потерять изображение новой системы"],
  ["tick", 30, "Дождаться автоматического возврата"],
  ["menu", 10, "Открыть штатное меню"],
];
const signalNames = {menu: "MENU", volume: "Громкость", confirm: "Подтверждение", power: "Питание"};
const valueNames = {press: "нажатие", release: "отпускание", hold: "удержание", off: "выкл.", acc: "ACC"};
let input = [];
let report;
let demoIndex = 0;
let busy = false;
let profile = null;

function glow(id, enabled) {
  const item = byId(id);
  item.classList.remove("active");
  if (enabled) {
    // Restart the signal animation when consecutive messages use the same line.
    void item.offsetWidth;
    item.classList.add("active");
  }
}

function renderFields(packet) {
  const fields = byId("packet-fields");
  fields.replaceChildren();
  if (!packet) return;
  const bytes = packet.split(" ");
  for (const [name, value] of [
    ["Источник", bytes[0]], ["Длина", bytes[1]], ["Адресат", bytes[2]],
    ["Данные", bytes.slice(3, -1).join(" ")], ["XOR", bytes.at(-1)],
  ]) {
    const group = document.createElement("div");
    const key = document.createElement("dt");
    const data = document.createElement("dd");
    key.textContent = name;
    data.textContent = value;
    group.append(key, data);
    fields.append(group);
  }
}

function renderStep(index) {
  const trace = report.stateful.trace;
  const step = trace[index];
  const live = trace.at(-1);
  const {receiver, display_state: display, path, frame, event} = step;
  for (const item of byId("step-list").querySelectorAll("button")) {
    if (Number(item.dataset.index) === index) item.setAttribute("aria-current", "step");
    else item.removeAttribute("aria-current");
  }
  byId("bench-clock").textContent = step.at_ms + " модельных мс";
  byId("selected-step").textContent = step.input;
  byId("gateway-module").dataset.path = path;
  byId("gateway-decision").textContent = step.decision;
  byId("rx-power").textContent = receiver.powered ? "Включено" : "Выключено";
  byId("rx-volume").textContent = receiver.volume;
  byId("rx-menus").textContent = receiver.menus;
  byId("rx-confirms").textContent = receiver.confirmations;
  byId("factory-state").textContent = "Открытий меню: " + display.factory_menus;
  let selection = "Выбрана штатная система";
  if (display.switch_at_ms !== null) selection = "Ожидание до " + display.switch_at_ms + " мс";
  else if (display.selected === "donor") selection = "Выбрана новая система";
  else if (display.returned_at_ms !== null) selection = "Возврат к штатной системе на " + display.returned_at_ms + " мс";
  byId("selector-state").textContent = selection;
  byId("monitor-state").textContent = step.view;
  byId("monitor-state").dataset.blank = step.view === "Пустой экран";
  byId("acc").dataset.action = live.receiver.powered ? "acc_off" : "acc_on";
  byId("acc").textContent = live.receiver.powered ? "Выключить ACC" : "Включить ACC";
  glow("panel-wire", Boolean(step.packet) && path !== "factory");
  glow("stock-wire", path === "factory");
  glow("can-wire", Boolean(frame));
  glow("receiver-module", Boolean(frame) && display.available);
  glow("factory-module", path === "factory");
  glow("factory-video", display.selected === "factory");
  glow("donor-video", display.selected === "donor" && display.available);
  glow("screen-output", step.view !== "Пустой экран");
  renderFields(step.packet);
  byId("event-token").textContent = event
    ? (signalNames[event.signal] ?? event.signal) + " · " + (valueNames[event.value] ?? event.value)
    : step.packet ? "Пакет не распознан" : "Событие модели";
  byId("wire-frame").textContent = frame ? "CAN 0x" + frame.id + " / " + frame.data : "Кадра CAN нет";
}

function renderReport() {
  const trace = report.stateful.trace;
  const list = byId("step-list");
  list.replaceChildren();
  trace.forEach((step, index) => {
    if (index < 2) return;
    const li = document.createElement("li");
    const button = document.createElement("button");
    button.className = "quiet";
    button.dataset.index = index;
    button.textContent = step.at_ms + " мс   " + step.input;
    button.addEventListener("click", () => renderStep(index));
    li.append(button);
    list.append(li);
  });
  renderStep(trace.length - 1);
  list.scrollTop = list.scrollHeight;
  byId("next-hint").textContent = demo[demoIndex]?.[2] ?? "Сценарий завершён. Можно продолжить вручную или сбросить стенд.";
}

function controls() {
  for (const button of document.querySelectorAll("[data-action]")) {
    button.disabled = busy || !report || input.length >= 80;
  }
  byId("next-step").disabled = busy || !report || demoIndex >= demo.length || input.length >= 80;
  byId("reset-bench").disabled = busy;
  byId("save-trace").disabled = busy || !report;
  byId("load-profile").disabled = busy;
  byId("save-profile").disabled = busy;
  byId("factory-profile").disabled = busy;
}

function showError(error) {
  byId("bench-error").textContent = error.message;
  byId("bench-error").hidden = false;
}

async function evaluate(sequence, nextIndex, candidate = profile) {
  if (busy) return;
  busy = true;
  controls();
  byId("bench-error").hidden = true;
  try {
    const response = await fetch("/api/integration", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({case: "interactive", steps: sequence, profile: candidate, settings: {
        destination: "infotainment", actions: ["menu", "volume", "confirm"], timeout_ms: 200, return_delay_ms: 25,
      }}),
    });
    const data = await response.json();
    if (!response.ok) throw Error(data.error);
    input = sequence;
    demoIndex = nextIndex;
    profile = candidate;
    report = data;
    renderReport();
  } catch (error) {
    showError(error);
  } finally {
    busy = false;
    controls();
  }
}

function append(action, delta, nextIndex) {
  const at_ms = (input.at(-1)?.at_ms ?? 0) + delta;
  return evaluate([...input, {action, at_ms}], nextIndex);
}

document.querySelectorAll("[data-action]").forEach((button) => button.addEventListener("click", () =>
  append(button.dataset.action, Number(button.dataset.delay ?? 10), demoIndex)));
byId("next-step").addEventListener("click", () => {
  const [action, delta] = demo[demoIndex];
  append(action, delta, demoIndex + 1);
});
byId("reset-bench").addEventListener("click", () => evaluate([], 0));
async function save(name, data) {
  const content = JSON.stringify(data, null, 2) + "\n";
  try {
    if (window.saveGatewayReport) {
      await window.saveGatewayReport(name, content);
      return;
    }
    const url = URL.createObjectURL(new Blob([content], {type: "application/json"}));
    const link = document.createElement("a");
    link.href = url;
    link.download = name;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch (error) {
    showError(error);
  }
}
byId("save-trace").addEventListener("click", () => save("gateway-interactive-run.json", {input, profile, report}));
byId("load-profile").addEventListener("change", async (event) => {
  const file = event.target.files[0];
  if (!file) return;
  try {
    if (file.size > 180 * 1024) throw Error("Файл профиля слишком велик.");
    const candidate = JSON.parse(await file.text());
    if (!candidate || typeof candidate !== "object" || Array.isArray(candidate)) {
      throw Error("Файл профиля должен содержать объект JSON.");
    }
    await evaluate([], 0, candidate);
  } catch (error) {
    showError(error);
  } finally {
    event.target.value = "";
  }
});
byId("factory-profile").addEventListener("click", () => evaluate([], 0, null));
byId("save-profile").addEventListener("click", async () => {
  try {
    const response = profile ? null : await fetch("/api/gateway-profile");
    if (response && !response.ok) throw Error("Не удалось прочитать встроенный профиль.");
    await save("portable-ibus-can.json", profile ?? await response.json());
  } catch (error) {
    showError(error);
  }
});
evaluate([], 0);
