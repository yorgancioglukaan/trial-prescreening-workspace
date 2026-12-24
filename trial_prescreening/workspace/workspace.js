"use strict";

const byId = (id) => document.getElementById(id);
const profileForm = byId("profile-form");
const openForm = byId("open-form");
const caseList = byId("case-list");
const condition = byId("condition");
const age = byId("age");
const therapyExcerpts = byId("therapy-excerpts");
const assessTherapy = byId("assess-therapy");
const assessTrialTherapy = byId("assess-trial-therapy");
const trialExcerpt = byId("trial-excerpt");
const search = byId("search");
const status = byId("status");
const tabs = [byId("studies-tab"), byId("cases-tab"), byId("therapy-tab")];
const casePageSize = 10;

let currentCase = null;
let currentRun = null;
let currentAssessment = null;
let selectedTrial = null;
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
    (age.value === "" ? null : age.valueAsNumber) !== currentCase.profile.age ||
    therapyExcerpts.value !== (currentCase.therapy_excerpts ?? []).join("\n")
  );
  for (const element of [...profileForm.elements, ...openForm.elements]) {
    element.disabled = busy;
  }
  search.disabled = busy || !editing || changed;
  assessTherapy.disabled = busy || !editing || changed;
  const staleSearch = currentRun && (
    currentRun.out_of_date || currentRun.case_revision !== currentCase?.revision
  );
  assessTrialTherapy.disabled = busy || !editing || changed || staleSearch || !trialExcerpt.value;
  for (const button of byId("results").querySelectorAll("button")) {
    button.disabled = busy;
  }
  if (selectedTrial) {
    byId("trial-criterion-status").textContent = staleSearch
      ? "Search again with the current case revision before assessing this trial."
      : selectedTrial.supported_excerpts.length ? "" : "No supported prior-therapy criterion found.";
  }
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
  if (currentCase?.case_id !== value?.case_id) {
    currentAssessment = null;
    clearTrialSelection();
  }
  currentCase = value;
  condition.value = value?.profile.condition ?? "";
  age.value = value?.profile.age ?? "";
  therapyExcerpts.value = (value?.therapy_excerpts ?? []).join("\n");
  therapyExcerpts.setCustomValidity("");
  byId("case-id").value = value?.case_id ?? "";
  renderControls();
  renderAssessment();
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
      const next = event.key === "Home" ? 0 : event.key === "End" ? tabs.length - 1
        : (index + (event.key === "ArrowLeft" ? -1 : 1) + tabs.length) % tabs.length;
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
      const button = textElement("button", "Inspect eligibility");
      button.type = "button";
      button.className = "secondary";
      button.disabled = busy;
      button.addEventListener("click", () => inspectTrial(study.canonical_id));
      item.append(button);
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

function trialPath(studyId) {
  return `/cases/${currentCase.case_id}/searches/${currentRun.run_id}/studies/${studyId}`;
}

function clearTrialSelection() {
  selectedTrial = null;
  trialExcerpt.replaceChildren();
  byId("trial-criterion-picker").hidden = true;
}

function inspectTrial(studyId) {
  void perform("Loading published trial eligibility…", async () => {
    selectedTrial = await api(`${trialPath(studyId)}/eligibility`);
    if (currentAssessment?.study_id !== studyId) currentAssessment = null;
    renderAssessment();

    byId("selected-study").textContent = studyId;
    byId("trial-source-link").href = `https://clinicaltrials.gov/study/${studyId}`;
    byId("trial-eligibility-text").textContent = selectedTrial.source.eligibility_text ?? "The registry returned no eligibility text.";
    const prompt = textElement("option", "Select a criterion");
    prompt.value = "";
    trialExcerpt.replaceChildren(prompt);
    for (const excerpt of selectedTrial.supported_excerpts) {
      const choice = textElement("option", excerpt);
      choice.value = excerpt;
      trialExcerpt.append(choice);
    }
    byId("trial-selection-controls").hidden = selectedTrial.supported_excerpts.length === 0;
    byId("trial-criterion-picker").hidden = false;
    selectTab(byId("therapy-tab"), true);
    return "Published eligibility text loaded.";
  });
}

trialExcerpt.addEventListener("change", renderControls);
assessTrialTherapy.addEventListener("click", () => {
  void perform("Assessing the selected trial criterion…", async () => {
    const pathway = trialPath(selectedTrial.source.study_id);
    const review = await api(`${pathway}/therapy-assessment`, "POST", {excerpt: trialExcerpt.value});
    await showAssessment(review);
    return "Trial criterion assessment complete.";
  });
});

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
therapyExcerpts.addEventListener("input", () => therapyExcerpts.setCustomValidity(""));
profileForm.addEventListener("submit", (event) => {
  event.preventDefault();
  const profile = {condition: condition.value.trim(), age: age.value === "" ? null : age.valueAsNumber};
  const editing = currentCase !== null;
  if (!editing || therapyExcerpts.value !== (currentCase.therapy_excerpts ?? []).join("\n")) {
    const excerpts = therapyExcerpts.value.split("\n").map((line) => line.trim()).filter(Boolean);
    if (excerpts.length > 8 || excerpts.some((excerpt) => [...excerpt].length > 1500)) {
      therapyExcerpts.setCustomValidity("Use up to eight excerpts with no more than 1,500 characters each.");
      therapyExcerpts.reportValidity();
      return;
    }
    profile.therapy_excerpts = excerpts;
  }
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

function renderAssessment() {
  const result = byId("therapy-result");
  const stale = byId("therapy-stale");
  result.replaceChildren();
  result.hidden = currentAssessment === null;
  stale.hidden = true;
  if (!currentAssessment) return;

  const review = currentAssessment;
  const latest = Math.max(review.current_case_revision, currentCase?.revision ?? 0);
  const outOfDate = review.out_of_date || review.case_revision !== latest;
  stale.hidden = !outOfDate;
  stale.textContent = `Out of date. This assessment used revision ${review.case_revision}; the latest known revision is ${latest}. Run the assessment again.`;
  result.append(
    textElement("h2", `Assessment: ${review.assessment}`),
    textElement("p", `Assessed revision ${review.case_revision}`),
    textElement("p", review.criterion),
  );
  if (review.study_id) {
    const source = textElement("a", `Published criterion from ${review.study_id}`);
    source.href = `https://clinicaltrials.gov/study/${review.study_id}`;
    result.append(source, textElement("p", `Registry text retrieved ${new Date(review.source_retrieved_at).toLocaleString()}`));
  }
  if (review.review_required) {
    const notice = textElement("p", "Review required. Rejecting a denial would change the original conflict to supported.");
    notice.className = "notice";
    result.append(notice);
  }

  const details = document.createElement("dl");
  for (const [label, value] of [
    ["Supporting quote", review.extraction.support_quote ?? "None extracted"],
    ["Denying quote", review.extraction.denial_quote ?? "None extracted"],
    ["Denial verifier", review.denial_verified === null ? "Skipped" : review.denial_verified ? "Accepted" : "Rejected"],
    ["Initial assessment", review.initial_assessment.assessment],
    ["After verification", review.verified_assessment.assessment],
  ]) {
    details.append(textElement("dt", label), textElement("dd", value));
  }
  result.append(details, textElement("h3", "Source excerpts"));
  if (!review.passages.length) {
    result.append(textElement("p", "No therapy excerpts were saved with this revision."));
    return;
  }
  const passages = document.createElement("ol");
  for (const passage of review.passages) {
    passages.append(textElement("li", `${passage.id}: ${passage.text}`));
  }
  result.append(passages);
}

assessTherapy.addEventListener("click", () => {
  void perform("Assessing saved therapy evidence…", async () => {
    await showAssessment(await api(`/cases/${currentCase.case_id}/therapy-assessment`, "POST"));
    return "Therapy assessment complete.";
  });
});

async function showAssessment(review) {
  currentAssessment = review;
  renderAssessment();
  if (review.current_case_revision !== currentCase.revision) {
    setCase(await api(`/cases/${currentCase.case_id}`));
    renderRun();
  }
}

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
    clearTrialSelection();
    if (currentAssessment?.study_id) {
      currentAssessment = null;
      renderAssessment();
    }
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
