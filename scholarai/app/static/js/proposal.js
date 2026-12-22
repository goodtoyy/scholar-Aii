// Proposal generation is explicit: no extra AI calls during investigation.
(() => {
  const button = document.getElementById("generate-proposal");
  const status = document.getElementById("proposal-status");
  const output = document.getElementById("proposal-output");
  let pdfButton = null;
  function clearPdfButton() {
    if (pdfButton) pdfButton.remove();
    pdfButton = null;
  }
  function addPdfButton(data, current) {
    pdfButton = document.createElement("button");
    pdfButton.type = "button";
    pdfButton.className = "secondary-button";
    pdfButton.textContent = "Download research report PDF";
    pdfButton.addEventListener("click", () => {
      if (current !== generation) return;
      try {
        if (!window.jspdf?.jsPDF) throw new Error("PDF library could not load. Check your connection and reload.");
        const doc = new window.jspdf.jsPDF({unit: "mm", format: "a4"});
        let y = 23;
        function write(text, heading = false) {
          doc.setFont("times", heading ? "bold" : "normal");
          doc.setFontSize(heading ? 14 : 12);
          const lines = doc.splitTextToSize(String(text || ""), 170);
          for (const line of lines) {
            if (y > 273) { doc.addPage(); y = 23; }
            doc.text(line, 20, y);
            y += heading ? 7 : 6;
          }
          y += 4;
        }
        write("Research Intelligence Report", true);
        for (const [key, value] of Object.entries(data.sections || {})) {
          write(key.replaceAll("_", " ").replace(/^./, c => c.toUpperCase()), true);
          write(value);
        }
        if (data.references?.length) {
          write("References from this investigation", true);
          for (const ref of data.references) write([ref.title, ref.authors, ref.year, ref.url].filter(Boolean).join(" - "));
        }
        const pages = doc.getNumberOfPages();
        for (let i = 1; i <= pages; i++) {
          doc.setPage(i); doc.setFont("times", "normal"); doc.setFontSize(10);
          doc.text(String(i), 105, 287, {align: "center"});
        }
        doc.save("scholarai-research-intelligence-report.pdf");
      } catch (error) {
        status.textContent = error.message || "PDF download failed.";
      }
    });
    output.before(pdfButton);
  }
  let report = null;
  let generation = 0;
  const originalRender = renderResults;
  renderResults = function(data) {
    generation++;
    clearPdfButton();
    report = data;
    output.replaceChildren();
    status.textContent = "";
    button.disabled = !data.research_idea;
    if (!data.papers_analyzed) status.textContent = "No analyzed evidence. You can generate an unverified hypothesis draft.";
    return originalRender(data);
  };
  button.addEventListener("click", async () => {
    if (!report || !report.research_idea || button.disabled) return;
    const current = ++generation;
    clearPdfButton();
    button.disabled = true;
    output.replaceChildren();
    status.textContent = "Generating your integrated research intelligence report…";
    // Send only the evidence summary, gap nodes and citation metadata.
    const compact = {
      research_idea: report.research_idea, summary: report.summary,
      verdict: report.verdict, papers_analyzed: report.papers_analyzed,
      supporting_evidence: report.supporting_evidence,
      opposing_evidence: report.opposing_evidence, mixed_evidence: report.mixed_evidence,
      limitations: report.limitations, references: report.references,
      knowledge_graph: {nodes: (report.knowledge_graph?.nodes || [])
        .filter(n => ["research_gap", "limitation", "claim", "concept"].includes(n.type))
        .map(n => ({type: n.type, label: n.label, description: n.description, stance: n.stance,
          sources: (n.sources || []).map(s => ({title: s.title}))}))}
    };
    try {
      const response = await fetch("/api/proposal", {
        method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({report: compact, mode: "hypothesis"})
      });
      const data = await readJsonResponse(response);
      if (!response.ok) throw new Error(data.error || "Research report generation failed.");
      if (current !== generation) return;
      const groups = [
        ["AI Hypothesis Generator", ["research_question", "null_hypothesis", "alternative_hypothesis", "variables"]],
        ["AI Research Critic", ["research_critic"]],
        ["Evidence-backed Recommendations", ["evidence_backed_recommendations"]],
        ["Methodology Designer", ["methodology_design", "uncertainties_and_next_steps"]]
      ];
      for (const [title, keys] of groups) {
        const group = document.createElement("section");
        group.className = "evidence-card";
        const groupTitle = document.createElement("h3");
        groupTitle.textContent = title;
        group.append(groupTitle);
        output.append(group);
        for (const key of keys) {
          const value = data.sections?.[key];
          if (!value) continue;
        const section = document.createElement("section");
        section.className = "evidence-card";
        const heading = document.createElement("h4");
        heading.textContent = key.replaceAll("_", " ").replace(/^./, c => c.toUpperCase());
        const paragraph = document.createElement("p");
        paragraph.textContent = value;
        paragraph.style.whiteSpace = "pre-wrap";
        section.append(heading, paragraph);
        group.append(section);
        }
      }
      if (data.references?.length) {
        const heading = document.createElement("h4");
        heading.textContent = "References from this investigation";
        output.append(heading);
        for (const ref of data.references) {
          const p = document.createElement("p");
          p.textContent = [ref.title, ref.authors, ref.year].filter(Boolean).join(" · ");
          if (/^https?:\/\//i.test(ref.url || "")) {
            const a = document.createElement("a");
            a.href = ref.url; a.target = "_blank"; a.rel = "noopener noreferrer";
            a.textContent = " Open paper"; p.append(a);
          }
          output.append(p);
        }
      }
      if (Object.keys(data.sections || {}).length) addPdfButton(data, current);
      status.textContent = data.notice || "Draft generated. Verify before use.";
    } catch (error) {
      if (current === generation) status.textContent = error.message || "Research report generation failed.";
    } finally {
      if (current === generation) button.disabled = false;
    }
  });
})();
