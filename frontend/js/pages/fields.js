/* 混凝土试块养护台 · 同条件养护 */
(function () {
  const api = "/api/fields";
  const title = "同条件养护";
  async function refresh() {
    const rows = await CU.get(api);
    CU.renderTable(document.getElementById("data-table"), rows.items || [], ["id", "status", "note"]);
    const sum = await CU.get(api + "/summary");
    document.getElementById("summary-box").textContent = JSON.stringify(sum, null, 2);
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
    document.getElementById("promote-form").onsubmit = async (e) => {
      e.preventDefault();
      try {
        const fd = new FormData(e.target);
        const body = {};
        fd.forEach((v, k) => { if (v !== "") body[k] = v; });
        const r = await fetch("/api/fields/promote", {
          method: "POST", credentials: "same-origin",
          headers: CU.headers({ "Content-Type": "application/json" }),
          body: JSON.stringify(body),
        });
        const data = await r.json().catch(() => ({}));
        if (!r.ok) {
          // 三面同码：缺湿度/重复升正一律 409 + 同码
          CU.flash("升正被拒 " + (data.code || "") + " · " + (data.error || ("HTTP " + r.status)), true);
        } else {
          CU.flash("升正落正式：温湿边已成对写入，预挂沉只读归档", false);
          e.target.reset();
        }
        await refresh();
      } catch (ex) { CU.flash(ex, true); }
    };
    document.getElementById("btn-annex").onclick = async () => {
      try {
        const ref = document.getElementById("annex-ref").value.trim();
        const out = await CU.get("/api/gate/env-annex?field_no=" + encodeURIComponent(ref));
        document.getElementById("annex-out").textContent = JSON.stringify(out, null, 2);
      } catch (ex) { CU.flash(ex, true); }
    };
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
      try { await CU.boot(title); await refresh(); }
      catch (e) { CU.flash(e, true); }
    }, 50);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
