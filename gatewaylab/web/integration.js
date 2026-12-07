"use strict";

const form = document.querySelector("#experiment");
const scenario = form.elements.case;
const returnDelay = form.elements.return_delay;
const button = document.querySelector("#run-experiment");
const alert = document.querySelector("#experiment-error");
const result = document.querySelector("#experiment-result");
const origins = {
  archive: "Запись E39", setup: "Начальное условие",
  injected: "Внесено на стенде", synthetic: "Учебный сценарий", display: "Событие модели",
  display_probe: "Проверка после отказа",
};

function cell(value, detail) {
  const node = document.createElement("td");
  node.textContent = value;
  if (detail) {
    const code = document.createElement("code");
    code.textContent = detail;
    node.append(code);
  }
  return node;
}

function row(...cells) {
  const node = document.createElement("tr");
  node.append(...cells);
  return node;
}

function setControls() {
  const fallback = scenario.value === "display_fallback";
  form.querySelector("fieldset").disabled = fallback;
  form.elements.timeout.disabled = fallback;
  returnDelay.disabled = !fallback;
  document.querySelector("#input-source").textContent = scenario.value.startsWith("archive") ?
    "Запись I-Bus E39" : "Модель панели E46";
  alert.hidden = result.hidden = true;
}

function render({direct, stateful, recording, case: caseName, return_delay_ms: returnDelayMs}) {
  const fallback = caseName === "display_fallback";
  document.querySelector("#recording-note").hidden = !recording;
  if (recording) document.querySelector("#recording-source").href = recording.url;
  document.querySelector("#experiment-title").textContent = fallback ?
    "Что увидит водитель при первом нажатии после отказа" : "Что произошло с мультимедиа";
  document.querySelector("#driver-outcome").hidden = !fallback;
  if (fallback) {
    document.querySelector("#driver-fallback .node-type").textContent =
      "Автовозврат через " + returnDelayMs + " мс";
    for (const [id, report] of [["#driver-direct", direct], ["#driver-fallback", stateful]]) {
      document.querySelector(id + " strong").textContent = report.display.first_menu_view_after_loss;
    }
  }
  for (const header of document.querySelectorAll("[data-mode]")) {
    header.textContent = header.dataset.mode === "direct" ?
      (fallback ? "Без автовозврата" : "Таблица команд") :
      (fallback ? "С автовозвратом" : "Шлюз с состоянием");
  }
  const indicators = fallback ? [
    ["Пустой экран, модельных мс", "blank_ms"],
    ["Обработанные нажатия MENU в штатном режиме", "factory_menus"],
  ] : [
    ["Громкость", "volume"],
    ["Команды MENU приняты", "menus"],
    ["Подтверждения приняты", "confirmations"],
    ["Команды проигнорированы блоком", "ignored"],
  ];
  const group = fallback ? "display" : "receiver";
  document.querySelector("#receiver-outcome").replaceChildren(...indicators.map(([title, key]) =>
    row(cell(title), cell(direct[group][key]), cell(stateful[group][key]))
  ));
  const decision = ({decision, frame, view}) => cell(decision, view || (frame && "0x" + frame.id + " · " + frame.data));
  document.querySelector("#experiment-trace").replaceChildren(...direct.trace.map((entry, index) =>
    row(cell(entry.input, entry.packet ? origins[entry.origin] + " · " + entry.packet : origins[entry.origin]),
      cell(entry.at_ms), decision(entry), decision(stateful.trace[index]))
  ));
  result.hidden = false;
}

async function run(event) {
  event?.preventDefault();
  const fields = new FormData(form);
  const wrongPort = fields.get("case") === "wrong_port";
  button.disabled = true;
  alert.hidden = result.hidden = true;
  try {
    const response = await fetch("/api/integration", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({
        case: wrongPort ? "normal" : fields.get("case"),
        settings: {
          destination: wrongPort ? "vehicle" : "infotainment",
          actions: fields.getAll("action"),
          timeout_ms: Number(fields.get("timeout") ?? 200),
          return_delay_ms: Number(fields.get("return_delay") ?? 0),
        },
      }),
    });
    const report = await response.json();
    if (!response.ok) throw Error(report.error);
    if (scenario.value === fields.get("case")) render(report);
  } catch (error) {
    alert.textContent = error.message;
    alert.hidden = false;
  } finally {
    button.disabled = false;
  }
}

form.addEventListener("submit", run);
scenario.addEventListener("change", setControls);
const appliedDelay = new URLSearchParams(window.location.search).get("return_delay_ms");
if (appliedDelay !== null && /^\d{1,4}$/.test(appliedDelay) && Number(appliedDelay) <= 1000) {
  returnDelay.value = appliedDelay;
}
setControls();
run();
