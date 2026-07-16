(() => {
  const viewport = document.querySelector("#viewport");
  const stage = document.querySelector("#stage");
  const nodesLayer = document.querySelector("#nodes");
  const edgesLayer = document.querySelector("#edges");
  const template = document.querySelector("#node-template");
  const zoomLabel = document.querySelector("#zoom-label");
  const minimap = document.querySelector("#minimap");
  const minimapContext = minimap.getContext("2d");
  const previewDialog = document.querySelector("#media-preview");
  const previewViewport = document.querySelector("#preview-viewport");
  const previewImage = document.querySelector("#preview-image");
  const previewTitle = document.querySelector("#preview-title");
  const previewZoomLabel = document.querySelector("#preview-zoom-label");
  const previewOpen = document.querySelector("#preview-open");

  let data = null;
  let scale = 0.82;
  let offsetX = 70;
  let offsetY = 70;
  let panning = null;
  let previewScale = 1;
  let previewFitScale = 1;
  let previewPanX = 0;
  let previewPanY = 0;
  let previewDragging = null;
  const positions = new Map();
  const cards = new Map();

  const clamp = (value, min, max) => Math.min(max, Math.max(min, value));
  const storageKey = () => `mermaid-canvas-layout:${data?.task?.id || "unknown"}`;

  function applyTransform() {
    stage.style.transform = `translate(${offsetX}px, ${offsetY}px) scale(${scale})`;
    zoomLabel.textContent = `${Math.round(scale * 100)}%`;
    drawMinimap();
  }

  function applyPreviewTransform() {
    previewImage.style.transform = `translate(-50%, -50%) translate(${previewPanX}px, ${previewPanY}px) scale(${previewScale})`;
    previewZoomLabel.textContent = `${Math.round(previewScale * 100)}%`;
  }

  function fitPreview() {
    const naturalWidth = previewImage.naturalWidth || 1200;
    const naturalHeight = previewImage.naturalHeight || 800;
    const availableWidth = Math.max(100, previewViewport.clientWidth - 72);
    const availableHeight = Math.max(100, previewViewport.clientHeight - 72);
    previewFitScale = clamp(Math.min(availableWidth / naturalWidth, availableHeight / naturalHeight), 0.08, 4);
    previewScale = previewFitScale;
    previewPanX = 0;
    previewPanY = 0;
    applyPreviewTransform();
  }

  function zoomPreview(factor) {
    previewScale = clamp(previewScale * factor, 0.08, 8);
    applyPreviewTransform();
  }

  function openPreview(node) {
    if (!node.image) return;
    previewTitle.textContent = node.title;
    previewImage.alt = node.title;
    previewImage.src = node.image;
    previewOpen.href = node.image;
    previewPanX = 0;
    previewPanY = 0;
    if (typeof previewDialog.showModal === "function") previewDialog.showModal();
    else previewDialog.setAttribute("open", "");
    if (previewImage.complete) requestAnimationFrame(fitPreview);
  }

  function closePreview() {
    if (typeof previewDialog.close === "function") previewDialog.close();
    else previewDialog.removeAttribute("open");
    previewImage.removeAttribute("src");
  }

  function renderMedia(node, body) {
    const frame = document.createElement("div");
    frame.className = "media-frame";

    const toolbar = document.createElement("div");
    toolbar.className = "media-toolbar";
    const kind = document.createElement("span");
    kind.className = "media-kind";
    kind.textContent = node.type === "mermaid" ? "SVG 图表" : node.type === "final" ? "最终图片" : "生成图片";
    const previewButton = document.createElement("button");
    previewButton.type = "button";
    previewButton.className = "preview-button";
    previewButton.textContent = "预览";
    previewButton.addEventListener("click", (event) => {
      event.stopPropagation();
      openPreview(node);
    });
    toolbar.append(kind, previewButton);

    const surface = document.createElement("div");
    surface.className = "media-surface";
    const image = document.createElement("img");
    image.src = node.image;
    image.alt = node.title;
    image.loading = "lazy";
    image.addEventListener("load", renderEdges);
    image.addEventListener("dblclick", () => openPreview(node));
    surface.append(image);
    frame.append(toolbar, surface);
    body.append(frame);
  }

  function renderBody(node, body) {
    if (node.image) renderMedia(node, body);
    if (node.content) {
      if (node.image) {
        const label = document.createElement("div");
        label.className = "section-label";
        label.textContent = node.type === "mermaid" ? "Mermaid source" : "Details";
        body.append(label);
      }
      const pre = document.createElement("pre");
      pre.textContent = String(node.content ?? "");
      body.append(pre);
    }
    if (node.facts?.length) {
      const facts = document.createElement("div");
      facts.className = "facts";
      node.facts.filter(Boolean).forEach((fact) => {
        const chip = document.createElement("span");
        chip.className = "fact";
        chip.textContent = fact;
        facts.append(chip);
      });
      body.append(facts);
    }
  }

  function positionCard(id) {
    const card = cards.get(id);
    const position = positions.get(id);
    if (!card || !position) return;
    card.style.left = `${position.x}px`;
    card.style.top = `${position.y}px`;
  }

  function renderNodes() {
    nodesLayer.replaceChildren();
    cards.clear();
    data.nodes.forEach((node, index) => {
      const card = template.content.firstElementChild.cloneNode(true);
      card.dataset.id = node.id;
      card.dataset.type = node.type;
      card.style.setProperty("--node-width", `${node.width || 420}px`);
      card.style.animationDelay = `${Math.min(index * 35, 280)}ms`;
      card.querySelector(".node-title").textContent = node.title;
      card.querySelector(".node-kicker").title = node.type;
      card.querySelector(".node-meta").textContent = node.meta || "";
      renderBody(node, card.querySelector(".node-body"));
      nodesLayer.append(card);
      cards.set(node.id, card);
      positionCard(node.id);
      enableNodeDrag(card);
    });
    requestAnimationFrame(renderEdges);
  }

  function nodeRect(id) {
    const card = cards.get(id);
    const position = positions.get(id);
    return { x: position.x, y: position.y, width: card.offsetWidth, height: card.offsetHeight };
  }

  function renderEdges() {
    if (!data) return;
    edgesLayer.replaceChildren();
    const defs = document.createElementNS("http://www.w3.org/2000/svg", "defs");
    defs.innerHTML = '<marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="edge-arrow" d="M 0 0 L 10 5 L 0 10 z"></path></marker>';
    edgesLayer.append(defs);
    data.edges.forEach((edge) => {
      if (!cards.has(edge.from) || !cards.has(edge.to)) return;
      const from = nodeRect(edge.from);
      const to = nodeRect(edge.to);
      const x1 = from.x + from.width;
      const y1 = from.y + from.height / 2;
      const x2 = to.x;
      const y2 = to.y + to.height / 2;
      const bend = Math.max(80, Math.abs(x2 - x1) * 0.42);
      const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
      path.setAttribute("d", `M ${x1} ${y1} C ${x1 + bend} ${y1}, ${x2 - bend} ${y2}, ${x2} ${y2}`);
      path.setAttribute("marker-end", "url(#arrow)");
      path.setAttribute("class", `edge-path ${edge.kind || ""}`);
      edgesLayer.append(path);
      if (edge.label) {
        const label = document.createElementNS("http://www.w3.org/2000/svg", "text");
        label.setAttribute("class", "edge-label");
        label.setAttribute("x", String((x1 + x2) / 2));
        label.setAttribute("y", String((y1 + y2) / 2 - 10));
        label.setAttribute("text-anchor", "middle");
        label.textContent = edge.label;
        edgesLayer.append(label);
      }
    });
    drawMinimap();
  }

  function enableNodeDrag(card) {
    const header = card.querySelector(".node-header");
    header.addEventListener("pointerdown", (event) => {
      event.stopPropagation();
      header.setPointerCapture(event.pointerId);
      const id = card.dataset.id;
      const start = { ...positions.get(id), px: event.clientX, py: event.clientY };
      const move = (moveEvent) => {
        positions.set(id, {
          x: start.x + (moveEvent.clientX - start.px) / scale,
          y: start.y + (moveEvent.clientY - start.py) / scale,
        });
        positionCard(id);
        renderEdges();
      };
      const end = () => {
        header.removeEventListener("pointermove", move);
        header.removeEventListener("pointerup", end);
        header.removeEventListener("pointercancel", end);
        saveLayout();
      };
      header.addEventListener("pointermove", move);
      header.addEventListener("pointerup", end);
      header.addEventListener("pointercancel", end);
    });
  }

  function saveLayout() {
    localStorage.setItem(storageKey(), JSON.stringify(Object.fromEntries(positions)));
  }

  function loadLayout() {
    const stored = JSON.parse(localStorage.getItem(storageKey()) || "null");
    data.nodes.forEach((node) => positions.set(node.id, stored?.[node.id] || { x: node.x, y: node.y }));
  }

  function resetLayout() {
    localStorage.removeItem(storageKey());
    data.nodes.forEach((node) => positions.set(node.id, { x: node.x, y: node.y }));
    data.nodes.forEach((node) => positionCard(node.id));
    renderEdges();
    fitToContent();
  }

  function contentBounds() {
    const rects = [...cards.keys()].map(nodeRect);
    const minX = Math.min(...rects.map((rect) => rect.x));
    const minY = Math.min(...rects.map((rect) => rect.y));
    const maxX = Math.max(...rects.map((rect) => rect.x + rect.width));
    const maxY = Math.max(...rects.map((rect) => rect.y + rect.height));
    return { minX, minY, maxX, maxY, width: maxX - minX, height: maxY - minY };
  }

  function fitToContent() {
    if (!cards.size) return;
    const bounds = contentBounds();
    const pad = 92;
    scale = clamp(
      Math.min((viewport.clientWidth - pad * 2) / bounds.width, (viewport.clientHeight - pad * 2) / bounds.height),
      0.2,
      1.25,
    );
    offsetX = (viewport.clientWidth - bounds.width * scale) / 2 - bounds.minX * scale;
    offsetY = (viewport.clientHeight - bounds.height * scale) / 2 - bounds.minY * scale;
    applyTransform();
  }

  function zoomAt(factor, clientX = viewport.clientWidth / 2, clientY = viewport.clientHeight / 2) {
    const rect = viewport.getBoundingClientRect();
    const localX = clientX - rect.left;
    const localY = clientY - rect.top;
    const worldX = (localX - offsetX) / scale;
    const worldY = (localY - offsetY) / scale;
    const next = clamp(scale * factor, 0.16, 2.4);
    offsetX = localX - worldX * next;
    offsetY = localY - worldY * next;
    scale = next;
    applyTransform();
  }

  function drawMinimap() {
    if (!data || !cards.size) return;
    const ctx = minimapContext;
    const bounds = contentBounds();
    const pad = 12;
    const miniScale = Math.min(
      (minimap.width - pad * 2) / Math.max(bounds.width, 1),
      (minimap.height - pad * 2) / Math.max(bounds.height, 1),
    );
    const colors = { request: "#735f48", mermaid: "#356a8a", prompt: "#8a6b2f", image: "#8a5960", final: "#3f7157" };
    ctx.clearRect(0, 0, minimap.width, minimap.height);
    ctx.fillStyle = "#fffefa";
    ctx.fillRect(0, 0, minimap.width, minimap.height);
    data.nodes.forEach((node) => {
      const rect = nodeRect(node.id);
      ctx.fillStyle = colors[node.type] || "#777872";
      ctx.globalAlpha = 0.72;
      ctx.fillRect(
        pad + (rect.x - bounds.minX) * miniScale,
        pad + (rect.y - bounds.minY) * miniScale,
        Math.max(3, rect.width * miniScale),
        Math.max(3, rect.height * miniScale),
      );
    });
    ctx.globalAlpha = 1;
    const viewWorld = {
      x: (-offsetX / scale - bounds.minX) * miniScale + pad,
      y: (-offsetY / scale - bounds.minY) * miniScale + pad,
      width: (viewport.clientWidth / scale) * miniScale,
      height: (viewport.clientHeight / scale) * miniScale,
    };
    ctx.strokeStyle = "#20211f";
    ctx.lineWidth = 1;
    ctx.strokeRect(viewWorld.x, viewWorld.y, viewWorld.width, viewWorld.height);
  }

  viewport.addEventListener("pointerdown", (event) => {
    if (event.target.closest(".node-card")) return;
    viewport.setPointerCapture(event.pointerId);
    panning = { x: event.clientX, y: event.clientY, offsetX, offsetY };
    viewport.classList.add("panning");
  });
  viewport.addEventListener("pointermove", (event) => {
    if (!panning) return;
    offsetX = panning.offsetX + event.clientX - panning.x;
    offsetY = panning.offsetY + event.clientY - panning.y;
    applyTransform();
  });
  const stopPan = () => {
    panning = null;
    viewport.classList.remove("panning");
  };
  viewport.addEventListener("pointerup", stopPan);
  viewport.addEventListener("pointercancel", stopPan);
  viewport.addEventListener(
    "wheel",
    (event) => {
      event.preventDefault();
      zoomAt(event.deltaY < 0 ? 1.1 : 0.9, event.clientX, event.clientY);
    },
    { passive: false },
  );

  previewImage.addEventListener("load", fitPreview);
  previewViewport.addEventListener("pointerdown", (event) => {
    previewViewport.setPointerCapture(event.pointerId);
    previewDragging = { x: event.clientX, y: event.clientY, panX: previewPanX, panY: previewPanY };
    previewViewport.classList.add("dragging");
  });
  previewViewport.addEventListener("pointermove", (event) => {
    if (!previewDragging) return;
    previewPanX = previewDragging.panX + event.clientX - previewDragging.x;
    previewPanY = previewDragging.panY + event.clientY - previewDragging.y;
    applyPreviewTransform();
  });
  const stopPreviewDrag = () => {
    previewDragging = null;
    previewViewport.classList.remove("dragging");
  };
  previewViewport.addEventListener("pointerup", stopPreviewDrag);
  previewViewport.addEventListener("pointercancel", stopPreviewDrag);
  previewViewport.addEventListener(
    "wheel",
    (event) => {
      event.preventDefault();
      zoomPreview(event.deltaY < 0 ? 1.12 : 0.89);
    },
    { passive: false },
  );
  previewViewport.addEventListener("dblclick", () => {
    if (Math.abs(previewScale - 1) < 0.02) fitPreview();
    else {
      previewScale = 1;
      previewPanX = 0;
      previewPanY = 0;
      applyPreviewTransform();
    }
  });

  document.querySelector("#zoom-in").addEventListener("click", () => zoomAt(1.15));
  document.querySelector("#zoom-out").addEventListener("click", () => zoomAt(0.87));
  document.querySelector("#fit").addEventListener("click", fitToContent);
  document.querySelector("#reset-layout").addEventListener("click", resetLayout);
  document.querySelector("#preview-zoom-in").addEventListener("click", () => zoomPreview(1.2));
  document.querySelector("#preview-zoom-out").addEventListener("click", () => zoomPreview(0.84));
  document.querySelector("#preview-fit").addEventListener("click", fitPreview);
  document.querySelector("#preview-actual").addEventListener("click", () => {
    previewScale = 1;
    previewPanX = 0;
    previewPanY = 0;
    applyPreviewTransform();
  });
  document.querySelector("#preview-close").addEventListener("click", closePreview);
  previewDialog.addEventListener("close", () => previewImage.removeAttribute("src"));
  previewDialog.addEventListener("click", (event) => {
    if (event.target === previewDialog) closePreview();
  });
  window.addEventListener("keydown", (event) => {
    if (!previewDialog.open) return;
    if (event.key === "+" || event.key === "=") zoomPreview(1.2);
    if (event.key === "-") zoomPreview(0.84);
    if (event.key === "0") fitPreview();
  });
  window.addEventListener("resize", () => {
    drawMinimap();
    if (previewDialog.open) fitPreview();
  });

  fetch(`canvas-data.json?t=${Date.now()}`)
    .then((response) => {
      if (!response.ok) throw new Error(`Canvas data request failed: ${response.status}`);
      return response.json();
    })
    .then((payload) => {
      data = payload;
      document.querySelector("#task-title").textContent = data.task.description;
      document.querySelector("#phase-badge").textContent = data.task.phase.replaceAll("_", " ");
      loadLayout();
      renderNodes();
      requestAnimationFrame(fitToContent);
    })
    .catch((error) => {
      document.querySelector("#task-title").textContent = error.message;
      document.querySelector("#phase-badge").textContent = "error";
    });
})();
