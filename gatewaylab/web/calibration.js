"use strict";

const form = document.querySelector("#calibration");
const alert = document.querySelector("#calibration-error");
const result = document.querySelector("#calibration-result");
const replayLink = document.querySelector("#apply-calibration");
const submit = form.querySelector("button");

function action(run) {
  return run.returned_at_ms === null ? "Источник сохранён" : "Возврат через " + run.returned_at_ms + " мс";
}

function render(report) {
  const feasible = report.recommendation_ms !== null;
  document.querySelector("#calibration-verdict").textContent = feasible ?
    "Рекомендуемая задержка " + report.recommendation_ms + " мс" : "Требования несовместимы";
  document.querySelector("#calibration-detail").textContent = feasible ?
    "Допустимый диапазон " + report.range_ms.join("–") + " мс. Проверено настроек: " + report.checked + "." :
    "Сбой " + report.conflict.brief_ms + " мс нужно переждать, а при устойчивом отказе требуется вернуться за " +
      report.conflict.deadline_ms + " мс.";
  document.querySelector("#compared-delay").textContent =
    (feasible ? "Подобранная задержка " : "Проверка на границе срока ") + report.compared_delay_ms + " мс";
  const rows = report.cases.map((item) => {
    const row = document.createElement("tr");
    const caption = item.kind === "brief" ? "Сбой " + item.duration_ms + " мс" :
      "Устойчивый отказ (срок " + item.duration_ms + " мс)";
    for (const value of [caption, action(item.immediate), action(item.compared)]) {
      const cell = document.createElement("td");
      cell.textContent = value;
      row.append(cell);
    }
    return row;
  });
  document.querySelector("#calibration-cases").replaceChildren(...rows);
  if (feasible) replayLink.href = "/integration?return_delay_ms=" + report.recommendation_ms;
  replayLink.hidden = !feasible;
  result.hidden = false;
}

async function run(event) {
  event?.preventDefault();
  const fields = new FormData(form);
  submit.disabled = true;
  alert.hidden = result.hidden = true;
  try {
    const raw = fields.get("brief").split(",").map((part) => part.trim());
    if (!raw.every((part) => /^\d+$/.test(part))) throw Error("Перечислите длительности целыми числами через запятую.");
    const response = await fetch("/api/calibration", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({brief_ms: raw.map(Number), deadline_ms: Number(fields.get("deadline"))}),
    });
    const report = await response.json();
    if (!response.ok) throw Error(report.error);
    render(report);
  } catch (error) {
    alert.textContent = error.message;
    alert.hidden = false;
  } finally {
    submit.disabled = false;
  }
}
form.addEventListener("submit", run);
run();
