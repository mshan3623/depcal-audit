// 계산 엔진(파이썬)을 화면과 분리된 작업자에서 돌린다 — 큰 대장을 계산하는 동안 화면이 멈추지 않는다.
// 엔진·패키지는 전부 이 사이트의 파일이다(외부 요청 없음 — index.html의 CSP가 강제한다).
import { loadPyodide } from "./pyodide/pyodide.mjs";

const here = (p) => new URL(p, import.meta.url).href;
let py;

async function boot() {
  const build = await (await fetch(here("./build.json"))).json();
  py = await loadPyodide({ indexURL: here("./pyodide/") });
  await py.loadPackage(["pandas"]);
  await py.loadPackage(build.wheels.map((w) => here("./wheels/" + w)));
  py.FS.mkdirTree("/data");
  py.globals.set("_rev", build.revision);
  py.runPython(`
import os, warnings
warnings.simplefilter("ignore")
os.environ["DEPVERIFY_SOURCE_REVISION"] = _rev
from depverify import api
`);
  postMessage({ type: "ready", build });
}

function put(name, bytes) {
  const path = "/data/" + name.replace(/[\/\\]/g, "_");   // 대장 파일명은 보고서 출처에 그대로 적힌다
  py.FS.writeFile(path, new Uint8Array(bytes));
  return path;
}

const ready = boot().catch((e) => {
  py = undefined;                                          // 반쯤 뜬 엔진으로 요청을 받지 않는다
  postMessage({ type: "boot-error", message: String(e) });
});

onmessage = async ({ data }) => {
  await ready;
  if (!py) return;
  const { id, type } = data;
  try {
    if (type === "inspect") {
      const path = put(data.name, data.bytes);
      const fn = py.globals.get("api").inspect_json;
      postMessage({ id, result: JSON.parse(fn(path, data.mapping ? JSON.stringify(data.mapping) : "")) });
    } else if (type === "run") {
      const path = put(data.name, data.bytes);
      const o = data.options;
      const kwargs = { fy: o.fy, fye: o.fye, sheet: o.sheet, tolerance: o.tolerance || 0,
                       merger_year: o.mergerYear ?? null, merger_month: o.mergerMonth ?? null,
                       merger_prefix: o.mergerPrefix || null,
                       mapping_json: o.mapping ? JSON.stringify(o.mapping) : "" };
      const text = py.globals.get("api").run_json.callKwargs(path, "/data/report.xlsx", kwargs);
      const result = JSON.parse(text);
      let report = null;
      if (result.ok) report = py.FS.readFile("/data/report.xlsx").buffer;
      postMessage({ id, result, report }, report ? [report] : []);
    }
  } catch (e) {
    postMessage({ id, result: { ok: false, kind: "crash", message: String(e) } });
  }
};
