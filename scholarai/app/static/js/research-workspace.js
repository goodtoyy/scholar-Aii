/* Additive workspace: never replace the evidence, references, graph or proposal. */
(() => {
  const panel = document.querySelector("#research-workspace");
  if (!panel) return;
  const gapSelect = panel.querySelector("#workspace-gap");
  const status = panel.querySelector("#workspace-status");
  const output = panel.querySelector("#workspace-output");
  const buttons = [...panel.querySelectorAll("[data-research-action]")];
  let report = null, gaps = [], generation = 0;
  const originalRender = renderResults;
  renderResults = function(data) {
    generation++;
    report = data;
    gaps = (data.knowledge_graph?.nodes || []).filter(n => n.type === "research_gap" || n.type === "limitation");
    gapSelect.replaceChildren(new Option("Entire investigation", ""));
    gaps.forEach((gap, i) => gapSelect.add(new Option(gap.label || "Research gap " + (i + 1), String(i))));
    output.replaceChildren();
    gapSelect.disabled = false;
    status.textContent = data.papers_analyzed ? "" : "Analyze papers before using research tools.";
    buttons.forEach(b => b.disabled = !data.papers_analyzed);
    return originalRender(data);
  };
  const labels = {hypotheses: "Hypothesis generator", critic: "Research critic",
    recommendations: "Evidence-backed recommendations", methodology: "Methodology designer"};
  buttons.forEach(button => button.addEventListener("click", async () => {
    if (!report?.papers_analyzed) return;
    const action = button.dataset.researchAction;
    const selected = gapSelect.value === "" ? null : gaps[Number(gapSelect.value)];
    const gap = selected ? {label: selected.label, description: selected.description,
      sources: selected.sources || []} : null;
    const current = ++generation;
    buttons.forEach(b => b.disabled = true);
    gapSelect.disabled = true;
    output.replaceChildren();
    status.textContent = "Generating " + labels[action].toLowerCase() + "…";
    try {
      const response = await fetch("/api/research-tools", {
        method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({action, report: {research_idea: report.research_idea, summary: report.summary, verdict: report.verdict, papers_analyzed: report.papers_analyzed, references: report.references, supporting_evidence: report.supporting_evidence, opposing_evidence: report.opposing_evidence, mixed_evidence: report.mixed_evidence, limitations: report.limitations, knowledge_graph: {nodes: gaps.map(n => ({type: n.type, label: n.label, description: n.description, sources: n.sources}))}}, gap})
      });
      const data = await readJsonResponse(response);
      if (!response.ok) throw new Error(data.error || "Research tool failed.");
      if (current !== generation) return;
      const heading = document.createElement("h4");
      heading.textContent = labels[action];
      output.append(heading);
      for (const [key, value] of Object.entries(data.sections || {})) {
        const card = document.createElement("article");
        card.className = "evidence-card";
        const title = document.createElement("h4");
        title.textContent = key.replaceAll("_", " ");
        const body = document.createElement("p");
        body.style.whiteSpace = "pre-wrap";
        body.textContent = value;
        card.append(title, body);
        output.append(card);
      }
      if (data.references?.length) {
        const title = document.createElement("h4");
        title.textContent = "References from this investigation";
        output.append(title);
        appendSourceLinks(output, data.references);
      }
      status.textContent = data.notice || "Draft ready. Verify before use.";
    } catch (error) {
      if (current === generation) status.textContent = error.message || "Research tool failed. Please try again.";
    } finally {
      if (current === generation) {
        buttons.forEach(b => b.disabled = false);
        gapSelect.disabled = false;
      }
    }
  }));
})();
