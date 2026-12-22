// 화면 동작. 계산은 worker.js가 하고, 여기서는 파일을 받아 넘기고 결과를 그린다.
const $ = (id) => document.getElementById(id);
const worker = new Worker("worker.js", { type: "module" });
const pending = new Map();
let seq = 0, engineReady = false, bootError = "", current = null, lastReport = null;

const call = (type, payload) => new Promise((resolve) => {
  const id = ++seq;
  pending.set(id, resolve);
  worker.postMessage({ id, type, ...payload });
});

worker.onmessage = ({ data }) => {
  if (data.type === "ready") {
    engineReady = true;
    $("engine").textContent = "계산 엔진 준비 완료";
    $("build").textContent = `계산 엔진 dep_vector ${data.build.version} (${data.build.revision}) · 빌드 ${data.build.built}`;
    $("run").disabled = !current;
    return;
  }
  if (data.type === "boot-error") {
    bootError = "계산 엔진을 불러오지 못했습니다. 페이지를 새로 고치거나, 브라우저를 최신 버전으로 올리거나, 다른 브라우저(Chrome·Edge)에서 열어 보세요.\n" + data.message;
    $("engine").textContent = "";
    show("file-error", bootError);
    // 엔진을 기다리던 요청은 답이 오지 않는다 — 여기서 끝내야 화면이 '불러오는 중'에 멈추지 않는다
    for (const resolve of pending.values()) resolve({ result: { ok: false, kind: "crash", message: bootError } });
    pending.clear();
    return;
  }
  const resolve = pending.get(data.id);
  pending.delete(data.id);
  resolve(data);
};

function show(id, text) { const el = $(id); el.textContent = text; el.hidden = !text; }
const won = (v) => (typeof v === "number" ? v.toLocaleString("ko-KR") : v ?? "");
const delta = (v) => (typeof v === "number" && v !== 0 ? (v > 0 ? "+" : "") + v.toLocaleString("ko-KR") : won(v));

// ── 1. 파일 ────────────────────────────────────────────────────────────────
const drop = $("drop");
drop.addEventListener("click", () => $("file").click());
drop.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); $("file").click(); } });
drop.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("over"); });
drop.addEventListener("dragleave", () => drop.classList.remove("over"));
drop.addEventListener("drop", (e) => {
  e.preventDefault(); drop.classList.remove("over");
  if (e.dataTransfer.files[0]) take(e.dataTransfer.files[0]);
});
$("file").addEventListener("change", (e) => { if (e.target.files[0]) take(e.target.files[0]); });
$("sample").addEventListener("click", async () => {
  const name = "샘플대장_20241231.xlsx";
  const bytes = await (await fetch("sample/" + encodeURIComponent(name))).arrayBuffer();
  take({ name, arrayBuffer: async () => bytes });
});

async function take(file, mapping = null) {
  show("file-error", ""); show("run-error", "");
  $("step-options").hidden = true; $("result").hidden = true; $("mapping").hidden = true;
  if (bootError) { show("file-error", bootError); return; }
  if (!/\.xlsx$/i.test(file.name)) {
    show("file-error", `「${file.name}」은 .xlsx 파일이 아닙니다. 엑셀에서 '다른 이름으로 저장 → Excel 통합 문서(.xlsx)'로 저장한 뒤 다시 올려 주세요.`);
    return;
  }
  const bytes = await file.arrayBuffer();
  $("engine").textContent = engineReady ? "파일을 읽는 중입니다…" : "계산 엔진을 불러오는 중입니다… (처음 한 번만 시간이 걸립니다)";
  const { result } = await call("inspect", { name: file.name, bytes: bytes.slice(0), mapping });
  $("engine").textContent = engineReady ? "계산 엔진 준비 완료" : "";
  if (!result.ok) { show("file-error", result.message); return; }
  const info = result.value;
  const ledgers = info.sheets.filter((s) => s.is_ledger);
  if (!ledgers.length) {
    // 필수 열이 가장 적게 빠진 시트를 대장 후보로 본다. 절반 넘게 없으면 대장이 아니다.
    const best = info.sheets.reduce((a, b) => (b.missing.length < a.missing.length ? b : a));
    if (mapping || best.missing.length > info.required.length / 2) {
      show("file-error", "이 파일에서 고정자산관리대장 모양의 시트를 찾지 못했습니다.\n" +
        `시트 「${best.name}」에 없는 열: ${best.missing.join(", ")}\n` +
        "더존에서 내려받은 대장 원본인지 확인해 주세요. 다른 프로그램의 대장이면 표준 입력 양식에 옮겨 적어 올리세요.");
      return;
    }
    askMapping(file, info, best);
    return;
  }
  current = { name: file.name, bytes, mapping };
  $("file-name").textContent = `선택한 파일: ${file.name}`;
  $("fy").value = info.inferred_fy ?? "";
  $("fy-hint").textContent = info.inferred_fy ? "파일 이름에서 읽었습니다 — 다르면 고치세요" : "결산일이 속한 연도를 적어 주세요";
  $("sheet").replaceChildren(...ledgers.map((s) => new Option(s.name, s.name)));
  $("sheet-row").hidden = info.sheets.length === 1;
  $("sheet-hint").textContent = ledgers.length > 1 ? `대장 시트가 ${ledgers.length}개입니다 — 한 번에 한 시트씩 검증합니다` : "";
  $("step-options").hidden = false;
  $("run").disabled = !engineReady;
  $("step-options").scrollIntoView({ behavior: "smooth", block: "start" });
}

// 열 이름이 표준과 다른 대장 — 빠진 항목마다 대장의 어느 열인지 고르게 한다
function askMapping(file, info, sheet) {
  $("mapping-rows").replaceChildren(...sheet.missing_keys.map((key) => {
    const label = document.createElement("label");
    const select = document.createElement("select");
    select.dataset.key = key; select.required = true;
    select.append(new Option("열을 고르세요", ""), ...sheet.headers.map((h) => new Option(h, h)));
    label.append(`「${info.purpose[key]}」에 해당하는 열`, select);
    return label;
  }));
  $("mapping").onsubmit = (e) => {
    e.preventDefault();
    const chosen = Object.fromEntries([...$("mapping-rows").querySelectorAll("select")].map((s) => [s.dataset.key, s.value]));
    take(file, chosen);
  };
  $("mapping").hidden = false;
}

// ── 2. 실행 ────────────────────────────────────────────────────────────────
$("fye").replaceChildren(...Array.from({ length: 12 }, (_, i) => new Option(`${i + 1}월`, i + 1, i === 11, i === 11)));
$("options").addEventListener("submit", async (e) => {
  e.preventDefault();
  if (!current) return;
  show("run-error", ""); $("result").hidden = true;
  $("run").disabled = true; show("run-status", "다시 계산해 대조하는 중입니다…");
  const options = { fy: Number($("fy").value), fye: Number($("fye").value), sheet: $("sheet").value,
                    tolerance: Number($("tolerance").value) || 0, mapping: current.mapping };
  const [my, mm] = $("merger-month").value.split("-").map(Number);
  if (my && mm) Object.assign(options, { mergerYear: my, mergerMonth: mm, mergerPrefix: $("merger-prefix").value.trim() });
  else if ($("merger-prefix").value.trim()) options.mergerPrefix = $("merger-prefix").value.trim();
  const { result, report } = await call("run", { name: current.name, bytes: current.bytes.slice(0), options });
  $("run").disabled = false; show("run-status", "");
  if (!result.ok) { show("run-error", result.message); return; }
  lastReport = { bytes: report, name: current.name.replace(/\.xlsx$/i, "") + "_검증보고서.xlsx" };
  window.depverifyLast = result.value;          // 브라우저 자동 시험이 명령줄 결과와 대조한다
  render(result.value);
});

// ── 3. 결과 ────────────────────────────────────────────────────────────────
const NUMERIC = new Set(["취득원가", "내용연수", "Δ당기상각", "Δ누계", "Δ장부가", "시스템 당기상각", "시스템 누계", "시스템 장부가"]);
// Δ 열은 "다시 계산한 값 − 대장". 화면 머리글에서는 그 뜻이 보이게 풀어 쓴다(보고서 엑셀의 열 이름은 그대로).
const HEAD = { "Δ당기상각": "당기상각 차이", "Δ누계": "누계 차이", "Δ장부가": "장부가 차이", "시스템 당기상각": "대장 당기상각",
               "시스템 누계": "대장 누계", "시스템 장부가": "대장 장부가", "사유/비고": "사유 코드" };

function table(headers, rows) {
  const wrap = document.createElement("div"); wrap.className = "table-wrap";
  const t = document.createElement("table");
  const head = t.createTHead().insertRow();
  headers.forEach((h) => { const th = document.createElement("th"); th.textContent = HEAD[h] ?? h; head.appendChild(th); });
  const body = t.createTBody();
  rows.forEach((r) => {
    const tr = body.insertRow(); tr.className = "s-" + r["판정"];
    headers.forEach((h) => {
      const td = tr.insertCell();
      td.textContent = h.startsWith("Δ") ? delta(r[h]) : NUMERIC.has(h) ? won(r[h]) : r[h] ?? "";
      if (NUMERIC.has(h)) td.className = "num";
      if (h === "판정") td.className = "status";
      if (h === "설명") td.className = "explain";
      if (h === "사유/비고") td.className = "code";
    });
  });
  wrap.appendChild(t);
  return wrap;
}

function render(v) {
  const c = v.counts;
  const total = c["일치"] + c["허용차"] + c["차이"] + c["검증불능"];
  const verdict = $("verdict");
  verdict.className = "verdict " + (v.ok ? "ok" : "attention");
  verdict.textContent = v.ok
    ? `FY${v.fy} · 자산 ${total}건 — 확인이 필요한 항목이 없습니다`
    : `FY${v.fy} · 자산 ${total}건 — 확인이 필요한 항목이 있습니다`;
  $("control").textContent = "완전성: " + v.control.line;
  $("counts").replaceChildren(...["일치", "허용차", "차이", "검증불능"].map((k) => {
    const li = document.createElement("li"); li.className = "s-" + k;
    const n = document.createElement("span"); n.className = "n"; n.textContent = c[k];
    li.append(n, k); return li;
  }));
  const exceptions = v.rows.filter((r) => r["판정"] !== "일치");
  const ex = $("exceptions"); ex.replaceChildren();
  if (exceptions.length) {
    const h = document.createElement("h3"); h.textContent = `확인이 필요한 자산 ${exceptions.length}건`;
    const cols = ["판정", "자산명", "설명", ...v.headers.filter((x) => !["판정", "자산명", "설명", "사유/비고"].includes(x)), "사유/비고"];
    ex.append(h, table(cols, exceptions));
  }
  $("all-table").replaceChildren(table(v.headers, v.rows));
  $("compliance").replaceChildren(...v.compliance.lines.map((l) => Object.assign(document.createElement("p"), { textContent: l })));
  if (v.other_sheets.length) {
    $("compliance").prepend(Object.assign(document.createElement("p"), { textContent: `이번에 검증하지 않은 대장 시트: ${v.other_sheets.join(", ")}` }));
  }
  $("meta").replaceChildren(...Object.entries(v.meta).flatMap(([k, val]) => [
    Object.assign(document.createElement("dt"), { textContent: k }),
    Object.assign(document.createElement("dd"), { textContent: val }),
  ]));
  // 고지문은 엑셀 한 줄 폭에 맞춰 끊겨 있다 — 들여쓴 줄은 앞 줄에 이어 붙인다
  const notes = v.disclaimer.reduce((acc, l) => (l.startsWith("  ") && acc.length ? acc[acc.length - 1] += " " + l.trim() : acc.push(l), acc), []);
  $("disclaimer").replaceChildren(...notes.map((l) => Object.assign(document.createElement("li"), { textContent: l })));
  $("result").hidden = false;
  $("result").scrollIntoView({ behavior: "smooth", block: "start" });
}

$("download").addEventListener("click", () => {
  if (!lastReport) return;
  const url = URL.createObjectURL(new Blob([lastReport.bytes], { type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" }));
  const a = Object.assign(document.createElement("a"), { href: url, download: lastReport.name });
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});
$("run").disabled = true;
