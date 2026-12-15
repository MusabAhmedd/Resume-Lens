"use strict";
const byId = (id) => {
  const el = document.getElementById(id);
  if (!el) {
    console.error(`ResumeLens: missing element #${id}`);
    return document.createElement("div");
  }
  return el;
};
const form = byId("review-form");
const status = byId("form-status");
const demoStatus = byId("demo-status");
const reportStatus = byId("report-status");
const dropzone = byId("dropzone");
const fileInput = byId("resume-file");
const jobDescription = byId("job-description");
const results = byId("results");
const actions = [
  byId("browse"),
  byId("submit"),
  byId("export"),
  byId("delete"),
  ...document.querySelectorAll("[data-sample]"),
];
const order = [
  ["content", "Content"],
  ["structure", "Structure"],
  ["skills", "Skills"],
  ["impact", "Impact"],
  ["ats", "ATS"],
];
let file = null;
let current = null;
let pending = false;

function escapeHtml(text) {
  const div = document.createElement("div");
  div.textContent = text;
  return div.innerHTML;
}
function node(tag, text, className) {
  const el = document.createElement(tag);
  if (text !== undefined) el.textContent = text;
  if (className) el.className = className;
  return el;
}
function say(box, text, alert = false) {
  box.textContent = text;
  box.classList.toggle("error", alert);
}
function busy(value) {
  pending = value;
  document.documentElement.dataset.busy = value ? "true" : "false";
  actions.forEach((button) => {
    button.disabled = value;
  });
}
function formatSize(bytes) {
  return bytes >= 1048576
    ? `${(bytes / 1048576).toFixed(1)} MB`
    : `${Math.max(1, Math.round(bytes / 1024))} KB`;
}
function showFile(selected) {
  dropzone.classList.toggle("has-file", Boolean(selected));
  byId("file-name").textContent = selected
    ? selected.name
    : "Drop your resume here";
  byId("file-guidance").textContent = selected
    ? `${formatSize(selected.size)}, ${selected.name.split(".").pop().toUpperCase()}`
    : "PDF or DOCX, up to 5 MB";
  byId("browse").textContent = selected
    ? "Choose a different file"
    : "Choose a file";
}
function select(selected) {
  if (pending) return;
  file = null;
  showFile(null);
  if (byId("ocr-option")) byId("ocr-option").hidden = true;
  if (byId("ocr")) byId("ocr").checked = false;
  if (!selected) return;
  if (
    !/\.(pdf|docx)$/i.test(selected.name) ||
    selected.size > 5 * 1024 * 1024 ||
    !selected.size
  ) {
    say(status, "Choose a non-empty PDF or DOCX up to 5 MB.", true);
    return;
  }
  file = selected;
  if (byId("ocr-option"))
    byId("ocr-option").hidden = !/\.pdf$/i.test(file.name);
  showFile(selected);
  say(status, "File selected. Ready to analyze.");
}
byId("browse").addEventListener("click", () => fileInput.click());
dropzone.addEventListener("click", (e) => {
  if (pending || e.target === fileInput || e.target.closest("button")) return;
  fileInput.click();
});
fileInput.addEventListener("change", () => {
  select(fileInput.files[0]);
  fileInput.value = "";
});
jobDescription.addEventListener("input", () => {
  byId("jd-count").textContent =
    `${jobDescription.value.length.toLocaleString("en")} / 8,000`;
});
for (const event of ["dragenter", "dragover"])
  dropzone.addEventListener(event, (e) => {
    e.preventDefault();
    if (!pending) dropzone.classList.add("dragging");
  });
for (const event of ["dragleave", "drop"])
  dropzone.addEventListener(event, (e) => {
    e.preventDefault();
    if (event === "drop" || !dropzone.contains(e.relatedTarget))
      dropzone.classList.remove("dragging");
  });
dropzone.addEventListener("drop", (e) => {
  if (pending) return;
  if (e.dataTransfer.files.length !== 1) {
    select(null);
    say(status, "Drop exactly one resume.", true);
    return;
  }
  select(e.dataTransfer.files[0]);
});

async function api(url, options = {}) {
  const response = await fetch(url, {
    ...options,
    cache: "no-store",
    signal: options.signal || AbortSignal.timeout(65000),
  });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    const error = new Error(
      body?.error?.message ||
        `The request couldn't be completed (HTTP ${response.status}).`,
    );
    error.code = body?.error?.code;
    error.status = response.status;
    throw error;
  }
  return response;
}
function headerArray(response, name) {
  try {
    return JSON.parse(response.headers.get(name) || "[]");
  } catch {
    return [];
  }
}
function displayWarnings(warnings) {
  const providerWarning = /model review is (?:unavailable|rate-limited)/;
  const providerUnavailable = warnings.some((warning) =>
    providerWarning.test(warning),
  );
  const otherWarnings = warnings.filter(
    (warning) => !providerWarning.test(warning),
  );
  return providerUnavailable
    ? [
        "AI model review was unavailable for some checks. Local rules filled the gaps.",
        ...otherWarnings,
      ]
    : warnings;
}
function chips(values) {
  if (!values.length) return node("p", "None identified.", "empty-copy");
  const list = node("ul", undefined, "chips");
  values.forEach((value) => list.append(node("li", value, "chip")));
  return list;
}
function drawRadar(scores) {
  const svg = byId("radar");
  svg.replaceChildren();
  const svgNode = (tag, attributes) => {
    const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
    Object.entries(attributes).forEach(([key, value]) =>
      el.setAttribute(key, value),
    );
    return el;
  };
  const point = (i, radius) => {
    const angle = (i * 2 * Math.PI) / 5 - Math.PI / 2;
    return [150 + Math.cos(angle) * radius, 105 + Math.sin(angle) * radius];
  };
  const polygon = (radii, cls) =>
    svgNode("polygon", {
      points: radii.map((radius, i) => point(i, radius).join(",")).join(" "),
      class: cls,
    });
  [19, 38, 57, 76].forEach((radius) =>
    svg.append(polygon(Array(5).fill(radius), "radar-grid")),
  );
  order.forEach(([, label], i) => {
    const [x2, y2] = point(i, 76);
    svg.append(
      svgNode("line", { x1: 150, y1: 105, x2, y2, class: "radar-grid" }),
    );
    const [x, y] = point(i, 102);
    const name = svgNode("text", {
      x,
      y: Math.max(13, y),
      class: "radar-label",
    });
    name.textContent = label;
    svg.append(name);
  });
  svg.append(
    polygon(
      order.map(([key]) => (76 * scores[key]) / 100),
      "radar-data",
    ),
  );
  byId("score-values").replaceChildren(
    ...order.map(([key, label]) => {
      const li = node("li", `${label} `);
      li.append(node("b", scores[key]));
      return li;
    }),
  );
}
function render(report, mode, warnings, notes, evidence, quickWins) {
  const labels = {
    sample: "Sample data, rules-only demo",
    rules: "Rules-only review, no AI provider used",
    partial: "Partial AI review, rules fill unavailable checks",
    ai: "AI-assisted review, fixed rubric plus model judgment",
  };
  byId("report-subtitle").textContent = labels[mode] || "Resume evaluation";
  const warningList = byId("warnings");
  const visibleWarnings = displayWarnings(warnings);
  warningList.replaceChildren(
    ...visibleWarnings.map((item) => node("li", item)),
  );
  warningList.hidden = !visibleWarnings.length;
  byId("score-value").textContent = report.overall;
  byId("gauge").setAttribute(
    "aria-label",
    `Overall score: ${report.overall} out of 100`,
  );
  const band =
    report.overall >= 80 ? "good" : report.overall >= 60 ? "fair" : "low";
  byId("gauge").dataset.band = band;
  const ring = byId("score-ring");
  ring.style.strokeDasharray = "0 100";
  ring.getBoundingClientRect();
  requestAnimationFrame(() => {
    ring.style.strokeDasharray = `${report.overall} 100`;
  });
  byId("score-label").textContent =
    report.overall >= 80
      ? "Strong fundamentals"
      : report.overall >= 60
        ? "Clear room to improve"
        : "Start with the high-priority edits";
  drawRadar(report.subscores);
  const jd = byId("jd-result");
  if (report.jd_match) {
    jd.replaceChildren(
      node("strong", `${report.jd_match.score}%`, "jd-number"),
      node(
        "p",
        "Exact-match coverage of extracted terms. This is not a hiring prediction.",
      ),
    );
    if (report.jd_match.missing_skills.length)
      jd.append(
        node("p", "Missing from the resume:"),
        chips(report.jd_match.missing_skills),
      );
    else jd.append(node("p", "No extracted terms were missing."));
  } else
    jd.replaceChildren(
      node(
        "p",
        "No match available. Paste a job description with explicit skill requirements to compare.",
      ),
    );
  const rewrites = byId("rewrites");
  rewrites.replaceChildren();
  for (const item of report.suggestions) {
    const card = node("article", undefined, "rewrite");
    const top = node("header");
    top.append(
      node("span", item.priority, `priority ${item.priority}`),
      node("h3", item.section),
    );
    const sides = node("div", undefined, "comparison");
    if (!item.original) sides.classList.add("single");
    for (const [label, text] of [
      ["Original", item.original],
      ["Rewrite example", item.rewrite],
    ].filter(([, text]) => text)) {
      const side = node("div");
      side.append(node("b", label), node("p", text));
      sides.append(side);
    }
    card.append(top, node("p", item.issue), sides);
    rewrites.append(card);
  }
  if (!report.suggestions.length)
    rewrites.append(
      node("p", "No evidence-backed rewrite was identified.", "empty-copy"),
    );
  byId("skills").replaceChildren(
    ...Object.entries(report.skills).map(([group, values]) => {
      const card = node("div");
      card.append(
        node("h3", group.charAt(0).toUpperCase() + group.slice(1)),
        chips(values),
      );
      return card;
    }),
  );
  byId("structure").replaceChildren(...notes.map((note) => node("li", note)));
  byId("ats").replaceChildren(
    ...(report.ats_issues.length
      ? report.ats_issues
      : ["No basic ATS issues were flagged."]
    ).map((note) => node("li", note)),
  );
  results.hidden = false;
  // Display the uploaded resume text with inline highlights
  const resumeTextEl = byId("resume-text");
  const ev = evidence || [];
  if (report.parsed_text) {
    const lines = report.parsed_text.split("\n");
    // Build per-line highlight class from evidence
    const lineClass = new Map();
    for (const item of ev) {
      if (item.line_start) {
        for (
          let ln = item.line_start;
          ln <= (item.line_end || item.line_start);
          ln++
        ) {
          const prev = lineClass.get(ln) || "none";
          let cls = "none";
          if (item.points_delta > 0) cls = "earned";
          else if (item.severity === "warn" || item.severity === "error")
            cls = "lost";
          if (prev === "none" || (cls === "earned" && prev !== "earned")) {
            lineClass.set(ln, cls);
          }
        }
      }
    }
    const html = lines
      .map((line, i) => {
        const ln = i + 1;
        const cls = lineClass.get(ln);
        const escaped = escapeHtml(line);
        if (!line.trim()) return escaped;
        if (cls === "earned")
          return `<mark class="mark-earned">${escaped}</mark>`;
        if (cls === "lost") return `<mark class="mark-lost">${escaped}</mark>`;
        if (cls === "warn") return `<mark class="mark-warn">${escaped}</mark>`;
        return escaped;
      })
      .join("\n");
    resumeTextEl.innerHTML = html;
  } else {
    resumeTextEl.textContent = "Resume text not available.";
  }
  // Problems and fixes, paired so each problem sits beside its fix
  const pairs = byId("pairs");
  pairs.replaceChildren();
  for (const item of report.suggestions) {
    const pair = node("article", undefined, "pair");
    const problem = node("div", undefined, "pair-problem");
    const heading = node("h4");
    heading.append(
      node("span", "Problem"),
      node("span", item.priority, `problem-tag ${item.priority}`),
    );
    problem.append(heading, node("p", item.issue));
    if (item.original) problem.append(node("p", item.original, "orig"));
    const fix = node("div", undefined, "pair-fix");
    fix.append(node("h4", "Try this"), node("p", item.rewrite || item.issue));
    pair.append(problem, fix);
    pairs.append(pair);
  }
  if (!report.suggestions.length)
    pairs.append(
      node(
        "p",
        "No specific problems detected. Your resume looks solid.",
        "empty-copy",
      ),
    );
  // Render evidence / Why this score
  renderEvidence(ev);
  // Render Quick Wins
  const qw = byId("quick-wins");
  qw.replaceChildren();
  if (quickWins && quickWins.length) {
    const total = quickWins.reduce((sum, w) => sum + w.score_gain, 0);
    qw.append(node("p", `Up to +${total} points available`, "qw-total"));
    const list = node("ul", undefined, "quick-wins-list");
    for (const w of quickWins) {
      const li = node("li");
      const text = node("div", undefined, "qw-text");
      text.append(
        node("p", w.message),
        node(
          "span",
          `Improves ${w.dimension}, about ${w.effort_minutes} min`,
          "qw-meta",
        ),
      );
      li.append(
        node("span", `+${w.score_gain}`, "qw-gain"),
        text,
        node("span", w.priority, `problem-tag ${w.priority}`),
      );
      list.append(li);
    }
    qw.append(list);
  } else {
    qw.append(
      node(
        "p",
        "No quick wins found. Your resume is in great shape.",
        "empty-copy",
      ),
    );
  }
  // Render Bullet Lab
  const currentText = report.parsed_text || "";
  renderBulletLab(report.suggestions, currentText);
  renderSkillAudit(report.skill_audit || []);
  renderSkimSummary(report.skim_summary);
  renderATSSimulation(report.ats_simulations);
  byId("results-title").focus({ preventScroll: true });
  results.scrollIntoView({ block: "start" });
}

let currentFilter = { dim: "all", sev: "all" };

function renderEvidence(evidence) {
  const list = byId("evidence-list");
  const empty = byId("evidence-empty");
  list.replaceChildren();
  const dims = ["content", "structure", "skills", "impact", "ats"];
  const dimLabels = {
    content: "Content",
    structure: "Structure",
    skills: "Skills",
    impact: "Impact",
    ats: "ATS",
  };
  let hasAny = false;
  for (const dim of dims) {
    if (currentFilter.dim !== "all" && currentFilter.dim !== dim) continue;
    const items = evidence.filter(
      (e) =>
        e.dimension === dim &&
        (currentFilter.sev === "all" || e.severity === currentFilter.sev),
    );
    if (!items.length) continue;
    hasAny = true;
    const total = items.reduce((sum, e) => sum + e.points_delta, 0);
    const dimHeader = node("div");
    dimHeader.className = "evidence-dim-total";
    dimHeader.append(
      node("span", dimLabels[dim]),
      node("span", `${total > 0 ? "+" : ""}${total} points`),
    );
    list.append(dimHeader);
    for (const item of items) {
      const card = node(
        "article",
        undefined,
        `evidence-item severity-${item.severity}`,
      );
      const header = node("div", undefined, "evidence-header");
      header.append(
        node(
          "span",
          String(item.rule_id).replace(/[_-]+/g, " "),
          "evidence-rule",
        ),
        node(
          "span",
          `${item.points_delta > 0 ? "+" : ""}${item.points_delta}`,
          `evidence-points ${item.points_delta > 0 ? "positive" : "zero"}`,
        ),
      );
      card.append(header);
      card.append(node("p", item.message, "evidence-message"));
      if (item.snippet) {
        card.append(node("span", item.snippet, "evidence-snippet"));
      }
      list.append(card);
    }
  }
  empty.hidden = hasAny;
  list.hidden = !hasAny;
}

function renderBulletLab(suggestions, currentText) {
  const container = byId("bullet-lab");
  container.replaceChildren();
  const weakBullets = suggestions.filter(
    (s) => s.original && s.original.trim(),
  );
  if (!weakBullets.length) {
    container.append(node("p", "No weak bullets to rewrite.", "empty-copy"));
    return;
  }
  for (const suggestion of weakBullets) {
    const item = node("article", undefined, "bullet-item");
    const orig = node("div", suggestion.original, "bullet-original");
    item.append(orig);
    const form = node("div", undefined, "bullet-form");
    const fields = [
      ["metric", "Metric (e.g., 40% gain, $50K saved)"],
      ["scope", "Scope (e.g., users, records, devices)"],
      ["tool", "Tool (e.g., Python, TensorFlow)"],
      ["outcome", "Outcome (e.g., faster, cheaper, safer)"],
    ];
    const inputs = {};
    for (const [key, placeholder] of fields) {
      const label = node("label", key.charAt(0).toUpperCase() + key.slice(1));
      const input = node("input");
      input.type = "text";
      input.placeholder = placeholder;
      input.dataset.field = key;
      inputs[key] = input;
      form.append(label, input);
    }
    item.append(form);
    const rewrite = node("div", undefined, "bullet-rewrite");
    item.append(rewrite);
    const actions = node("div", undefined, "bullet-actions");
    const applyBtn = node("button", "Apply rewrite", "button secondary");
    applyBtn.type = "button";
    applyBtn.dataset.original = suggestion.original;
    applyBtn.disabled = true;
    applyBtn.title = "Fill in at least one field to apply";
    actions.append(applyBtn);
    item.append(actions);
    container.append(item);
    function updateRewrite() {
      const vals = {};
      for (const [key, input] of Object.entries(inputs)) {
        vals[key] = input.value.trim();
      }
      const hasAny = Object.values(vals).some((v) => v.length > 0);
      applyBtn.disabled = !hasAny;
      applyBtn.title = hasAny ? "" : "Fill in at least one field to apply";
      const parts = [];
      if (vals.metric) parts.push(`Accomplished ${vals.metric}`);
      if (vals.scope) parts.push(`as measured by ${vals.scope}`);
      if (vals.tool) parts.push(`using ${vals.tool}`);
      if (vals.outcome) parts.push(`resulting in ${vals.outcome}`);
      const placeholders = [];
      if (!vals.metric) placeholders.push("[metric]");
      if (!vals.scope) placeholders.push("[scope]");
      if (!vals.tool) placeholders.push("[tool]");
      if (!vals.outcome) placeholders.push("[outcome]");
      let text;
      if (parts.length) {
        text = parts.join(" ");
        if (placeholders.length) text += ` ${placeholders.join(", ")}`;
      } else {
        text = placeholders.join(", ");
      }
      rewrite.textContent = text;
    }
    for (const input of Object.values(inputs)) {
      input.addEventListener("input", updateRewrite);
    }
    updateRewrite();
    applyBtn.addEventListener("click", async () => {
      const vals = {};
      for (const [key, input] of Object.entries(inputs)) {
        vals[key] = input.value.trim();
      }
      const parts = [];
      if (vals.metric) parts.push(`Accomplished ${vals.metric}`);
      if (vals.scope) parts.push(`as measured by ${vals.scope}`);
      if (vals.tool) parts.push(`using ${vals.tool}`);
      if (vals.outcome) parts.push(`resulting in ${vals.outcome}`);
      if (!parts.length) return;
      const newText = currentText.replace(suggestion.original, parts.join(" "));
      try {
        const response = await fetch("/api/rewrite-score", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ text: newText }),
        });
        if (!response.ok) throw new Error("Re-score failed");
        const result = await response.json();
        applyBtn.textContent = "Applied";
        applyBtn.disabled = true;
        say(
          byId("report-status"),
          `Re-scored: overall ${result.overall} (was ${document.getElementById("score-value").textContent})`,
        );
      } catch (error) {
        say(byId("report-status"), error.message, true);
      }
    });
  }
}

function renderSkillAudit(skillAudit) {
  const container = byId("skill-audit");
  container.replaceChildren();
  if (!skillAudit || !skillAudit.length) {
    container.append(node("p", "No skill audit data.", "empty-copy"));
    return;
  }
  const table = node("table");
  const headerRow = node("tr");
  for (const h of ["Skill", "Category", "Status", "Evidence", "Suggestion"]) {
    headerRow.append(node("th", h));
  }
  const thead = node("thead");
  thead.append(headerRow);
  table.append(thead);
  const tbody = node("tbody");
  const statusBadge = (status) => {
    const b = node("span", status, `skill-badge ${status}`);
    return b;
  };
  for (const item of skillAudit) {
    const row = node("tr");
    const statusCell = node("td");
    statusCell.append(statusBadge(item.status));
    row.append(
      node("td", item.skill),
      node(
        "td",
        item.category.charAt(0).toUpperCase() + item.category.slice(1),
      ),
      statusCell,
      node("td", item.evidence_line ? item.evidence_line.slice(0, 60) : "—"),
      node("td", item.suggestion || "—"),
    );
    tbody.append(row);
  }
  table.append(tbody);
  container.append(table);
}

function renderSkimSummary(skim) {
  const container = byId("skim-summary");
  container.replaceChildren();
  if (!skim) {
    container.append(node("p", "No skim data.", "empty-copy"));
    return;
  }
  const grid = node("div", undefined, "skim-grid");
  const score = node("div", undefined, "skim-score");
  score.append(node("strong", skim.score), node("span", "out of 100"));
  const seen = node("div", undefined, "skim-col");
  const seenList = node("ul");
  for (const item of skim.seen_first)
    seenList.append(node("li", `${item.what} (${item.where})`));
  seen.append(node("h4", "Likely seen first"), seenList);
  const missing = node("div", undefined, "skim-col");
  const missingList = node("ul");
  if (skim.missing_or_buried.length) {
    for (const m of skim.missing_or_buried) missingList.append(node("li", m));
  } else {
    missingList.append(node("li", "Key information is well positioned."));
  }
  missing.append(node("h4", "Missing or buried"), missingList);
  grid.append(score, seen, missing);
  container.append(grid, node("p", skim.summary, "skim-summary-text"));
}

function renderATSSimulation(sim) {
  const container = byId("ats-sim");
  container.replaceChildren();
  if (!sim || !sim.profiles?.length) {
    container.append(node("p", "No ATS simulation data.", "empty-copy"));
    return;
  }
  for (const p of sim.profiles) {
    const card = node("article", undefined, "ats-profile");
    const header = node("div", undefined, "ats-profile-header");
    const scoreClass =
      p.safety_score >= 80 ? "good" : p.safety_score >= 60 ? "warn" : "bad";
    header.append(
      node(
        "span",
        p.profile.charAt(0).toUpperCase() + p.profile.slice(1),
        "ats-profile-name",
      ),
      node("span", `${p.safety_score}/100`, `ats-profile-score ${scoreClass}`),
    );
    card.append(header);
    card.append(node("div", p.extracted_text_preview, "ats-preview"));
    const sectionsEl = node(
      "div",
      `Sections detected: ${p.sections_detected.join(", ") || "none"}`,
      "ats-sections",
    );
    card.append(sectionsEl);
    if (p.parse_failures.length) {
      const failList = node("ul", undefined, "ats-failures");
      for (const f of p.parse_failures) {
        failList.append(node("li", f));
      }
      card.append(failList);
    }
    container.append(card);
  }
}

let evidenceData = [];
let filtersBound = false;
function setupEvidenceFilters(evidence) {
  evidenceData = evidence;
  if (filtersBound) return;
  filtersBound = true;
  for (const btn of document.querySelectorAll(".filter-chip")) {
    btn.addEventListener("click", () => {
      currentFilter = {
        dim: btn.dataset.dim || "all",
        sev: btn.dataset.sev || "all",
      };
      document
        .querySelectorAll(".filter-chip")
        .forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      renderEvidence(evidenceData);
    });
  }
}
async function review(path, data, box) {
  if (pending) return;
  busy(true);
  say(box, "Analyzing the resume…");
  say(reportStatus, "");
  try {
    const response = await api(path, { method: "POST", body: data });
    const report = await response.json();
    const old = current;
    current = report.id;
    if (old && old !== current) {
      try {
        await api(`/api/report/${old}`, {
          method: "DELETE",
          signal: AbortSignal.timeout(5000),
        });
      } catch (error) {
        if (error.status !== 404)
          say(
            reportStatus,
            "The previous report could not be deleted. It will expire automatically.",
            true,
          );
      }
    }
    render(
      report,
      response.headers.get("X-Report-Mode"),
      headerArray(response, "X-Report-Warnings"),
      headerArray(response, "X-Report-Structure"),
      report.evidence || [],
      report.quick_wins || [],
    );
    setupEvidenceFilters(report.evidence || []);
    say(box, "Review ready.");
  } catch (error) {
    if (error.code === "scanned_pdf" && byId("ocr-option")) {
      byId("ocr-option").hidden = false;
      byId("ocr").focus();
    }
    say(
      box,
      error.name === "TimeoutError"
        ? "The review took too long. Please try again."
        : error.message,
      true,
    );
  } finally {
    busy(false);
  }
}
form.addEventListener("submit", (e) => {
  e.preventDefault();
  if (!file) {
    say(status, "Select a PDF or DOCX resume first.", true);
    byId("browse").focus();
    return;
  }
  const consent = byId("consent");
  const payload = new FormData(form);
  if (consent) payload.set("ai_consent", consent.checked ? "1" : "0");
  payload.set("file", file, file.name);
  review("/api/evaluate", payload, status);
});
document
  .querySelectorAll("[data-sample]")
  .forEach((button) =>
    button.addEventListener("click", () =>
      review(`/api/demo/${button.dataset.sample}`, undefined, demoStatus),
    ),
  );
byId("export").addEventListener("click", async () => {
  if (pending || !current) return;
  busy(true);
  say(reportStatus, "Preparing your PDF…");
  try {
    const response = await api(`/api/report/${current}/pdf`);
    const href = URL.createObjectURL(await response.blob());
    const link = node("a");
    link.href = href;
    link.download = "resume-evaluation.pdf";
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(href), 2000);
    say(reportStatus, "PDF ready. Check your downloads.");
  } catch (error) {
    say(reportStatus, error.message, true);
  } finally {
    busy(false);
  }
});
byId("delete").addEventListener("click", async () => {
  if (pending || !current) return;
  busy(true);
  say(reportStatus, "Deleting the report…");
  try {
    await api(`/api/report/${current}`, { method: "DELETE" }).catch((error) => {
      if (error.status !== 404) throw error;
    });
    current = null;
    results.hidden = true;
    for (const id of [
      "warnings",
      "rewrites",
      "skills",
      "structure",
      "ats",
      "jd-result",
      "score-value",
      "score-values",
      "radar",
    ])
      byId(id).replaceChildren();
    select(null);
    file = null;
    fileInput.value = "";
    showFile(null);
    if (byId("ocr-option")) byId("ocr-option").hidden = true;
    jobDescription.value = "";
    byId("jd-count").textContent = "0 / 8,000";
    if (byId("consent")) byId("consent").checked = false;
    say(demoStatus, "");
    say(
      status,
      "Report removed from the server. Exported copies are unchanged.",
    );
    busy(false);
    byId("browse").focus();
    byId("workspace").scrollIntoView({ block: "start" });
  } catch (error) {
    say(reportStatus, error.message, true);
  } finally {
    busy(false);
  }
});
