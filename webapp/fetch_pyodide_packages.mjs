// 빌드 전용: pandas와 그 의존 패키지를 Pyodide 배포처에서 받아 node_modules/pyodide에 둔다.
// 브라우저판은 CDN을 쓰지 않고 이 파일들을 같은 사이트에서 직접 내려 준다.
import { loadPyodide } from "pyodide";
const py = await loadPyodide();
await py.loadPackage(["pandas"]);
console.log(py.version);
