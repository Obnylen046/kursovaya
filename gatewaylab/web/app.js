"use strict";

const byId = (id) => document.getElementById(id);
const statusLabel = {
  sent: "Отправлен", stored: "Состояние сохранено", ignored: "Пропущен по правилу",
  unsupported: "Команда не задана", invalid_length: "Ошибка длины", invalid_checksum: "Ошибка контрольной суммы",
  invalid_pid: "Ошибка чётности PID", no_response: "Нет ответа",
};
const signals = {
  menu: "MENU", confirm: "Подтверждение", power: "Питание", press: "нажатие",
  hold: "удержание", release: "отпускание", off: "выкл.", accessory: "ACC", on: "вкл.",
  switch: "Выключатель", active: "нажат", inactive: "отпущен",
};
const text = (tag, content, css) => {
  const node = document.createElement(tag);
  node.textContent = content;
  if (css) node.className = css;
  return node;
};
let latest;

function setScenario() {
  const source = byId("case").value;
  const can = source === "can";
  const lin = source === "lin";
  const period = byId("fault").querySelector('[value="period"]');
  period.hidden = !can;
  if (!can && byId("fault").value === "period") byId("fault").value = "none";
  const custom = byId("profile-file").files.length > 0;
  byId("fault").disabled = custom;
  if (custom) byId("fault").value = "none";
  byId("source-protocol").textContent = can ? "CAN" : lin ? "LIN" : "I/K-Bus";
  byId("source-name").textContent = lin ? "Ведущий LIN и выключатель" :
    can ? "Виртуальный блок-источник" : "Штатная панель E46";
  byId("target-name").textContent = can || lin ? "Виртуальный блок-получатель" : "Модель мультимедиа";
  byId("fault").querySelector('[value="payload"]').textContent = lin ? "Изменить выходной байт выключателя" : "Изменить байт команды MENU";
  byId("fault").querySelector('[value="drop"]').textContent = lin ? "Удалить маршрут выключателя" : "Удалить маршрут MENU";
}

function frame(value) {
  if (!value) return "—";
  if (value.header) return value.header + " → " + (value.response ?? "нет ответа");
  const time = value.at_ms === undefined ? "" : value.at_ms + " мс · ";
  const data = value.data || "∅";
  return value.packet ?? (time + "0x" + value.id + " · " + data + " · DLC " + value.dlc);
}

function renderTimeline(report) {
  const lanes = [
    [report.source === "lin" ? "Опросы LIN" : "Входные сообщения",
      report.decisions.map((item) => [item.at_ms, item.label])],
    ["Кадры у получателя CAN", report.emissions.map((item) => [item.at_ms, frame(item)])],
  ];
  const diagram = byId("timeline");
  diagram.replaceChildren(...lanes.map(([caption, values]) => {
    const lane = text("div", "", "lane");
    const track = text("div", "", "track");
    const grouped = new Map();
    for (const [at, title] of values) {
      const group = grouped.get(at) ?? [];
      group.push(title);
      grouped.set(at, group);
    }
    for (const [at, descriptions] of grouped) {
      const title = at + " мс: " + descriptions.join(", ");
      const dot = text("span", descriptions.length > 1 ? descriptions.length : "", "dot");
      dot.style.left = (100 * at / (report.duration_ms || 1)) + "%";
      dot.title = title;
      track.append(dot);
    }
    lane.append(text("span", caption), track);
    return lane;
  }));
  const scale = text("div", "", "scale");
  scale.append(text("span", "0"), text("span", report.duration_ms));
  diagram.append(scale);
}

function render(report) {
  latest = report;
  byId("result-title").textContent = report.scenario;
  byId("verdict").textContent = report.passed ? "Сверка пройдена" : "Обнаружено расхождение";
  byId("verdict").classList.toggle("bad", !report.passed);
  const counts = [
    [report.inputs, "Входных сообщений"],
    [report.received_frames + " / " + report.expected_frames, "Кадров получено / ожидалось"],
    [report.duration_ms + " мс", "Время сценария"],
    [report.missing + " / " + report.extra, "Пропуски / лишние кадры"],
  ];
  byId("metrics").replaceChildren(...counts.map(([count, label]) => {
    const metric = text("div", "", "metric");
    metric.append(text("strong", count), text("span", label));
    return metric;
  }));
  renderTimeline(report);
  byId("decisions").replaceChildren(...report.decisions.map((item) => {
    const row = document.createElement("tr");
    const input = text("td", item.label);
    input.append(text("code", frame(item.input)));
    const event = item.event ? (signals[item.event.signal] ?? item.event.signal) + " · " +
      (signals[item.event.value] ?? item.event.value) : "—";
    const result = text("td", statusLabel[item.status], item.status !== item.expected_status ? "bad" : "");
    if (item.output) result.append(text("code", frame(item.output)));
    if (item.status !== item.expected_status) {
      result.append(text("code", "Ожидалось: " + statusLabel[item.expected_status], "expected"));
    }
    row.append(text("td", item.at_ms, "mono"), input, text("td", event), result);
    return row;
  }));
  byId("trace").replaceChildren(...report.trace.map((item, index) => {
    const row = document.createElement("tr");
    row.append(text("td", index + 1, "mono"), text("td", frame(item.expected), "mono"),
      text("td", frame(item.observed), "mono"),
      text("td", item.match ? "Совпало" : "Различается", item.match ? "good" : "bad"));
    return row;
  }));
  if (!report.trace.length) {
    const row = document.createElement("tr");
    const cell = text("td", "Эталон и принятая трасса пусты.");
    cell.colSpan = 4;
    row.append(cell);
    byId("trace").append(row);
  }
  byId("result").hidden = false;
}

async function uploaded(id) {
  const file = byId(id).files[0];
  if (!file) return undefined;
  if (file.size > 245000) throw Error("Файл слишком большой: " + file.name);
  try {
    return JSON.parse(await file.text());
  } catch {
    throw Error("Не удалось прочитать JSON: " + file.name);
  }
}

async function run(event) {
  event?.preventDefault();
  byId("run").disabled = true;
  byId("error").hidden = true;
  try {
    const result = await fetch("/api/run", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({case: byId("case").value, fault: byId("fault").value,
        profile: await uploaded("profile-file"), scenario: await uploaded("scenario-file")}),
    });
    const report = await result.json();
    if (!result.ok) throw Error(report.error);
    render(report);
  } catch (error) {
    byId("result").hidden = true;
    byId("error").textContent = error.message;
    byId("error").hidden = false;
  } finally {
    byId("run").disabled = false;
  }
}

async function download(name, data) {
  const content = JSON.stringify(data, null, 2) + "\n";
  if (window.saveGatewayReport) {
    await window.saveGatewayReport(name, content);
    return;
  }
  const blob = new Blob([content], {type: "application/json"});
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

byId("case").addEventListener("change", () => {
  setScenario();
  byId("result").hidden = true;
  byId("error").hidden = true;
});
for (const id of ["fault", "profile-file", "scenario-file"]) {
  byId(id).addEventListener("change", () => {
    setScenario();
    byId("result").hidden = true;
    byId("error").hidden = true;
  });
}
byId("settings").addEventListener("submit", run);
byId("save").addEventListener("click", async () => {
  try {
    await download("gateway-report.json", latest);
  } catch (error) {
    byId("error").textContent = error.message;
    byId("error").hidden = false;
  }
});
byId("templates").addEventListener("click", async () => {
  const name = byId("case").value;
  try {
    const response = await fetch("/api/demo/" + name);
    if (!response.ok) throw Error("Не удалось загрузить файлы примера");
    const {profile, scenario} = await response.json();
    await download(name + "-profile.json", profile);
    await download(name + "-scenario.json", scenario);
  } catch (error) {
    byId("error").textContent = error.message;
    byId("error").hidden = false;
  }
});
setScenario();
run();
