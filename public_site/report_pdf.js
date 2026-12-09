// Produce an A4 PDF entirely in the browser. Canvas paints CJK text with the
// user's installed fonts; no report contents are sent to a PDF service.
window.createReportPdf = async function createReportPdf(reportText, evidenceFiles = []) {
  const width = 1240;
  const height = 1754;
  const left = 88;
  const right = width - left;
  const top = 166;
  const bottom = height - 132;
  const fontFamily = '"Microsoft JhengHei", "Noto Sans TC", sans-serif';
  const [reportTitle, ...reportLines] = reportText.replace(/\r\n?/g, "\n").split("\n");
  const measureCanvas = document.createElement("canvas");
  const measure = measureCanvas.getContext("2d");
  const pages = [[]];
  let y = top;

  function styleFor(kind) {
    if (kind === "section") return { font: `bold 30px ${fontFamily}`, step: 50 };
    return { font: `24px ${fontFamily}`, step: 36 };
  }

  function pushLine(text, kind) {
    const { step } = styleFor(kind);
    if (y + step > bottom && pages.at(-1).length) {
      pages.push([]);
      y = top;
    }
    pages.at(-1).push({ text, kind, y });
    y += step;
  }

  for (const rawLine of reportLines) {
    const kind = /^【.*】$/.test(rawLine) ? "section" : "body";
    if (!rawLine) {
      pushLine("", "body");
      continue;
    }
    measure.font = styleFor(kind).font;
    let line = "";
    for (const character of rawLine) {
      if (line && measure.measureText(line + character).width > right - left) {
        pushLine(line, kind);
        line = "";
      }
      line += character;
    }
    if (line) pushLine(line, kind);
  }

  const imageBitmaps = [];
  const attachmentPages = [];
  function addAttachment(attachment, layout) {
    let page = attachmentPages.at(-1);
    if (!page || page.layout !== layout || page.items.length === 2) {
      page = { layout, items: [] };
      attachmentPages.push(page);
    }
    page.items.push(attachment);
  }
  function imageBreaks(bitmap, parts, maxSliceHeight) {
    if (parts === 1) return [0, bitmap.height];
    const thumbnail = document.createElement("canvas");
    thumbnail.width = Math.min(96, bitmap.width);
    thumbnail.height = Math.min(4096, bitmap.height);
    const thumbnailContext = thumbnail.getContext("2d", { willReadFrequently: true });
    thumbnailContext.drawImage(bitmap, 0, 0, thumbnail.width, thumbnail.height);
    const pixels = thumbnailContext.getImageData(0, 0, thumbnail.width, thumbnail.height).data;
    const equalHeight = bitmap.height / parts;
    const search = Math.max(0, Math.min(80, (maxSliceHeight - 96 - equalHeight) / 2));
    const boundaries = [0];
    for (let part = 1; part < parts; part += 1) {
      const target = part * equalHeight;
      const first = Math.max(1, Math.floor((target - search) * thumbnail.height / bitmap.height));
      const last = Math.min(thumbnail.height - 2, Math.ceil((target + search) * thumbnail.height / bitmap.height));
      let bestRow = Math.round(target * thumbnail.height / bitmap.height);
      let bestScore = Infinity;
      for (let row = first; row <= last; row += 1) {
        let score = Math.abs(row * bitmap.height / thumbnail.height - target) * 10;
        for (let x = 1; x < thumbnail.width; x += 1) {
          const here = (row * thumbnail.width + x) * 4;
          const before = here - 4;
          score += Math.abs(pixels[here] - pixels[before]);
          score += Math.abs(pixels[here + 1] - pixels[before + 1]);
          score += Math.abs(pixels[here + 2] - pixels[before + 2]);
        }
        if (score < bestScore) {
          bestScore = score;
          bestRow = row;
        }
      }
      boundaries.push(Math.round(bestRow * bitmap.height / thumbnail.height));
    }
    boundaries.push(bitmap.height);
    return boundaries;
  }
  try {
    for (const [index, file] of evidenceFiles.entries()) {
      const bitmap = await createImageBitmap(file);
      imageBitmaps.push(bitmap);
      if (!bitmap.width || !bitmap.height || bitmap.width * bitmap.height > 12_000_000) {
        throw new Error("附件圖片尺寸過大或無效");
      }
      const layout = bitmap.width > bitmap.height * 1.2 ? "wide" : "portrait";
      const tileWidth = layout === "wide" ? right - left : (right - left - 24) / 2;
      const tileHeight = layout === "wide" ? (bottom - top - 24) / 2 : bottom - top;
      const scale = Math.min(1.4, tileWidth / bitmap.width);
      const maxSliceHeight = (tileHeight - 76) / scale;
      const parts = bitmap.height <= maxSliceHeight ? 1 : Math.ceil(bitmap.height / (maxSliceHeight - 96));
      // Spread a long image evenly, so its final page is not just a tiny strip.
      const breaks = imageBreaks(bitmap, parts, maxSliceHeight);
      for (let part = 0; part < parts; part += 1) {
        const sourceY = Math.max(0, breaks[part] - (part ? 48 : 0));
        const sourceEnd = Math.min(bitmap.height, breaks[part + 1] + (part + 1 < parts ? 48 : 0));
        addAttachment({ bitmap, name: file.name, number: index + 1, part: part + 1, parts, scale, sourceY, sourceHeight: sourceEnd - sourceY }, layout);
      }
    }
  } catch (error) {
    imageBitmaps.forEach(bitmap => bitmap.close());
    throw error;
  }

  const encoder = new TextEncoder();
  const objects = [];
  const totalPages = pages.length + attachmentPages.length;
  const pageIds = Array.from({ length: totalPages }, (_, index) => 5 + index * 3);
  objects[1] = `<< /Type /Catalog /Pages 2 0 R >>`;
  objects[2] = `<< /Type /Pages /Kids [${pageIds.map(id => `${id} 0 R`).join(" ")}] /Count ${totalPages} >>`;

  for (let index = 0; index < totalPages; index += 1) {
    const canvas = document.createElement("canvas");
    canvas.width = width;
    canvas.height = height;
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = "#ffffff";
    ctx.fillRect(0, 0, width, height);
    ctx.fillStyle = "#3f5936";
    ctx.font = `bold 32px ${fontFamily}`;
    ctx.fillText(reportTitle || "幣雷偵 CoinRadar | 報案資料整理", left, 80);
    ctx.fillRect(left, 106, right - left, 3);
    if (index < pages.length) {
      for (const line of pages[index]) {
        ctx.font = styleFor(line.kind).font;
        ctx.fillStyle = line.kind === "section" ? "#3f5936" : "#202923";
        ctx.fillText(line.text, left, line.y);
      }
    } else {
      const attachmentPage = attachmentPages[index - pages.length];
      const tileWidth = attachmentPage.layout === "wide" ? right - left : (right - left - 24) / 2;
      const tileHeight = attachmentPage.layout === "wide" ? (bottom - top - 24) / 2 : bottom - top;
      attachmentPage.items.forEach((attachment, slot) => {
        const { bitmap, name, number, part, parts, scale, sourceY, sourceHeight } = attachment;
        const tileX = attachmentPage.layout === "wide" ? left : left + slot * (tileWidth + 24);
        const tileY = attachmentPage.layout === "wide" ? top + slot * (tileHeight + 24) : top;
        ctx.fillStyle = "#202923";
        ctx.font = `bold 25px ${fontFamily}`;
        ctx.fillText(`附圖 ${number}  |  ${name}`, tileX, tileY + 26, tileWidth);
        ctx.fillStyle = "#6b716a";
        ctx.font = `20px ${fontFamily}`;
        ctx.fillText(`轉存 ${part} / ${parts}${parts > 1 ? "，相鄰頁略有重疊" : ""}；請保留原始檔`, tileX, tileY + 55, tileWidth);
        const drawWidth = bitmap.width * scale;
        const drawHeight = sourceHeight * scale;
        const drawX = tileX + (tileWidth - drawWidth) / 2;
        ctx.drawImage(bitmap, 0, sourceY, bitmap.width, sourceHeight, drawX, tileY + 76, drawWidth, drawHeight);
      });
    }
    ctx.fillStyle = "#6b716a";
    ctx.font = `22px ${fontFamily}`;
    ctx.fillText("使用者自行整理 · 非官方報案紀錄 · 原始證據請另行提供", left, height - 75);
    ctx.textAlign = "right";
    ctx.fillText(`${index + 1} / ${totalPages}`, right, height - 75);
    const image = atob(canvas.toDataURL("image/jpeg", 0.88).split(",")[1]);
    const imageBytes = Uint8Array.from(image, char => char.charCodeAt(0));
    const imageId = 3 + index * 3;
    const contentId = imageId + 1;
    const content = encoder.encode("q 595 0 0 842 0 0 cm /Im0 Do Q\n");
    objects[imageId] = [
      `<< /Type /XObject /Subtype /Image /Width ${width} /Height ${height} /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length ${imageBytes.length} >>\nstream\n`,
      imageBytes,
      "\nendstream",
    ];
    objects[contentId] = [`<< /Length ${content.length} >>\nstream\n`, content, "endstream"];
    objects[imageId + 2] = `<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /XObject << /Im0 ${imageId} 0 R >> >> /Contents ${contentId} 0 R >>`;
  }
  imageBitmaps.forEach(bitmap => bitmap.close());

  const chunks = [];
  const offsets = [0];
  let length = 0;
  function append(part) {
    const bytes = typeof part === "string" ? encoder.encode(part) : part;
    chunks.push(bytes);
    length += bytes.length;
  }
  append("%PDF-1.4\n");
  for (let id = 1; id < objects.length; id += 1) {
    offsets[id] = length;
    append(`${id} 0 obj\n`);
    const parts = Array.isArray(objects[id]) ? objects[id] : [objects[id]];
    parts.forEach(append);
    append("\nendobj\n");
  }
  const xref = length;
  append(`xref\n0 ${objects.length}\n0000000000 65535 f \n`);
  for (let id = 1; id < objects.length; id += 1) {
    append(`${String(offsets[id]).padStart(10, "0")} 00000 n \n`);
  }
  append(`trailer\n<< /Size ${objects.length} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`);
  return new Blob(chunks, { type: "application/pdf" });
};
