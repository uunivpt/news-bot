// A self-contained newspaper cutting. Only the article path goes in the QR.
window.PHClip = (article, url) => {
  const clean = (node) => node?.textContent.replace(/\s+/g, " ").trim() || "";
  const title = clean(article.querySelector("h1"));
  const source =
    clean(article.querySelector(".by > span:last-child")) ||
    "Source unavailable";
  const date = clean(article.querySelector(".article-published")).replace(
    /^Source published:\s*/i,
    "",
  );
  const paragraphs = [...article.querySelectorAll(".body p")]
    .map(clean)
    .filter((p) => p && p !== title);
  const qr = window.qrcode(0, "M");
  qr.addData(url);
  qr.make();
  const dialog = document.createElement("dialog");
  dialog.setAttribute("aria-label", "Make a news clipping");
  dialog.style.cssText =
    "margin:auto;width:min(96vw,490px);max-height:94dvh;overflow:auto;background:#f9f7f0;color:#162523;border:none;border-radius:15px;padding:16px;box-shadow:0 20px 90px #0007;box-sizing:border-box";
  dialog.innerHTML = `<style>
 dialog.ph-cut::backdrop{background:#071416bd}
 .ph-cut section{display:flex;align-items:center;flex-wrap:wrap;gap:8px;margin:9px 0}
 .ph-cut :is(button,select){background:white;color:#172b29;border:1px solid #b9c1b9;border-radius:7px;min-height:42px;flex:1;padding:7px;font:600 14px system-ui;cursor:pointer}
 .ph-cut canvas{display:block;max-height:49dvh;max-width:100%;width:auto;margin:auto;box-shadow:0 3px 14px #1122}
 .ph-cut button.primary{background:#123c38;color:white}
 .ph-cut button[hidden]{display:none}
 </style>
 <section><strong style="flex:5;font: bold 21px Georgia">News clipping</strong><button aria-label="Close">✕</button></section>
 <canvas width="1080" role="img"></canvas>
 <section><select aria-label="Palette"><option>Paper</option><option>Midnight</option><option>Blue ink</option></select>
 <select aria-label="Format"><option>Post 4:5</option><option>Status 9:16</option></select>
 <select aria-label="Excerpt"><option>Headline only</option></select></section>
 <section><button class="primary">Save PNG</button><button hidden>Share image</button></section><small role="status">Scan the code to open the full story.</small>`;
  dialog.className = "ph-cut";
  const [close, save, share] = dialog.querySelectorAll("button");
  const [palette, format, excerpt] = dialog.querySelectorAll("select");
  paragraphs.forEach((_, i) => excerpt.add(new Option("Excerpt " + (i + 1))));
  excerpt.selectedIndex = paragraphs.length ? 1 : 0;
  const canvas = dialog.querySelector("canvas"),
    ctx = canvas.getContext("2d");
  const status = dialog.querySelector("small");
  let file,
    revision = 0;
  const paper = article.querySelector("img[data-paper-clip]");
  const defaultExcerpt = excerpt.selectedIndex;
  async function render() {
    const rev = ++revision;
    save.disabled = true;
    share.hidden = true;
    const [paper, ink, accent] = [
      ["#f7efd9", "#20231f", "#ae3021"],
      ["#10272d", "#fff9ea", "#ffc35a"],
      ["#deedff", "#102952", "#165ab2"],
    ][palette.selectedIndex];
    const h = (canvas.height = format.selectedIndex ? 1920 : 1350);
    const rect = (x, y, w, height, c) => {
      ctx.fillStyle = c;
      ctx.fillRect(x, y, w, height);
    };
    const font = (size, bold = false) =>
      (ctx.font = bold
        ? "bold " + size + "px phserif,Georgia,serif"
        : size + "px phdm,Arial,sans-serif");
    const text = (s, x, y, c = ink, width = 930) => {
      ctx.fillStyle = c;
      ctx.fillText(s, x, y, width);
    };
    rect(0, 0, 1080, h, paper);
    rect(72, 64, 936, 8, ink);
    font(66, true);
    text("PoliticsHub", 72, 156);
    font(26);
    ctx.textAlign = "right";
    text("NEWS   /   CLIPPINGS", 1008, 146, accent);
    ctx.textAlign = "left";
    rect(72, 188, 936, 3, ink);
    font(30);
    text(date || "Publication time unavailable", 72, 239);
    const body = paragraphs[excerpt.selectedIndex - 1] || "";
    function wrap(s) {
      const lines = [];
      for (const word of s.split(" ")) {
        const last = lines.length - 1;
        if (last < 0 || ctx.measureText(lines[last] + " " + word).width > 930)
          lines.push(word);
        else lines[last] += " " + word;
      }
      return lines;
    }
    let size = format.selectedIndex ? 106 : 88,
      head;
    do {
      font(size, true);
      head = wrap(title);
      if (
        size <= 38 ||
        head.length * size * 1.17 < (h - 590) * (body ? 0.65 : 1)
      )
        break;
      size -= 2;
    } while (true);
    const spacing = size * 1.17;
    const maxLines = Math.floor((h - 590) / spacing);
    if (head.length > maxLines) {
      head = head.slice(0, maxLines);
      head[maxLines - 1] += "…";
    }
    const bodySize = format.selectedIndex ? 48 : 39;
    font(bodySize);
    const remaining = h - 590 - head.length * spacing;
    const lines = body ? wrap(body.slice(0, 1600)) : [];
    const count = Math.min(
      lines.length,
      Math.max(0, Math.floor((remaining - 52) / (bodySize * 1.35))),
    );
    let y =
      290 +
      Math.max(0, (remaining - (count ? count * bodySize * 1.35 + 52 : 0)) / 2);
    font(size, true);
    for (const line of head) {
      text(line, 72, y + size * 0.85);
      y += spacing;
    }
    if (count) {
      rect(72, y + 24, 100, 7, accent);
      y += 52;
      font(bodySize);
      for (let i = 0; i < count; i++) {
        const cut =
          i === count - 1 && (count < lines.length || body.length > 1600);
        text(lines[i] + (cut ? "…" : ""), 72, y + bodySize);
        y += bodySize * 1.35;
      }
    }
    rect(72, h - 262, 936, 3, ink);
    font(25);
    text("SOURCE", 72, h - 199, accent);
    font(40, true);
    text(source, 72, h - 141, ink, 678);
    font(29);
    text("politicshub.in   /   Scan to read", 72, h - 72, ink, 680);
    const modules = qr.getModuleCount(),
      scale = Math.floor(222 / (modules + 8)),
      edge = (modules + 8) * scale;
    rect(1008 - edge, h - 241, edge, edge, "white");
    for (let i = 0; i < modules; i++)
      for (let j = 0; j < modules; j++)
        if (qr.isDark(i, j))
          rect(
            1008 - edge + (j + 4) * scale,
            h - 241 + (i + 4) * scale,
            scale,
            scale,
            "black",
          );
    canvas.setAttribute(
      "aria-label",
      [title, ...lines.slice(0, count), source, date].join(" "),
    );
    // Use the crawlable Paper edition for the default download. If it is
    // unavailable, the local canvas above still works, including offline.
    if (paper && !palette.selectedIndex && !format.selectedIndex &&
        excerpt.selectedIndex === defaultExcerpt) {
      try {
        paper.loading = "eager";
        await Promise.race([
          paper.decode(),
          new Promise(resolve => setTimeout(resolve, 1800)),
        ]);
        if (rev !== revision) return;
        if (paper.naturalWidth && new URL(paper.src).origin === location.origin)
          ctx.drawImage(paper, 0, 0, canvas.width, canvas.height);
      } catch { /* Keep the local rendering. */ }
    }
    if (rev !== revision) return;
    canvas.toBlob((blob) => {
      if (rev !== revision) return;
      if (!blob) {
        status.textContent = "Image unavailable. Try another format.";
        return;
      }
      file = new File(
        [blob],
        "PoliticsHub-" + (url.match(/\d{4,}/)?.[0] || "news") + ".png",
        { type: "image/png" },
      );
      save.disabled = false;
      share.hidden = !(
        navigator.share && navigator.canShare?.({ files: [file] })
      );
    });
  }
  dialog.onchange = render;
  save.onclick = () => {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(file);
    link.download = file.name;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 30000);
  };
  share.onclick = async () => {
    try {
      await navigator.share({ files: [file] });
    } catch (e) {
      if (e.name !== "AbortError")
        status.textContent = "Sharing unavailable. Save the PNG instead.";
    }
  };
  close.onclick = () => dialog.close();
  dialog.onclose = () => dialog.remove();
  render();
  article.append(dialog);
  dialog.showModal();
};
