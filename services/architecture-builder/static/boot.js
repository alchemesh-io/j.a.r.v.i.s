/* Sign-in, the repositories of this browser, then the editor.
 * builder.js reads its data from #bb-data as soon as it runs, so it is added once the data is there. */
(async () => {
  let KEY = "";                                                  // per account, known once signed in
  const byId = (id) => document.getElementById(id);
  // Registered before builder.js, so that its shortcuts never act behind the open dialog. Default actions still happen.
  ["keydown", "keyup", "paste", "copy", "cut"].forEach((type) => window.addEventListener(type, (event) => {
    if (byId("gh-dialog").open) event.stopImmediatePropagation();
  }, true));
  const gate = byId("gh-gate"), status = byId("gh-status"), dialog = byId("gh-dialog"), rows = byId("gh-rows");
  const read = () => { try { const v = JSON.parse(localStorage.getItem(KEY) || "[]"); return Array.isArray(v) ? v : []; } catch { return []; } };
  const post = (url, body) => fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const signedOut = () => { status.textContent = location.search.includes("signin=failed") ? "Signing in did not complete. Try again." : "Sign in to load the work units of your repositories."; byId("gh-signin").hidden = false; };
  const script = (src) => new Promise((resolve, reject) => {
    const el = document.createElement("script"); el.src = src; el.onload = resolve; el.onerror = () => reject(new Error(src)); document.body.appendChild(el);
  });

  // one line per repository; values are set as properties, never as markup
  function addRow(repository = {}, error = "") {
    const row = document.createElement("div"); row.className = "gh-row";
    [["name", "name", true], ["repo", "owner/repository", true], ["path", "work-units folder", false], ["ref", "branch (default)", false]].forEach(([key, hint, required]) => {
      const input = document.createElement("input");
      input.name = key; input.placeholder = hint; input.required = required; input.value = repository[key] || ""; input.setAttribute("aria-label", hint);
      if (key === "name") input.pattern = "[a-z0-9][a-z0-9\\-]*";
      row.appendChild(input);
    });
    const remove = document.createElement("button"); remove.type = "button"; remove.textContent = "✕"; remove.title = "Remove"; remove.onclick = () => row.remove();
    row.appendChild(remove);
    if (error) { const p = document.createElement("span"); p.className = "gh-error"; p.textContent = error; row.appendChild(p); }
    rows.appendChild(row);
  }
  function openRepositories(sources = []) {
    rows.replaceChildren();
    const list = read();
    (list.length ? list : [{}]).forEach((r) => addRow(r, (sources.find((s) => s.name === r.name) || {}).error));
    dialog.showModal();
  }
  byId("gh-add").onclick = () => addRow();
  byId("gh-cancel").onclick = () => dialog.close();
  byId("gh-form").onsubmit = (event) => {
    event.preventDefault();
    const list = [...rows.children].map((row) => Object.fromEntries([...row.querySelectorAll("input")].map((i) => [i.name, i.value.trim()]).filter(([, v]) => v)));
    try { localStorage.setItem(KEY, JSON.stringify(list)); } catch { alert("This browser refuses to store the list."); return; }
    location.reload();
  };

  try {
    const me = await fetch("api/me");
    if (me.status === 401) { signedOut(); return; }
    const { login } = await me.json();
    KEY = `bb.repositories.${login}`;
    status.textContent = "Loading the work units…";
    let response = await post("api/catalog", { repositories: read() });
    if (response.status === 401) { signedOut(); return; }
    let data = await response.json(), problem = "";
    if (!response.ok) { problem = data.error || "The repository list was refused"; data = { units: [], kinds: [], colors: {}, sources: [] }; }
    byId("bb-data").textContent = JSON.stringify(data);
    await script("static/icons.js");
    await script("static/builder.js");
    gate.hidden = true;
    byId("gh-repos").onclick = () => openRepositories(data.sources);
    byId("gh-logout").title = `Signed in as ${login}`;
    byId("gh-logout").onclick = async () => { await post("auth/logout", {}); location.reload(); };
    const failed = data.sources.filter((s) => s.error);
    if (problem || failed.length || !read().length) {
      openRepositories(data.sources);
      if (problem) addRow({}, problem);
    }
  } catch (error) {
    console.error("builder: cannot start", error);
    status.textContent = "The builder could not start. Reload to try again.";
  }
})();
