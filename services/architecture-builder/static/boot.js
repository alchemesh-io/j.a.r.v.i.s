/* Sign-in, the repositories of this browser, then the editor.
 * builder.js reads its data from #bb-data as soon as it runs, so it is added once the data is there. */
(async () => {
  let KEY = "";                                                  // per account, known once signed in
  const byId = (id) => document.getElementById(id);
  // Registered before builder.js, so that its shortcuts never act behind the open dialog. Default actions still happen.
  ["keydown", "keyup", "paste", "copy", "cut"].forEach((type) => window.addEventListener(type, (event) => {
    if (document.querySelector(".gh-dialog[open]")) event.stopImmediatePropagation();
  }, true));
  const gate = byId("gh-gate"), status = byId("gh-status"), dialog = byId("gh-dialog"), rows = byId("gh-rows");
  const read = () => { try { const v = JSON.parse(localStorage.getItem(KEY) || "[]"); return Array.isArray(v) ? v : []; } catch { return []; } };
  const post = (url, body) => fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const signedOut = (hasApp, message = "") => {
    status.textContent = message || (location.search.includes("signin=failed") ? "Signing in did not complete. Try again." : "Sign in to load the work units of your repositories.");
    byId("gh-ways").hidden = false;
    byId("gh-signin").hidden = !hasApp;
    byId("gh-token-form").querySelector("label").textContent = hasApp ? "Or use a personal access token" : "Your personal access token";
  };
  byId("gh-token-form").onsubmit = async (event) => {
    event.preventDefault();
    const input = byId("gh-token"), hasApp = !byId("gh-signin").hidden;
    const response = await post("auth/token", { token: input.value });
    input.value = "";                                                  // the page never keeps the token
    if (response.ok) { location.replace(location.pathname); return; }
    const { error } = await response.json().catch(() => ({}));
    signedOut(hasApp, error || "Signing in failed. Try again.");
  };
  const script = (src) => new Promise((resolve, reject) => {
    const el = document.createElement("script"); el.src = src; el.onload = resolve; el.onerror = () => reject(new Error(src)); document.body.appendChild(el);
  });

  // ---------------------------------------------------------------- repository picker
  // Names coming from GitHub are only ever set as text, never as markup.
  const el = (tag, props = {}, ...children) => { const node = Object.assign(document.createElement(tag), props); node.append(...children); return node; };
  const views = ["list", "pick", "setup"];
  const show = (view) => views.forEach((v) => { byId(`gh-view-${v}`).hidden = v !== view; });
  const FOLDERS_SHOWN = 200, REPOS_SHOWN = 100;
  let chosen = [], failures = [], available = null, editing = -1, draft = null, asked = 0;

  async function ask(url) {
    const response = await fetch(url);
    const body = await response.json().catch(() => ({}));
    if (response.status === 401) { location.reload(); }
    if (!response.ok) throw new Error(body.error || "GitHub could not be read");
    return body;
  }
  // the label of a repository in the builder: from its name, unique among the chosen ones
  function nameFor(repo) {
    const base = repo.split("/")[1].toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 34) || "repository";
    let name = base, n = 2;
    while (chosen.some((r, i) => i !== editing && r.name === name)) name = `${base}-${n++}`;
    return name;
  }

  function showList() {
    show("list");
    byId("gh-cards").replaceChildren(...(chosen.length ? chosen.map((r, i) => {
      const failure = (failures.find((s) => s.name === r.name && s.error) || {}).error;
      const text = el("div", {}, el("strong", { textContent: r.repo }), el("small", { textContent: `${r.ref || "default branch"} · ${r.path || "repository root"}` }));
      if (failure) text.append(el("span", { className: "gh-error", textContent: failure }));
      return el("li", { className: "gh-card" }, text,
        el("button", { type: "button", textContent: "Change", onclick: () => { editing = i; configure(r.repo, r); } }),
        el("button", { type: "button", textContent: "Remove", onclick: () => { chosen.splice(i, 1); showList(); } }));
    }) : [el("li", { className: "gh-muted", textContent: "No repository yet." })]));
  }

  function listRepositories() {
    if (!available) return;
    const q = byId("gh-repo-q").value.trim(), found = available.filter((r) => r.repo.toLowerCase().includes(q.toLowerCase()));
    const items = found.slice(0, REPOS_SHOWN).map((r) => el("li", {}, el("button", { type: "button", onclick: () => configure(r.repo, { default_branch: r.default_branch }) },
      el("span", { textContent: r.repo }), el("small", { textContent: r.private ? "private" : "public" }))));
    // a public repository does not have to be in the list
    if (/^[\w.-]+\/[\w.-]+$/.test(q) && !available.some((r) => r.repo.toLowerCase() === q.toLowerCase())) {
      items.push(el("li", {}, el("button", { type: "button", onclick: () => configure(q, {}) }, el("span", { textContent: `Use ${q}` }), el("small", { textContent: "not in your list" }))));
    }
    byId("gh-repo-list").replaceChildren(...items);
    byId("gh-repo-note").textContent = !available.length ? "No repository found. Install the GitHub App on your account or organisation, or type a public repository as owner/name."
      : found.length > REPOS_SHOWN ? `${found.length - REPOS_SHOWN} more: refine the search.` : !items.length ? "Nothing matches." : "";
  }
  async function pick() {
    editing = -1;
    show("pick");
    byId("gh-repo-q").value = "";
    byId("gh-repo-q").focus();
    if (available) { listRepositories(); return; }
    byId("gh-repo-list").replaceChildren();
    byId("gh-repo-note").textContent = "Loading your repositories…";
    try { available = (await ask("api/repos")).repositories; listRepositories(); }
    catch (error) { byId("gh-repo-note").textContent = error.message; }
  }

  function listFolders() {
    if (!draft || !draft.folders) return;
    const q = byId("gh-folder-q").value.trim().toLowerCase(), found = draft.folders.filter((f) => f.path.toLowerCase().includes(q));
    byId("gh-folder-list").replaceChildren(...found.slice(0, FOLDERS_SHOWN).map((f) => {
      const button = el("button", { type: "button", onclick: () => { draft.path = f.path; listFolders(); } },
        el("span", { textContent: f.path || "(repository root)" }), el("small", { textContent: `${f.files} markdown file${f.files === 1 ? "" : "s"}` }));
      button.setAttribute("aria-pressed", String(draft.path === f.path));
      return el("li", {}, button);
    }));
    byId("gh-use").disabled = draft.path === null;
    byId("gh-setup-note").textContent = !draft.folders.length ? "This branch holds no markdown file."
      : draft.truncated ? "This repository is very large: some folders are missing." : found.length > FOLDERS_SHOWN ? `${found.length - FOLDERS_SHOWN} more: refine the filter.` : "";
  }
  async function loadFolders() {
    const request = ++asked, current = draft;
    current.folders = null;
    byId("gh-folder-list").replaceChildren();
    byId("gh-use").disabled = true;
    byId("gh-setup-note").textContent = "Loading the folders…";
    try {
      const { folders, truncated } = await ask(`api/folders?${new URLSearchParams({ repo: current.repo, ref: byId("gh-branch").value })}`);
      if (request !== asked) return;                                   // an older answer, for another repository or branch
      current.folders = folders; current.truncated = truncated;
      if (!folders.some((f) => f.path === current.path)) {
        const likely = folders.find((f) => f.path.toLowerCase().endsWith("work-units"));
        current.path = likely ? likely.path : null;
      }
      listFolders();
    } catch (error) { if (request === asked) byId("gh-setup-note").textContent = error.message; }
  }
  async function configure(repo, known) {
    draft = { repo, path: known.path ?? null, folders: null, defaultBranch: known.default_branch || (available || []).find((r) => r.repo === repo)?.default_branch || "" };
    const current = draft, branch = byId("gh-branch"), wanted = known.ref || "";
    show("setup");
    byId("gh-setup-title").textContent = repo;
    byId("gh-folder-q").value = "";
    branch.replaceChildren(el("option", { value: wanted, textContent: wanted || "default branch" }));
    byId("gh-use").disabled = true;
    byId("gh-folder-list").replaceChildren();
    byId("gh-setup-note").textContent = "Loading the branches…";
    try {
      const { branches } = await ask(`api/branches?${new URLSearchParams({ repo })}`);
      if (current !== draft) return;
      // "" follows the default branch, whatever it is called; a saved tag or commit stays selectable
      const options = [el("option", { value: "", textContent: current.defaultBranch ? `${current.defaultBranch} (default)` : "default branch" }),
        ...branches.filter((b) => b !== current.defaultBranch).map((b) => el("option", { value: b, textContent: b }))];
      if (wanted && !options.some((o) => o.value === wanted)) options.push(el("option", { value: wanted, textContent: wanted }));
      branch.replaceChildren(...options);
      branch.value = wanted === current.defaultBranch ? "" : wanted;
      await loadFolders();
    } catch (error) { if (current === draft) byId("gh-setup-note").textContent = error.message; }
  }

  // ---------------------------------------------------------------- diagrams found in the repositories
  const DIAGRAMS_SHOWN = 100;
  let diagrams = [];
  function listDiagrams() {
    const words = byId("gh-diagram-q").value.toLowerCase().split(/\s+/).filter(Boolean);
    const found = diagrams.filter((d) => { const hay = `${d.name} ${d.words} ${d.path} ${d.repo}`.toLowerCase(); return words.every((w) => hay.includes(w)); });
    byId("gh-diagram-list").replaceChildren(...found.slice(0, DIAGRAMS_SHOWN).map((d) => el("li", {}, el("button", { type: "button", onclick: () => openDiagram(d) },
      el("span", {}, el("strong", { textContent: d.name }), el("small", { className: "gh-path", textContent: `${d.repo} · ${d.path}` })),
      el("small", { textContent: `${d.blocks} block${d.blocks === 1 ? "" : "s"}` })))));
    byId("gh-diagram-note").textContent = !diagrams.length ? "No diagram found. Builder files (*.archdiagram.json) and the builder's Excalidraw exports of your repositories appear here."
      : !found.length ? "Nothing matches." : found.length > DIAGRAMS_SHOWN ? `${found.length - DIAGRAMS_SHOWN} more: refine the search.` : "";
  }
  async function openDiagram(found) {
    try {
      const file = await ask(found.url);
      const inner = Object.entries(file).find(([key]) => key.endsWith("ArchitectureBuilder"));
      const diagram = Array.isArray(file.nodes) ? file : inner && inner[1];
      delete diagram.view;                                             // fitted to this window
      window.__bb.addTab({ ...diagram, format: "jarvis-architecture-builder", name: found.name });
      byId("gh-diagrams").close();
    } catch (error) {
      console.error("builder: cannot open the diagram", error);
      byId("gh-diagram-note").textContent = `${found.name} could not be opened.`;
    }
  }
  byId("gh-diagram-q").oninput = listDiagrams;
  byId("gh-diagram-close").onclick = () => byId("gh-diagrams").close();

  function openRepositories(sources = []) {
    chosen = read().map((r) => ({ ...r })); failures = sources;
    dialog.showModal();
    if (chosen.length) showList(); else pick();
  }
  byId("gh-add").onclick = pick;
  byId("gh-cancel").onclick = () => dialog.close();
  dialog.querySelectorAll(".gh-back").forEach((b) => { b.onclick = () => { asked++; showList(); }; });
  byId("gh-repo-q").oninput = listRepositories;
  byId("gh-folder-q").oninput = listFolders;
  byId("gh-branch").onchange = loadFolders;
  byId("gh-use").onclick = () => {
    const repository = { name: editing >= 0 ? chosen[editing].name : nameFor(draft.repo), repo: draft.repo };
    if (draft.path) repository.path = draft.path;
    if (byId("gh-branch").value) repository.ref = byId("gh-branch").value;
    if (editing >= 0) chosen[editing] = repository; else chosen.push(repository);
    failures = failures.filter((s) => s.name !== repository.name);
    showList();
  };
  byId("gh-save").onclick = () => {
    try { localStorage.setItem(KEY, JSON.stringify(chosen)); } catch { alert("This browser refuses to store the list."); return; }
    location.reload();
  };

  try {
    const me = await fetch("api/me");
    if (me.status === 401) { signedOut((await me.json().catch(() => ({}))).app); return; }
    const { login } = await me.json();
    KEY = `bb.repositories.${login}`;
    status.textContent = "Loading the work units…";
    let response = await post("api/catalog", { repositories: read() });
    if (response.status === 401) { location.reload(); return; }
    let data = await response.json(), problem = "";
    if (!response.ok) { problem = data.error || "The repository list was refused"; data = { units: [], kinds: [], colors: {}, sources: [] }; }
    byId("bb-data").textContent = JSON.stringify(data);
    diagrams = data.diagrams || [];                                   // before the editor: its first drawing may refer to one
    // a block of the editor can refer to a repository diagram, by repository and path
    window.bbRepoDiagrams = {
      list: () => diagrams.map((d) => ({ repo: d.repo, path: d.path, name: d.name })),
      load: async (repo, path) => {
        const found = diagrams.find((d) => d.repo === repo && d.path === path);
        if (!found) throw new Error("not in the loaded repositories");
        const file = await ask(found.url);
        const inner = Object.entries(file).find(([key]) => key.endsWith("ArchitectureBuilder"));
        return Array.isArray(file.nodes) ? file : inner && inner[1];
      },
    };
    await script("static/icons.js");
    await script("static/builder.js");
    gate.hidden = true;
    byId("gh-open-diagrams").onclick = () => { byId("gh-diagram-q").value = ""; listDiagrams(); byId("gh-diagrams").showModal(); byId("gh-diagram-q").focus(); };
    byId("gh-repos").onclick = () => openRepositories(data.sources);
    byId("gh-logout").title = `Signed in as ${login}`;
    byId("gh-logout").onclick = async () => { await post("auth/logout", {}); location.reload(); };
    const failed = data.sources.filter((s) => s.error);
    if (problem || failed.length || !read().length) openRepositories(data.sources);
    if (problem) alert(problem);
  } catch (error) {
    console.error("builder: cannot start", error);
    status.textContent = "The builder could not start. Reload to try again.";
  }
})();
