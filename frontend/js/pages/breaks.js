/* 混凝土试块养护台 · 抗压破型 */
(function () {
  const api = "/api/breaks";
  const title = "抗压破型";
  async function refresh() {
    const rows = await CU.get(api);
    CU.renderTable(document.getElementById("data-table"), rows.items || [], ["id", "status", "note"]);
    const sum = await CU.get(api + "/summary");
    document.getElementById("summary-box").textContent = JSON.stringify(sum, null, 2);
  }
  async function loadTodo() {
    const data = await CU.get(api + "/todo");
    const ok = data.pressable || [];
    const bad = data.blocked || [];
    document.getElementById("todo-pressable").innerHTML =
      "<h3>可开压（温湿齐套）</h3>" + (ok.length
        ? ok.map(p => `<div class="chip ok">${p.field_no}</div> <span class="muted">温度=${p.temp_c} 湿度=${p.humidity_rh}</span><br/>`).join("")
        : '<p class="muted">暂无可开压</p>');
    document.getElementById("todo-blocked").innerHTML =
      "<h3>阻断（同码）</h3>" + (bad.length
        ? bad.map(b => `<div class="chip warn">${b.field_no} · ${b.code}</div> <span class="muted">${b.reason || ""}（环境读数：温度=${b.temp_c ?? "空"} 湿度=${b.humidity_rh ?? "空"}）</span><br/>`).join("")
        : '<p class="muted">暂无阻断</p>');
  }
  function bind() {
    CU.wireChrome();
    document.getElementById("btn-refresh").onclick = () => refresh().catch((e) => CU.flash(e, true));
    document.getElementById("action-form").onsubmit = async (e) => {
      e.preventDefault();
      try {
        const fd = new FormData(e.target);
        const body = {};
        fd.forEach((v, k) => { body[k] = v; });
        await CU.post(api, body);
        CU.flash(title + "已写入", false);
        e.target.reset();
        await refresh();
      } catch (ex) { CU.flash(ex, true); }
    };
    document.getElementById("btn-todo").onclick = () => loadTodo().catch((e) => CU.flash(e, true));
    document.getElementById("btn-cross").onclick = async () => {
      try {
        const ref = document.getElementById("cross-ref").value.trim();
        const out = await CU.get("/api/gate/snapshot?ref=" + encodeURIComponent(ref));
        document.getElementById("cross-out").textContent = JSON.stringify(out, null, 2);
        CU.renderReadiness(document.getElementById("readiness-box"), out.readiness);
      } catch (ex) { CU.flash(ex, true); }
    };
  }
  function start() {
    bind();
    setTimeout(async () => {
      try { await CU.boot(title); await refresh(); await loadTodo(); }
      catch (e) { CU.flash(e, true); }
    }, 50);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
