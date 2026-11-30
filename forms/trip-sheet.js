/* 교외체험학습 결과보고서(별지) — HWPX 양식의 사진 칸에 사진 1~5장을 크기 맞춰 넣고, 성명·학년 반 번을 채움
   (브라우저/Node 공용. 양식 기본값은 forms/trip-sheet-template.js 의 TRIP_SHEET_DEFAULT) */
(function (root) {
  const MAX = 5;
  const PX = 75;                       // 96dpi 픽셀 → HWPUNIT(1/7200인치)
  const PAD = 400;                     // 사진 칸 안쪽 여백(사진 사이 간격 = 2×PAD)
  const SAFE = 700;                    // 바깥 칸이 늘어나지 않도록 남겨 두는 여유
  // 일수(사진 장수)별 고정 칸 나누기: 줄마다 칸 수
  const GRID = { 1: [1], 2: [1, 1], 3: [2, 1], 4: [2, 2], 5: [2, 2, 1] };

  const wid = t => [...String(t)].reduce((a, c) => a + (/[ᄀ-ᇿ㄰-㆏가-힣]/.test(c) ? 2 : 1), 0);
  // 수정(겹쳐쓰기) 모드: 빈칸 폭 그대로 두고 그 안에 씀 → 칸·줄 길이 변화 없음
  const fit = (gap, val) => {
    val = String(val ?? ''); if (!val) return gap;
    const w = wid(val), L = gap.length; if (w >= L) return val;
    const left = Math.ceil((L - w) / 2);
    return ' '.repeat(left) + val + ' '.repeat(L - w - left);
  };
  const xesc = s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

  // 고정 칸: 칸 크기는 장수로만 정해지고, 사진은 칸 안에서 비율 유지·가운데 정렬. imgs: [{w,h}] (픽셀)
  // 반환: rows = [[{i, cw, ch, w, h, span}]] (cw·ch = 칸 크기, w·h = 사진 크기, HWPUNIT)
  function layout(imgs, W, H) {
    const plan = GRID[imgs.length]; if (!plan) throw new Error('사진은 1~' + MAX + '장');
    const cols = Math.max(...plan), rh = Math.floor(H / plan.length), colW = Math.floor(W / cols);
    let k = 0;
    const rows = plan.map(c => [...Array(c)].map(() => {
      const i = k++, span = cols / c, cw = colW * span, ch = rh, im = imgs[i];
      const s = Math.min((cw - 2 * PAD - 60) / im.w, (ch - 2 * PAD - 60) / im.h);
      return { i, cw, ch, span, w: Math.floor(im.w * s), h: Math.floor(im.h * s) };
    }));
    return { cols, rows, W: colW * cols, H: rh * plan.length };
  }

  function picXml(id, binId, px, sz) {
    const ow = px.w * PX, oh = px.h * PX, cw = sz.w, ch = sz.h;
    const sx = (cw / ow).toFixed(6), sy = (ch / oh).toFixed(6);
    return `<hp:pic id="${id}" zOrder="${id % 1000}" numberingType="PICTURE" textWrap="TOP_AND_BOTTOM" textFlow="BOTH_SIDES" lock="0" dropcapstyle="None" href="" groupLevel="0" instid="${id + 7000}" reverse="0">` +
      `<hp:offset x="0" y="0"/><hp:orgSz width="${ow}" height="${oh}"/><hp:curSz width="${cw}" height="${ch}"/><hp:flip horizontal="0" vertical="0"/>` +
      `<hp:rotationInfo angle="0" centerX="${Math.floor(cw / 2)}" centerY="${Math.floor(ch / 2)}" rotateimage="1"/>` +
      `<hp:renderingInfo><hc:transMatrix e1="1" e2="0" e3="0" e4="0" e5="1" e6="0"/><hc:scaMatrix e1="${sx}" e2="0" e3="0" e4="0" e5="${sy}" e6="0"/><hc:rotMatrix e1="1" e2="0" e3="0" e4="0" e5="1" e6="0"/></hp:renderingInfo>` +
      `<hc:img binaryItemIDRef="${binId}" bright="0" contrast="0" effect="REAL_PIC" alpha="0"/>` +
      `<hp:imgRect><hc:pt0 x="0" y="0"/><hc:pt1 x="${ow}" y="0"/><hc:pt2 x="${ow}" y="${oh}"/><hc:pt3 x="0" y="${oh}"/></hp:imgRect>` +
      `<hp:imgClip left="0" right="${ow}" top="0" bottom="${oh}"/><hp:inMargin left="0" right="0" top="0" bottom="0"/><hp:imgDim dimwidth="${ow}" dimheight="${oh}"/><hp:effects/>` +
      `<hp:sz width="${cw}" widthRelTo="ABSOLUTE" height="${ch}" heightRelTo="ABSOLUTE" protect="0"/>` +
      `<hp:pos treatAsChar="1" affectLSpacing="0" flowWithText="1" allowOverlap="0" holdAnchorAndSO="0" vertRelTo="PARA" horzRelTo="COLUMN" vertAlign="TOP" horzAlign="LEFT" vertOffset="0" horzOffset="0"/>` +
      `<hp:outMargin left="0" right="0" top="0" bottom="0"/><hp:shapeComment>그림입니다.</hp:shapeComment></hp:pic>`;
  }

  // header.xml 에 항목(paraPr/charPr) 하나 덧붙이고 새 id 반환
  function addItem(head, wrapTag, tag, srcId, edit) {
    const m = head.match(new RegExp(`<hh:${tag} id="${srcId}"[\\s\\S]*?</hh:${tag}>`));
    if (!m) throw new Error(`양식 header 에 ${tag} ${srcId} 가 없습니다`);
    const ids = (head.match(new RegExp(`<hh:${tag} id="(\\d+)"`, 'g')) || []).map(x => +x.match(/\d+/)[0]);
    const nid = Math.max(...ids) + 1;
    const item = edit(m[0].replace(`id="${srcId}"`, `id="${nid}"`));
    head = head.replace(new RegExp(`(<hh:${wrapTag} itemCnt=")(\\d+)(")`), (_, a, n, b) => a + (+n + 1) + b)
      .replace(`</hh:${wrapTag}>`, item + `</hh:${wrapTag}>`);
    return { head, id: nid };
  }

  // info: {name, grade, cls, no}; photos: [{bytes: Uint8Array, w, h}] (JPEG, 픽셀 크기)
  async function buildSheet(JSZip, templateBuf, info, photos) {
    if (!photos.length) throw new Error('사진이 없습니다');
    if (photos.length > MAX) throw new Error(`사진은 ${MAX}장까지 넣을 수 있습니다`);
    const src = await JSZip.loadAsync(templateBuf);
    let sec = await src.file('Contents/section0.xml').async('string');
    let head = await src.file('Contents/header.xml').async('string');
    let hpf = await src.file('Contents/content.hpf').async('string');

    // (1) 학년 반 번 — 수정 모드
    const reCls = /(\d*)학년(\s+)반(\s+)번/;
    if (!reCls.test(sec)) throw new Error("양식에서 '학년 반 번' 칸을 찾을 수 없습니다");
    sec = sec.replace(reCls, (_, g, a, b) => `${info.grade || g}학년${fit(a, info.cls)}반${fit(b, info.no)}번`);

    // (2) 성명 — '성 명' 칸 바로 오른쪽 칸(비어 있음)에 씀
    const cells = [...sec.matchAll(/<hp:tc\b[\s\S]*?<\/hp:tc>/g)];
    const ni = cells.findIndex(m => /<hp:t[^>]*>\s*성\s*명\s*<\/hp:t>/.test(m[0]));
    if (ni < 0 || !cells[ni + 1]) throw new Error("양식에서 '성 명' 칸을 찾을 수 없습니다");
    const nameCell = cells[ni + 1][0];
    const filled = nameCell.replace(/<hp:run charPrIDRef="(\d+)"\s*\/>/, (_, c) => `<hp:run charPrIDRef="${c}"><hp:t>${xesc(info.name || '')}</hp:t></hp:run>`);
    sec = sec.replace(nameCell, () => filled);

    // (3) 사진 칸 = 가장 큰 칸
    const cells2 = [...sec.matchAll(/<hp:tc\b[\s\S]*?<\/hp:tc>/g)].map(m => {
      const s = m[0].match(/<hp:cellSz width="(\d+)" height="(\d+)"\/>/), g = m[0].match(/<hp:cellMargin left="(\d+)" right="(\d+)" top="(\d+)" bottom="(\d+)"\/>/);
      return { x: m[0], w: +s[1], h: +s[2], m: g ? g.slice(1).map(Number) : [141, 141, 141, 141] };
    }).sort((a, b) => b.w * b.h - a.w * a.h);
    const box = cells2[0];
    const W = box.w - box.m[0] - box.m[1] - SAFE, H = box.h - box.m[2] - box.m[3] - SAFE;
    const pm = box.x.match(/<hp:p id="\d+" paraPrIDRef="(\d+)"[^>]*>[\s\S]*?<hp:run charPrIDRef="(\d+)"/);
    const [ppSrc, cpSrc] = pm ? [pm[1], pm[2]] : ['0', '0'];

    // 사진 문단: 가운데 정렬, 줄 간격 100%, 위아래 여백 0 / 글자는 작게
    let r = addItem(head, 'paraProperties', 'paraPr', ppSrc, x => x
      .replace(/<hh:align horizontal="\w+"/, '<hh:align horizontal="CENTER"')
      .replace(/snapToGrid="1"/, 'snapToGrid="0"')
      .replace(/<hh:lineSpacing type="\w+" value="\d+"/g, '<hh:lineSpacing type="PERCENT" value="100"')
      .replace(/<hc:prev value="\d+"/g, '<hc:prev value="0"')
      .replace(/<hc:next value="\d+"/g, '<hc:next value="0"'));
    head = r.head; const ppId = r.id;
    r = addItem(head, 'charProperties', 'charPr', cpSrc, x => x.replace(/height="\d+"/, 'height="1000"'));
    head = r.head; const cpId = r.id;

    // 사진 칸 안에 테두리 없는 표(borderFill 1)를 넣어 칸을 고정으로 나눔
    const lay = layout(photos, W, H);
    let pid = 1260800000;
    const para = inner => `<hp:p id="2147483648" paraPrIDRef="${ppId}" styleIDRef="0" pageBreak="0" columnBreak="0" merged="0"><hp:run charPrIDRef="${cpId}">${inner}<hp:t/></hp:run></hp:p>`;
    const trs = lay.rows.map((row, ri) => '<hp:tr>' + row.map((z, ci) =>
      `<hp:tc name="" header="0" hasMargin="1" protect="0" editable="0" dirty="0" borderFillIDRef="1">` +
      `<hp:subList id="" textDirection="HORIZONTAL" lineWrap="BREAK" vertAlign="CENTER" linkListIDRef="0" linkListNextIDRef="0" textWidth="0" textHeight="0" hasTextRef="0" hasNumRef="0">` +
      para(picXml(pid++, `trip${z.i + 1}`, photos[z.i], z)) + `</hp:subList>` +
      `<hp:cellAddr colAddr="${ci * z.span}" rowAddr="${ri}"/><hp:cellSpan colSpan="${z.span}" rowSpan="1"/>` +
      `<hp:cellSz width="${z.cw}" height="${z.ch}"/><hp:cellMargin left="${PAD}" right="${PAD}" top="${PAD}" bottom="${PAD}"/></hp:tc>`).join('') + '</hp:tr>').join('');
    const tbl = `<hp:tbl id="${pid++}" zOrder="1" numberingType="TABLE" textWrap="TOP_AND_BOTTOM" textFlow="BOTH_SIDES" lock="0" dropcapstyle="None" pageBreak="NONE" repeatHeader="0" rowCnt="${lay.rows.length}" colCnt="${lay.cols}" cellSpacing="0" borderFillIDRef="1" noAdjust="1">` +
      `<hp:sz width="${lay.W}" widthRelTo="ABSOLUTE" height="${lay.H}" heightRelTo="ABSOLUTE" protect="0"/>` +
      `<hp:pos treatAsChar="1" affectLSpacing="0" flowWithText="1" allowOverlap="0" holdAnchorAndSO="0" vertRelTo="PARA" horzRelTo="COLUMN" vertAlign="TOP" horzAlign="LEFT" vertOffset="0" horzOffset="0"/>` +
      `<hp:outMargin left="0" right="0" top="0" bottom="0"/><hp:inMargin left="0" right="0" top="0" bottom="0"/>${trs}</hp:tbl>`;
    const newBox = box.x.replace(/(<hp:subList [^>]*>)[\s\S]*(<\/hp:subList>)/, (_, a, b) => a + para(tbl) + b);
    sec = sec.replace(box.x, () => newBox);
    // 줄 배치 캐시 제거 → 한글이 열 때 다시 계산
    sec = sec.replace(/<hp:linesegarray>[\s\S]*?<\/hp:linesegarray>/g, '');

    // (4) 그림 파일 등록
    const items = photos.map((_, i) => `<opf:item id="trip${i + 1}" href="BinData/trip${i + 1}.jpg" media-type="image/jpg" isEmbeded="1"/>`).join('');
    hpf = hpf.replace('</opf:manifest>', items + '</opf:manifest>');

    const out = new JSZip();
    out.file('mimetype', await src.file('mimetype').async('uint8array'), { compression: 'STORE' });
    for (const name of Object.keys(src.files)) {
      const f = src.files[name];
      if (f.dir || name === 'mimetype' || name === 'Preview/PrvImage.png') continue;
      if (name === 'Contents/section0.xml') out.file(name, sec);
      else if (name === 'Contents/header.xml') out.file(name, head);
      else if (name === 'Contents/content.hpf') out.file(name, hpf);
      else out.file(name, await f.async('uint8array'));
    }
    photos.forEach((p, i) => out.file(`BinData/trip${i + 1}.jpg`, p.bytes, { compression: 'STORE' }));
    return out;
  }

  const api = { MAX, layout, buildSheet };
  if (typeof module !== 'undefined') module.exports = api; else root.TripSheet = api;
})(this);
