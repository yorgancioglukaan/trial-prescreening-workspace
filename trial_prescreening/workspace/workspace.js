"use strict";

const byId = (id) => document.getElementById(id);
const profileForm = byId("profile-form");
const openForm = byId("open-form");
const caseList = byId("case-list");
const condition = byId("condition");
const age = byId("age");
const search = byId("search");
const status = byId("status");
const tabs = [byId("studies-tab"), byId("cases-tab")];
const casePageSize = 10;

let currentCase = null;
let currentRun = null;
let busy = false;
let caseListRequest = 0;
let casePage = 0;
let casesLoading = false;
let hasNextCasePage = false;

async function api(path, method = "GET", body) {
  const response = await fetch(path, {
    method,
    ...(body === undefined ? {} : {
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify(body),
    }),
  });
  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.message || "The request failed.");
  }
  return data;
}

function renderControls() {
  const editing = currentCase !== null;
  const changed = editing && (
    condition.value.trim() !== currentCase.profile.condition ||
    (age.value === "" ? null : age.valueAsNumber) !== currentCase.profile.age
  );
  for (const element of [...profileForm.elements, ...openForm.elements]) {
    element.disabled = busy;
  }
  search.disabled = busy || !editing || changed;
  byId("save-profile").textContent = editing ? "Save revision" : "Create case";
  byId("save-profile").disabled = busy || (editing && !changed);
  byId("new-case").hidden = !editing;
  byId("case-meta").hidden = !editing;
  byId("case-meta").textContent = editing
    ? `Revision ${currentCase.revision} · ${currentCase.case_id}`
    : "";
  for (const button of caseList.querySelectorAll("button")) {
    button.disabled = busy;
    button.setAttribute("aria-current", String(button.dataset.caseId === currentCase?.case_id));
  }
  byId("previous-cases").disabled = busy || casesLoading || casePage === 0;
  byId("next-cases").disabled = busy || casesLoading || !hasNextCasePage;
}

function syncUrl() {
  const url = new URL(window.location.href);
  for (const [key, value] of [
    ["case", currentCase?.case_id],
    ["run", currentRun?.run_id],
  ]) {
    if (value) url.searchParams.set(key, value);
    else url.searchParams.delete(key);
  }
  window.history.replaceState(null, "", url);
}

function setCase(value) {
  currentCase = value;
  condition.value = value?.profile.condition ?? "";
  age.value = value?.profile.age ?? "";
  byId("case-id").value = value?.case_id ?? "";
  renderControls();
}

function textElement(tag, value) {
  const element = document.createElement(tag);
  element.textContent = value;
  return element;
}

function selectTab(selected, focus = false) {
  for (const tab of tabs) {
    const active = tab === selected;
    tab.setAttribute("aria-selected", String(active));
    tab.tabIndex = active ? 0 : -1;
    byId(tab.getAttribute("aria-controls")).hidden = !active;
  }
  if (focus) selected.focus();
}

for (const [index, tab] of tabs.entries()) {
  tab.addEventListener("click", () => selectTab(tab));
  tab.addEventListener("keydown", (event) => {
    if (["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) {
      event.preventDefault();
      const next = event.key === "Home" ? 0 : event.key === "End" ? 1 : 1 - index;
      selectTab(tabs[next], true);
    }
  });
}

async function refreshCases(page = casePage) {
  const request = ++caseListRequest;
  const message = byId("case-list-status");
  casesLoading = true;
  renderControls();
  try {
    const cases = await api(`/cases?limit=${casePageSize + 1}&offset=${page * casePageSize}`);
    if (request !== caseListRequest) return;
    casePage = page;
    hasNextCasePage = cases.length > casePageSize;
    caseList.replaceChildren();
    for (const entry of cases.slice(0, casePageSize)) {
      const row = document.createElement("tr");
      const idCell = document.createElement("td");
      const button = textElement("button", entry.case_id);
      button.type = "button";
      button.className = "case-link";
      button.dataset.caseId = entry.case_id;
      button.addEventListener("click", () => openCase(entry.case_id, true));
      idCell.append(button);
      row.append(idCell, textElement("td", entry.profile.condition));
      caseList.append(row);
    }
    byId("case-table").hidden = cases.length === 0;
    byId("case-pagination").hidden = !hasNextCasePage && casePage === 0;
    byId("case-page").textContent = `Page ${casePage + 1}`;
    message.textContent = cases.length ? "" : casePage ? "No cases on this page." : "No cases saved yet.";
  } catch (error) {
    if (request === caseListRequest) {
      message.textContent = error instanceof Error ? error.message : "Could not load saved cases.";
    }
  } finally {
    if (request === caseListRequest) {
      casesLoading = false;
      renderControls();
    }
  }
}

byId("previous-cases").addEventListener("click", () => void refreshCases(casePage - 1));
byId("next-cases").addEventListener("click", () => void refreshCases(casePage + 1));

function renderRun() {
  const results = byId("results");
  const stale = byId("stale");
  const metadata = byId("result-meta");
  results.replaceChildren();
  stale.hidden = true;
  metadata.hidden = currentRun === null;
  if (!currentRun) return;

  const {case_revision: revision, current_case_revision: latest, candidates} = currentRun;
  const count = candidates.length;
  metadata.textContent = `${count} ${count === 1 ? "study" : "studies"} · Searched revision ${revision}`;
  if (currentRun.out_of_date || (currentCase && currentCase.revision !== revision)) {
    stale.hidden = false;
    stale.textContent = `Out of date. Results used revision ${revision}. Current known revision: ${Math.max(latest, currentCase?.revision ?? 0)}. Search again to reassess.`;
  }

  for (const {study, age_assessment: assessment} of candidates) {
    const item = document.createElement("li");
    const title = study.canonical_id;
    // Link only to the public registry using a validated identifier.
    if (/^NCT[0-9]{8}$/.test(study.canonical_id)) {
      const link = textElement("a", title);
      link.href = `https://clinicaltrials.gov/study/${study.canonical_id}`;
      item.append(link);
    } else {
      item.append(textElement("span", title));
    }
    item.append(textElement("p", `Age assessment: ${assessment.assessment} · Study bounds: ${study.minimum_age ?? "unspecified"} to ${study.maximum_age ?? "unspecified"}`));
    if (assessment.findings.length) {
      item.append(textElement("p", assessment.findings.map((finding) => finding.replaceAll("_", " ")).join(", ")));
    }
    if (study.retrieved_at) {
      item.append(textElement("p", `Retrieved ${new Date(study.retrieved_at).toLocaleString()}`));
    }
    results.append(item);
  }
}

async function perform(message, operation) {
  if (busy) return;
  busy = true;
  renderControls();
  status.textContent = message;
  try {
    status.textContent = await operation();
  } catch (error) {
    status.textContent = error instanceof Error ? error.message : "The request failed.";
  } finally {
    busy = false;
    renderControls();
  }
}

profileForm.addEventListener("input", renderControls);
profileForm.addEventListener("submit", (event) => {
  event.preventDefault();
  const profile = {condition: condition.value.trim(), age: age.value === "" ? null : age.valueAsNumber};
  const editing = currentCase !== null;
  void perform("Saving case…", async () => {
    const saved = editing
      ? await api(`/cases/${currentCase.case_id}`, "PUT", {...profile, expected_revision: currentCase.revision})
      : await api("/cases", "POST", profile);
    setCase(saved);
    renderRun();
    syncUrl();
    void refreshCases(0);
    return `Saved revision ${saved.revision}.`;
  });
});

openForm.addEventListener("submit", (event) => {
  event.preventDefault();
  openCase(byId("case-id").value.trim());
});

function openCase(id, fromTable = false) {
  void perform("Opening case…", async () => {
    const opened = await api(`/cases/${encodeURIComponent(id)}`);
    if (currentCase?.case_id !== opened.case_id) currentRun = null;
    setCase(opened);
    renderRun();
    syncUrl();
    if (fromTable) selectTab(tabs[0], true);
    return `Opened revision ${opened.revision}.`;
  });
}

byId("new-case").addEventListener("click", () => {
  currentRun = null;
  setCase(null);
  renderRun();
  syncUrl();
  status.textContent = "";
  condition.focus();
});

search.addEventListener("click", () => {
  void perform("Searching ClinicalTrials.gov…", async () => {
    currentRun = await api(`/cases/${currentCase.case_id}/search`, "POST", {limit: 10});
    renderRun();
    syncUrl();
    if (currentRun.current_case_revision !== currentCase.revision) {
      setCase(await api(`/cases/${currentCase.case_id}`));
      renderRun();
    }
    return currentRun.candidates.length ? "Search complete." : "No recruiting studies found.";
  });
});

const params = new URLSearchParams(window.location.search);
void refreshCases();
if (params.has("case")) {
  void perform("Opening saved workspace…", async () => {
    setCase(await api(`/cases/${encodeURIComponent(params.get("case"))}`));
    if (params.has("run")) {
      const saved = await api(`/search/${encodeURIComponent(params.get("run"))}`);
      if (saved.case_id !== currentCase.case_id) throw new Error("That search belongs to a different case.");
      currentRun = saved;
      renderRun();
    }
    return `Opened revision ${currentCase.revision}.`;
  });
}
