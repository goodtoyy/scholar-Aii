const researchForm = document.querySelector("#research-form");
const statusMessage = document.querySelector("#analysis-status");
const resultsSection = document.querySelector("#results");
const submitButton = researchForm?.querySelector('button[type="submit"]');

fetch("/api/providers")
  .then(response => response.ok ? response.json() : null)
  .then(data => {
    if (!data?.status) return;
    const provider = data.status.provider === "gemini" ? "Gemini" : data.status.provider;
    statusMessage.textContent = "AI provider: " + provider + ". Ready when you are.";
  })
  .catch(() => {});

async function readJsonResponse(response) {
  const body = await response.text();
  if (!body.trim()) {
    throw new Error(response.ok
      ? "The server returned an empty response. Please try again."
      : "The server could not complete the request (HTTP " + response.status + "). Please try again.");
  }

  let data;
  try {
    data = JSON.parse(body);
  } catch {
    throw new Error(
      "The server returned an invalid response (HTTP " + response.status + "). Please try again."
    );
  }

  if (!data || typeof data !== "object" || Array.isArray(data)) {
    throw new Error("The server returned an unexpected response. Please try again.");
  }
  return data;
}

function makeText(tag, className, value) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  element.textContent = value ?? "";
  return element;
}

function renderList(container, items, emptyMessage) {
  container.replaceChildren();
  if (!Array.isArray(items) || items.length === 0) {
    container.append(makeText("p", "muted", emptyMessage));
    return;
  }

  for (const item of items) {
    if (typeof item === "string") {
      container.append(makeText("p", "muted", item));
      continue;
    }
    if (!item || typeof item !== "object") continue;

    const card = makeText("article", "evidence-card", "");
    card.append(makeText("h4", "", item.title || item.name || "Paper details unavailable"));
    if (item.authors) card.append(makeText("p", "muted", item.authors));

    const categories = Array.isArray(item.research_categories)
      ? item.research_categories.join(" · ") : "";
    const metadata = [
      item.relevance_level ? "Relevance: " + item.relevance_level : "",
      Number.isFinite(item.relevance_score) ? "Score: " + item.relevance_score + "/100" : "",
      item.study_type || "",
      categories,
    ].filter(Boolean).join(" | ");
    if (metadata) card.append(makeText("p", "muted", metadata));

    const details = item.reason || item.quality_notes || item.summary || item.abstract;
    if (details) card.append(makeText("p", "", details));
    if (item.study_design) {
      card.append(makeText("p", "muted", "Study design: " + item.study_design));
    }
    if (item.url) {
      const link = document.createElement("a");
      link.href = item.url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.textContent = "Open source";
      card.append(link);
    }
    container.append(card);
  }
}

function renderResults(data) {
  const summary = document.querySelector("#result-summary");
  const originalHypothesis = document.querySelector("#original-hypothesis");
  const verdict = document.querySelector("#result-verdict");
  const retrievalStatus = document.querySelector("#retrieval-status");
  const supporting = document.querySelector("#supporting-evidence");
  const opposing = document.querySelector("#opposing-evidence");
  const mixed = document.querySelector("#mixed-evidence");
  const limitations = document.querySelector("#study-limitations");
  const assessments = document.querySelector("#paper-assessments");
  const references = document.querySelector("#references");

  summary.textContent = data.summary || "The investigation is complete.";
  verdict.textContent = data.verdict || "Inconclusive";
  verdict.dataset.verdict = (data.verdict || "inconclusive").toLowerCase();
  if (originalHypothesis) {
    originalHypothesis.textContent = data.research_idea
      ? "Original hypothesis: " + data.research_idea
      : "";
  }

  const retrieval = data.retrieval || {};
  const screening = data.screening || {};
  const sourceNames = Array.isArray(retrieval.sources) ? retrieval.sources.join(", ") : "";
  const retrieved = Number.isFinite(data.papers_retrieved) ? data.papers_retrieved : 0;
  const selected = Number.isFinite(data.papers_selected) ? data.papers_selected : 0;
  const analyzed = Number.isFinite(data.papers_analyzed) ? data.papers_analyzed : 0;
  retrievalStatus.textContent =
    "Retrieved " + retrieved + "; selected " + selected + "; analyzed " + analyzed + ". " +
    "Screening: " + (screening.direct || 0) + " direct, " +
    (screening.partial || 0) + " partial, " + (screening.weak || 0) + " weak. " +
    (sourceNames ? "Sources: " + sourceNames + ". " : "") +
    (Array.isArray(retrieval.extracted_keywords) && retrieval.extracted_keywords.length
      ? "Extracted keywords: " + retrieval.extracted_keywords.join(", ") + ". " : "") +
    (Array.isArray(retrieval.research_domains) && retrieval.research_domains.length
      ? "Detected research domains: " + retrieval.research_domains.join(", ") + ". " : "") +
    (Array.isArray(retrieval.queries) && retrieval.queries.length
      ? "Expanded search queries: " + retrieval.queries.join("; ") + ". " : "") +
    (retrieval.note ? "API note: " + retrieval.note : "");

  renderList(supporting, data.supporting_evidence, "No clear supporting evidence was identified.");
  renderList(opposing, data.opposing_evidence, "No clear opposing evidence was identified.");
  renderList(mixed, data.mixed_evidence, "No mixed or inconclusive evidence was identified.");
  renderList(limitations, data.limitations, "No additional limitations were returned.");
  renderList(assessments, data.paper_assessments, "No paper assessments were available.");
  renderList(references, data.references, "No references were used in the analysis.");
  renderDiscoveredPapers(data.discovered_papers || []);
  resultsSection.hidden = false;
  renderKnowledgeGraph(data.knowledge_graph);
  renderEvidenceExplorer(data.knowledge_graph);
  resultsSection.hidden = false;
  resultsSection.scrollIntoView({ behavior: "smooth", block: "start" });
}

if (researchForm && statusMessage) {
  researchForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const idea = document.querySelector("#research-idea")?.value.trim();

    if (!idea) {
      statusMessage.textContent = "Enter a research question or hypothesis first.";
      return;
    }

    submitButton.disabled = true;
    submitButton.textContent = "Investigating…";
    statusMessage.textContent =
      "Searching multiple queries, screening papers, categorizing studies, and analyzing relevant abstracts…";
    resultsSection.hidden = true;

    try {
      const response = await fetch("/api/investigate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ research_idea: idea }),
      });
      const data = await readJsonResponse(response);
      if (!response.ok) throw new Error(data.error || "The investigation failed.");
      renderResults(data);
      statusMessage.textContent =
        "Investigation completed. Review relevance screening, paper categories, evidence, and limitations.";
    } catch (error) {
      statusMessage.textContent = error.message || "Could not complete the investigation. Please try again.";
    } finally {
      submitButton.disabled = false;
      submitButton.textContent = "Investigate";
    }
  });
}


let knowledgeNetwork = null;

function appendSourceLinks(container, sources) {
  if (!Array.isArray(sources) || !sources.length) return;
  const list = document.createElement("ul");
  list.className = "graph-source-list";
  for (const source of sources) {
    if (!source || !source.title) continue;
    const item = document.createElement("li");
    if (source.url && (source.url.startsWith("https://") || source.url.startsWith("http://"))) {
      const link = document.createElement("a");
      link.href = source.url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.textContent = source.title;
      item.append(link);
    } else {
      item.textContent = source.title;
    }
    const meta = [source.authors, source.year, source.journal, source.doi ? "DOI: " + source.doi : ""].filter(Boolean).join(" · ");
    if (meta) item.append(makeText("small", "muted", " — " + meta));
    list.append(item);
  }
  if (list.children.length) container.append(list);
}

function showKnowledgeDetails(item, isEdge = false) {
  const panel = document.querySelector("#knowledge-node-details");
  if (!panel || !item) return;
  panel.replaceChildren();
  panel.append(makeText("strong", "", isEdge ? (item.relation || "Connection").replaceAll("_", " ") : item.label));
  if (!isEdge && item.type) {
    panel.append(makeText("p", "graph-type-label", item.type.replaceAll("_", " ")));
  }
  if (item.description || item.evidence) panel.append(makeText("p", "", item.description || item.evidence));
  if (item.authors) panel.append(makeText("p", "muted", "Authors: " + item.authors));
  if (item.source && !isEdge) panel.append(makeText("p", "muted", "Source: " + item.source));
  if (item.journal) panel.append(makeText("p", "muted", "Journal: " + item.journal));
  if (item.year) panel.append(makeText("p", "muted", "Publication year: " + item.year));
  if (item.doi) panel.append(makeText("p", "muted", "DOI: " + item.doi));
  if (item.stance) panel.append(makeText("p", "muted", "Evidence direction: " + item.stance));
  if (item.confidence) panel.append(makeText("p", "muted", "Confidence: " + item.confidence));
  if (item.abstract) panel.append(makeText("p", "", item.abstract));
  appendSourceLinks(panel, item.sources || (item.type === "paper" ? [{
    title: item.label, url: item.url, year: item.year, authors: item.authors,
    doi: item.doi, journal: item.journal, abstract: item.description,
  }] : []));
}

function renderTreeGroup(container, title, nodes) {
  if (!nodes.length) return;
  const section = document.createElement("section");
  section.className = "tree-group";
  section.append(makeText("h4", "", title));
  for (const node of nodes) {
    const details = document.createElement("details");
    details.className = "tree-item";
    const summary = document.createElement("summary");
    summary.textContent = node.label;
    details.append(summary);
    if (node.description) details.append(makeText("p", "", node.description));
    if (node.stance) details.append(makeText("p", "muted", "Evidence direction: " + node.stance));
    appendSourceLinks(details, node.sources || (node.type === "paper" ? [{
      title: node.label, url: node.url, year: node.year, authors: node.authors,
    }] : []));
    section.append(details);
  }
  container.append(section);
}

function renderKnowledgeTree(graph) {
  const tree = document.querySelector("#knowledge-graph-tree");
  if (!tree) return;
  tree.replaceChildren();
  const root = (graph.nodes || []).find(node => node.type === "hypothesis");
  if (root) {
    const rootCard = makeText("div", "tree-root", root.label);
    tree.append(rootCard);
  }
  const nodes = graph.nodes || [];
  renderTreeGroup(tree, "Concepts and mechanisms", nodes.filter(node => node.type === "concept"));
  renderTreeGroup(tree, "Claims and evidence", nodes.filter(node => node.type === "claim"));
  renderTreeGroup(tree, "Research gaps", nodes.filter(node => node.type === "research_gap"));
  renderTreeGroup(tree, "Study limitations", nodes.filter(node => node.type === "limitation"));
  renderTreeGroup(tree, "Retrieved papers", nodes.filter(node => node.type === "paper"));
  if (tree.children.length <= (root ? 1 : 0)) {
    tree.append(makeText("p", "muted", "No evidence-linked concepts were extracted. The retrieved papers are still listed in the report."));
  }
}

function renderKnowledgeGraph(graph) {
  const panel = document.querySelector("#knowledge-map-panel");
  const networkElement = document.querySelector("#knowledge-graph-network");
  const treeElement = document.querySelector("#knowledge-graph-tree");
  const statsElement = document.querySelector("#knowledge-graph-stats");
  const noticeElement = document.querySelector("#knowledge-graph-notice");
  if (!panel || !networkElement || !treeElement || !statsElement) return;

  const safeGraph = graph && typeof graph === "object" ? graph : { nodes: [], edges: [], summary: {} };
  const nodes = Array.isArray(safeGraph.nodes) ? safeGraph.nodes : [];
  const edges = Array.isArray(safeGraph.edges) ? safeGraph.edges : [];
  const summary = safeGraph.summary || {};
  statsElement.replaceChildren();
  let statDetails = document.querySelector("#knowledge-stat-details");
  if (!statDetails) { statDetails = document.createElement("aside"); statDetails.id = "knowledge-stat-details"; statDetails.hidden = true; statsElement.after(statDetails); }
  for (const [label, value] of [
    ["Nodes", summary.nodes ?? nodes.length],
    ["Connections", summary.connections ?? edges.length],
    ["Papers", summary.papers ?? 0],
    ["Concepts", summary.concepts ?? 0],
    ["Claims", summary.claims ?? 0],
    ["Research gaps", summary.research_gaps ?? 0],
    ["Limitations", summary.limitations ?? 0],
    ["Paper links", summary.paper_relationships ?? 0],
  ]) {
    const stat = document.createElement("button");
    stat.type = "button";
    stat.className = "graph-stat graph-stat-button";
    stat.dataset.stat = label.toLowerCase().replaceAll(" ", "_");
    stat.setAttribute("aria-label", "View details for " + label);
    stat.append(makeText("strong", "", String(value)));
    stat.append(makeText("span", "", label));
    stat.addEventListener("click", () => showKnowledgeStatDetails(stat.dataset.stat, label));
    statsElement.append(stat);
  }
  if (noticeElement) {
    noticeElement.textContent = safeGraph.notice || "Graph connections are extracted from the supplied research abstracts and should be verified against the original papers.";
    if (safeGraph.status === "unavailable") {
      noticeElement.textContent = "The AI graph extraction step was unavailable. Retrieved papers are shown, but concept relationships could not be generated. " + noticeElement.textContent;
    }
    const coverage = safeGraph.coverage || {};
    if (Number.isFinite(coverage.papers_analyzed)) {
      noticeElement.textContent += " Graph extraction covered " + coverage.papers_analyzed +
        " of " + (coverage.papers_with_abstracts ?? coverage.papers_available ?? coverage.papers_analyzed) +
        " papers with usable abstracts.";
    }
    if (safeGraph.status === "partial") {
      noticeElement.textContent += " Some graph batches failed; interpret the map as incomplete.";
    }
  }

  renderKnowledgeTree(safeGraph);
  if (knowledgeNetwork) {
    knowledgeNetwork.destroy();
    knowledgeNetwork = null;
  }

  const elements = [
    ...nodes.map(node => ({
      data: {
        id: node.id,
        label: node.label,
        type: node.type,
        conceptType: node.concept_type || "",
        description: node.description || "",
        sources: node.sources || [],
        stance: node.stance || "",
        confidence: node.confidence || "",
        url: node.url || "",
        year: node.year || "",
        authors: node.authors || "",
        journal: node.journal || "",
        source: node.source || "",
        doi: node.doi || "",
        abstract: node.description || "",
      },
    })),
    ...edges.map(edge => ({
      data: {
        id: edge.id,
        source: edge.source,
        target: edge.target,
        label: (edge.relation || "related").replaceAll("_", " "),
        relation: edge.relation || "related",
        evidence: edge.evidence || "",
        sources: edge.sources || [],
        confidence: edge.confidence || "",
      },
    })),
  ];

  if (window.cytoscape && nodes.length) {
    networkElement.hidden = false;
    knowledgeNetwork = window.cytoscape({
      container: networkElement,
      elements,
      minZoom: 0.15,
      maxZoom: 3,
      wheelSensitivity: 0.18,
      layout: { name: "cose", animate: true, animationDuration: 450, fit: true, padding: 35, nodeRepulsion: 7000, idealEdgeLength: 115 },
      style: [
        { selector: "node", style: { "label": "data(label)", "font-size": 10, "text-wrap": "wrap", "text-max-width": 115, "text-valign": "center", "text-halign": "center", "color": "#172033", "background-color": "#dbe5f7", "border-width": 1, "border-color": "#7185aa", "width": "label", "height": "label", "padding": "12px", "shape": "round-rectangle" } },
        { selector: 'node[type = "hypothesis"]', style: { "background-color": "#1f4fa8", "color": "#ffffff", "font-size": 13, "font-weight": "bold", "border-color": "#173d82" } },
        { selector: 'node[type = "concept"]', style: { "background-color": "#d8f0e5", "border-color": "#3d9870" } },
        { selector: 'node[type = "claim"]', style: { "background-color": "#fff0cf", "border-color": "#c18b2c" } },
        { selector: 'node[type = "paper"]', style: { "background-color": "#e7eaf0", "border-color": "#8994a7", "shape": "round-rectangle" } },
        { selector: 'node[type = "research_gap"]', style: { "background-color": "#f8dddd", "border-color": "#c36a6a" } },
        { selector: 'node[type = "limitation"]', style: { "background-color": "#fce8d5", "border-color": "#c47b36" } },
        { selector: 'node[conceptType = "exposure"]', style: { "background-color": "#d8e8ff", "border-color": "#4b78bd" } },
        { selector: 'node[conceptType = "mechanism"]', style: { "background-color": "#d8f0e5", "border-color": "#3d9870" } },
        { selector: 'node[conceptType = "outcome"]', style: { "background-color": "#f8dddd", "border-color": "#c36a6a" } },
        { selector: 'node[conceptType = "population"]', style: { "background-color": "#eee2ff", "border-color": "#8966b3" } },
        { selector: 'node[conceptType = "risk_factor"]', style: { "background-color": "#ffe7d1", "border-color": "#c47b36" } },
        { selector: 'node[conceptType = "intervention"]', style: { "background-color": "#d8eff4", "border-color": "#438b9a" } },
        { selector: 'node[conceptType = "method"]', style: { "background-color": "#e6eaf1", "border-color": "#7c8799" } },
        { selector: 'node[conceptType = "biomarker"]', style: { "background-color": "#f5e4f3", "border-color": "#a36c9d" } },
        { selector: "edge", style: { "width": 1.5, "line-color": "#9aa7bc", "target-arrow-color": "#9aa7bc", "target-arrow-shape": "triangle", "curve-style": "bezier", "label": "data(label)", "font-size": 8, "color": "#58657b", "text-background-color": "#ffffff", "text-background-opacity": 0.85, "text-background-padding": 2 } },
        { selector: 'edge[relation = "supports_claim"]', style: { "line-color": "#23845a", "target-arrow-color": "#23845a" } },
        { selector: 'edge[relation = "challenges_claim"]', style: { "line-color": "#c04c4c", "target-arrow-color": "#c04c4c", "line-style": "dashed" } },
        { selector: 'edge[relation = "contradicts"]', style: { "line-color": "#c04c4c", "target-arrow-color": "#c04c4c", "line-style": "dashed", "width": 2.5 } },
        { selector: 'edge[relation = "corroborates"]', style: { "line-color": "#23845a", "target-arrow-color": "#23845a", "width": 2 } },
        { selector: ":selected", style: { "border-width": 3, "border-color": "#2457d6", "line-color": "#2457d6", "target-arrow-color": "#2457d6" } },
      ],
    });
    knowledgeNetwork.on("tap", "node", event => showKnowledgeDetails(event.target.data(), false));
    knowledgeNetwork.on("tap", "edge", event => showKnowledgeDetails(event.target.data(), true));
    knowledgeNetwork.on("tap", event => {
      if (event.target === knowledgeNetwork) {
        const details = document.querySelector("#knowledge-node-details");
        details.replaceChildren(makeText("strong", "", "Knowledge map"), makeText("p", "muted", "Select a node or connection to inspect its evidence."));
      }
    });
  } else {
    networkElement.replaceChildren(makeText("p", "muted", nodes.length
      ? "Interactive network rendering is unavailable. Use the Knowledge tree view below."
      : "No evidence-linked graph could be generated for this investigation."));
    networkElement.style.minHeight = "100px";
  }

  document.querySelectorAll("[data-graph-view]").forEach(button => {
    button.addEventListener("click", () => {
      const view = button.dataset.graphView;
      networkElement.hidden = view !== "network";
      treeElement.hidden = view !== "tree";
      document.querySelectorAll("[data-graph-view]").forEach(item => {
        item.classList.toggle("is-active", item === button);
      });
      if (view === "network" && knowledgeNetwork) {
        setTimeout(() => knowledgeNetwork.resize(), 0);
      }
    });
  });
  const fitButton = document.querySelector("#graph-fit");
  if (fitButton) fitButton.onclick = () => {
    if (knowledgeNetwork) knowledgeNetwork.fit(undefined, 45);
  };
  panel.hidden = false;
}



/* Relationship-driven tree, graph filters, and portable exports. */
let currentKnowledgeGraph = null;

function renderKnowledgeTree(graph) {
  const tree = document.querySelector("#knowledge-graph-tree");
  if (!tree) return;
  tree.replaceChildren();

  const nodes = Array.isArray(graph?.nodes) ? graph.nodes : [];
  const edges = Array.isArray(graph?.edges) ? graph.edges : [];
  const nodeMap = new Map(nodes.map(node => [node.id, node]));
  const outgoing = new Map();
  for (const edge of edges) {
    if (!outgoing.has(edge.source)) outgoing.set(edge.source, []);
    outgoing.get(edge.source).push(edge);
  }

  const root = nodes.find(node => node.type === "hypothesis");
  if (!root) {
    tree.append(makeText("p", "muted", "No hypothesis root was returned for this knowledge graph."));
    return;
  }

  tree.append(makeText("div", "tree-root", root.label));
  const visited = new Set([root.id]);
  const typeOrder = { concept: 1, claim: 2, paper: 3, research_gap: 4, limitation: 5 };

  function renderBranch(parent, edge, path, depth) {
    const node = nodeMap.get(edge.target);
    if (!node) return;
    const details = document.createElement("details");
    details.className = "tree-item";
    details.dataset.nodeId = node.id;
    details.dataset.nodeType = node.type || "other";
    details.dataset.stance = node.stance || "";
    details.dataset.edgeId = edge.id || "";
    const summary = document.createElement("summary");
    const relation = (edge.relation || "related_to").replaceAll("_", " ");
    summary.textContent = relation + " → " + node.label;
    details.append(summary);

    if (edge.evidence) details.append(makeText("p", "tree-edge-evidence", "Connection evidence: " + edge.evidence));
    if (node.description) details.append(makeText("p", "", node.description));
    if (node.stance) details.append(makeText("p", "muted", "Evidence direction: " + node.stance));
    if (node.confidence || edge.confidence) {
      details.append(makeText("p", "muted", "Confidence: " + (edge.confidence || node.confidence)));
    }
    appendSourceLinks(details, edge.sources?.length ? edge.sources : (
      node.sources || (node.type === "paper" ? [{
        title: node.label, url: node.url, year: node.year, authors: node.authors,
      }] : [])
    ));

    const cycle = path.has(node.id);
    const alreadyVisited = visited.has(node.id);
    if (cycle || alreadyVisited || depth >= 7) {
      details.append(makeText("p", "tree-crosslink", cycle
        ? "This connection loops back to an earlier node."
        : alreadyVisited
          ? "This node is also connected through another branch."
          : "Further connections are available in the network view."));
    } else {
      visited.add(node.id);
      const nextEdges = (outgoing.get(node.id) || []).slice().sort((a, b) => {
        const aNode = nodeMap.get(a.target), bNode = nodeMap.get(b.target);
        return (typeOrder[aNode?.type] || 9) - (typeOrder[bNode?.type] || 9);
      });
      if (nextEdges.length) {
        const branch = document.createElement("div");
        branch.className = "tree-branch";
        const nextPath = new Set(path);
        nextPath.add(node.id);
        for (const nextEdge of nextEdges) renderBranch(branch, nextEdge, nextPath, depth + 1);
        details.append(branch);
      }
    }
    parent.append(details);
  }

  const rootBranch = document.createElement("div");
  rootBranch.className = "tree-branch";
  for (const edge of outgoing.get(root.id) || []) renderBranch(rootBranch, edge, new Set([root.id]), 1);
  tree.append(rootBranch);

  tree.querySelectorAll(".tree-item > summary").forEach(summary => {
    summary.addEventListener("click", () => {
      const details = summary.parentElement;
      const node = nodeMap.get(details.dataset.nodeId);
      const edge = edges.find(item => item.id === details.dataset.edgeId);
      if (edge) showKnowledgeDetails(edge, true);
      else if (node) showKnowledgeDetails(node, false);
    });
  });

  const disconnected = nodes.filter(node => !visited.has(node.id));
  if (disconnected.length) {
    const section = document.createElement("section");
    section.className = "tree-group";
    section.append(makeText("h4", "", "Additional connected evidence"));
    const branch = document.createElement("div");
    branch.className = "tree-branch";
    for (const node of disconnected) {
      renderBranch(branch, {
        target: node.id,
        relation: "additional_evidence",
        evidence: "",
        sources: node.sources || [],
        confidence: node.confidence || "",
      }, new Set(), 1);
    }
    section.append(branch);
    tree.append(section);
  }
}

function applyKnowledgeGraphFilters() {
  const search = (document.querySelector("#knowledge-search")?.value || "").trim().toLowerCase();
  const type = document.querySelector("#knowledge-type-filter")?.value || "all";
  const stance = document.querySelector("#knowledge-stance-filter")?.value || "all";

  if (knowledgeNetwork) {
    const matches = knowledgeNetwork.nodes().filter(node => {
      const data = node.data();
      const typeMatch = type === "all" || data.type === type;
      const stanceMatch = stance === "all" || data.stance === stance;
      const sourceText = (data.sources || []).map(source => [source.title, source.authors, source.year].join(" ")).join(" ");
      const searchMatch = !search || (String(data.label || "") + " " + String(data.description || "") + " " + sourceText).toLowerCase().includes(search);
      return typeMatch && stanceMatch && searchMatch;
    });
    const visibleIds = new Set(matches.map(node => node.id()));
    if (search) {
      matches.forEach(node => node.neighborhood("node").forEach(neighbor => {
        const data = neighbor.data();
        const typeMatch = type === "all" || data.type === type;
        const stanceMatch = stance === "all" || data.stance === stance;
        if (typeMatch && stanceMatch) visibleIds.add(neighbor.id());
      }));
    }
    knowledgeNetwork.nodes().forEach(node => {
      if (visibleIds.has(node.id())) node.show();
      else node.hide();
    });
    knowledgeNetwork.edges().forEach(edge => {
      const visible = visibleIds.has(edge.data("source")) && visibleIds.has(edge.data("target"));
      if (visible) edge.show();
      else edge.hide();
    });
  }

  document.querySelectorAll(".evidence-paper-detail").forEach(card => {
    const stanceValue = (card.dataset.stance || "").toLowerCase();
    const stanceMatch = stance === "all" || stanceValue === stance || (stance === "mixed" && stanceValue.includes("mixed")) || (stance === "unclear" && stanceValue.includes("inconclusive"));
    const textMatch = !search || card.textContent.toLowerCase().includes(search);
    const typeMatch = type === "all" || type === "paper" || type === "claim";
    card.hidden = !(stanceMatch && textMatch && typeMatch);
  });
  document.querySelectorAll(".kg-gap-card").forEach(card => {
    const typeMatch = type === "all" || type === "research_gap" || type === "limitation";
    card.hidden = !typeMatch || (!!search && !card.textContent.toLowerCase().includes(search));
  });

  const tree = document.querySelector("#knowledge-graph-tree");
  if (tree) {
    function filterBranch(details) {
      const childBranches = Array.from(details.children).filter(child => child.classList?.contains("tree-branch"));
      const childDetails = childBranches.flatMap(branch => Array.from(branch.children).filter(child => child.tagName === "DETAILS"));
      const childVisible = childDetails.map(filterBranch).some(Boolean);
      const ownText = (details.querySelector(":scope > summary")?.textContent || "").toLowerCase();
      const typeMatch = type === "all" || details.dataset.nodeType === type;
      const stanceMatch = stance === "all" || details.dataset.stance === stance;
      const searchMatch = !search || ownText.includes(search);
      const ownVisible = typeMatch && stanceMatch && searchMatch;
      details.hidden = !(ownVisible || childVisible);
      if (childVisible && !ownVisible) details.open = true;
      return !details.hidden;
    }
    tree.querySelectorAll(":scope > .tree-branch > details, :scope > .tree-group > .tree-branch > details").forEach(filterBranch);
  }
}

function downloadKnowledgeFile(filename, content, mimeType) {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function bindKnowledgeGraphControls(graph) {
  currentKnowledgeGraph = graph || { nodes: [], edges: [], summary: {} };
  ["knowledge-search", "knowledge-type-filter", "knowledge-stance-filter"].forEach(id => {
    const control = document.getElementById(id);
    if (!control) return;
    control.oninput = applyKnowledgeGraphFilters;
    control.onchange = applyKnowledgeGraphFilters;
  });

  const expand = document.querySelector("#tree-expand-all");
  if (expand) expand.onclick = () => document.querySelectorAll("#knowledge-graph-tree details").forEach(item => { item.open = true; });
  const collapse = document.querySelector("#tree-collapse-all");
  if (collapse) collapse.onclick = () => document.querySelectorAll("#knowledge-graph-tree details").forEach(item => { item.open = false; });

  const exportJson = document.querySelector("#graph-export-json");
  if (exportJson) exportJson.onclick = () => downloadKnowledgeFile(
    "scholarai-knowledge-graph.json",
    JSON.stringify(currentKnowledgeGraph, null, 2),
    "application/json"
  );

  const exportCsv = document.querySelector("#graph-export-csv");
  if (exportCsv) exportCsv.onclick = () => {
    const nodes = new Map((currentKnowledgeGraph.nodes || []).map(node => [node.id, node]));
    const rows = [["source", "target", "relationship", "confidence", "evidence", "source_papers"]];
    for (const edge of currentKnowledgeGraph.edges || []) {
      rows.push([
        nodes.get(edge.source)?.label || edge.source,
        nodes.get(edge.target)?.label || edge.target,
        edge.relation || "",
        edge.confidence || "",
        edge.evidence || "",
        (edge.sources || []).map(source => source.title).join("; "),
      ]);
    }
    const csv = rows.map(row => row.map(value => '"' + String(value ?? "").replaceAll('"', '""') + '"').join(",")).join("\r\n");
    downloadKnowledgeFile("scholarai-knowledge-connections.csv", csv, "text/csv;charset=utf-8");
  };

  applyKnowledgeGraphFilters();
}

const renderKnowledgeGraphBase = renderKnowledgeGraph;
renderKnowledgeGraph = function(graph) {
  renderKnowledgeGraphBase(graph);
  bindKnowledgeGraphControls(graph);
};


function createEvidencePaperCard(source, stance, explanation) {
  const details = document.createElement("details");
  details.className = "evidence-paper-detail";
  details.dataset.stance = stance.toLowerCase();
  const summary = document.createElement("summary");
  summary.textContent = source.title || "Paper title unavailable";
  details.append(summary);
  const meta = [source.authors, source.year, source.journal, source.doi ? "DOI: " + source.doi : ""].filter(Boolean).join(" · ");
  details.append(makeText("p", "muted", meta || "Citation metadata unavailable"));
  details.append(makeText("p", "evidence-direction", "Evidence classification: " + stance));
  if (explanation) details.append(makeText("p", "", explanation));
  if (source.abstract) details.append(makeText("p", "", source.abstract));
  if (source.url && /^https?:\/\//i.test(source.url)) {
    const link = document.createElement("a");
    link.href = source.url; link.target = "_blank"; link.rel = "noopener noreferrer";
    link.textContent = "Open original paper"; details.append(link);
  } else details.append(makeText("p", "muted", "Source unavailable"));
  return details;
}

function renderEvidenceExplorer(graph) {
  const groups = {
    supporting: document.querySelector("#kg-supporting-papers"),
    opposing: document.querySelector("#kg-opposing-papers"),
    mixed: document.querySelector("#kg-mixed-papers"),
    gaps: document.querySelector("#kg-research-gaps"),
    limitations: document.querySelector("#kg-limitations"),
  };
  if (!groups.supporting) return;
  Object.values(groups).forEach(el => el.replaceChildren());
  const nodes = Array.isArray(graph?.nodes) ? graph.nodes : [];
  const papers = nodes.filter(node => node.type === "paper");
  const paperByTitle = new Map(papers.map(p => [String(p.label || "").toLowerCase(), {
    title: p.label, authors: p.authors, year: p.year, journal: p.journal,
    doi: p.doi, url: p.url, abstract: p.description,
  }]));
  const seen = { supporting: new Set(), opposing: new Set() };
  for (const claim of nodes.filter(node => node.type === "claim")) {
    const stance = ["supporting", "opposing"].includes(claim.stance) ? claim.stance : "mixed / inconclusive";
    const targetKey = claim.stance === "supporting" || claim.stance === "opposing" ? claim.stance : "mixed";
    for (const source of claim.sources || []) {
      const key = String(source.title || "").toLowerCase();
      if (!key || seen[targetKey]?.has(key)) continue;
      seen[targetKey]?.add(key);
      groups[targetKey].append(createEvidencePaperCard(source, stance, claim.description));
    }
  }
  if (!groups.mixed.children.length) groups.mixed.append(makeText("p", "muted", "No mixed or inconclusive paper-linked claims were extracted."));
  for (const key of ["supporting", "opposing"]) {
    if (!groups[key].children.length) groups[key].append(makeText("p", "muted", "No paper-linked " + key + " claims were extracted."));
  }
  for (const node of nodes.filter(n => n.type === "research_gap" || n.type === "limitation")) {
    const target = node.type === "research_gap" ? groups.gaps : groups.limitations;
    const card = document.createElement("article"); card.className = "evidence-card kg-gap-card";
    card.dataset.nodeType = node.type;
    card.append(makeText("h4", "", node.label));
    if (node.description) card.append(makeText("p", "", node.description));
    appendSourceLinks(card, node.sources || []);
    if (!node.sources?.length) card.append(makeText("p", "muted", "Source unavailable"));
    target.append(card);
  }
  if (!groups.gaps.children.length) groups.gaps.append(makeText("p", "muted", "No research gaps were extracted."));
  if (!groups.limitations.children.length) groups.limitations.append(makeText("p", "muted", "No limitations were extracted."));
}

function showKnowledgeStatDetails(kind, label) {
  const graph = currentKnowledgeGraph || {};
  const nodes = graph.nodes || [], edges = graph.edges || [];
  const panel = document.querySelector("#knowledge-stat-details");
  if (!panel) return;
  panel.hidden = false; panel.replaceChildren();
  panel.append(makeText("h4", "", label + " details"));
  const nodeMap = new Map(nodes.map(n => [n.id, n]));
  let selected = [];
  if (kind === "nodes") selected = nodes;
  else if (kind === "connections") selected = edges;
  else if (kind === "papers") selected = nodes.filter(n => n.type === "paper");
  else if (kind === "paper_links") selected = edges.filter(e => ["corroborates", "contradicts", "extends", "replicates", "uses_similar_method", "studies_different_population", "contextualizes"].includes(e.relation));
  else if (kind === "concepts") selected = nodes.filter(n => n.type === "concept");
  else if (kind === "claims") selected = nodes.filter(n => n.type === "claim");
  else if (kind === "research_gaps") selected = nodes.filter(n => n.type === "research_gap");
  else if (kind === "limitations") selected = nodes.filter(n => n.type === "limitation");
  if (!selected.length) panel.append(makeText("p", "muted", "No " + label.toLowerCase() + " details are available."));
  for (const item of selected) {
    const button = document.createElement("button"); button.type = "button";
    button.className = "stat-detail-item";
    const title = item.type ? item.label : ((item.relation || "connection").replaceAll("_", " ") + ": " + (nodeMap.get(item.source)?.label || "Unknown") + " → " + (nodeMap.get(item.target)?.label || "Unknown"));
    button.textContent = title || "Details unavailable";
    button.addEventListener("click", () => showKnowledgeDetails(item, !item.type));
    panel.append(button);
  }
}

// Show all retrieved papers separately from the subset analyzed by AI.
function renderDiscoveredPapers(papers) {
  const references = document.querySelector("#references");
  if (!references || !Array.isArray(papers)) return;
  const old = document.querySelector("#discovered-papers");
  if (old) old.remove();
  const section = document.createElement("section");
  section.id = "discovered-papers";
  section.append(makeText("h3", "", "Discovered medical papers (" + papers.length + ")"));
  section.append(makeText("p", "muted", "Retrieved papers are not necessarily analyzed or evidence for the hypothesis."));
  const list = document.createElement("div");
  section.append(list);
  for (const paper of papers) {
    const detail = document.createElement("details");
    detail.className = "evidence-paper-detail";
    detail.append(makeText("summary", "", paper.title || "Untitled paper"));
    detail.append(makeText("p", "muted", [paper.authors, paper.year, paper.journal, paper.source, paper.used_in_analysis ? "Selected for analysis" : "Not selected for analysis"].filter(Boolean).join(" · ")));
    if (paper.abstract) detail.append(makeText("p", "", paper.abstract));
    appendSourceLinks(detail, [paper]);
    list.append(detail);
  }
  references.insertAdjacentElement("afterend", section);
}
