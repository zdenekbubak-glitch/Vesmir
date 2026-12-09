'use strict';

const canvas = document.querySelector('#map');
const list = document.querySelector('#objects');
const status = document.querySelector('#status');
const details = document.querySelector('#details');
const nameHeading = document.querySelector('#selected-name');
const format = (value, digits = 0) => new Intl.NumberFormat('cs-CZ', { maximumFractionDigits: digits }).format(value);
const rad = degrees => degrees * Math.PI / 180;
const clamp = (value, min, max) => Math.max(min, Math.min(max, value));

function node(tag, content = '') {
  const element = document.createElement(tag);
  element.textContent = content;
  return element;
}

function link(source) {
  const anchor = node('a', source.label);
  anchor.href = source.url;
  return anchor;
}

function withUncertainty(estimate, factor, digits) {
  const value = format(estimate.value * factor, digits);
  const minus = format(estimate.minus * factor, digits);
  const plus = format(estimate.plus * factor, digits);
  return plus === minus ? `${value} ± ${plus}` : `${value} (+${plus} / −${minus})`;
}

function init(data) {
  const ctx = canvas.getContext('2d');
  const ly = data.pc_in_light_years;
  const objects = [...data.objects].sort((a, b) => a.distance_pc.value - b.distance_pc.value);
  const localButton = document.querySelector('#local');
  const galaxyButton = document.querySelector('#galaxy');
  const zoomIn = document.querySelector('#zoom-in');
  const zoomOut = document.querySelector('#zoom-out');
  const overhead = document.querySelector('#overhead');
  const side = document.querySelector('#side');
  const quick = document.querySelector('#quick');
  const quickHint = document.querySelector('#quick-hint');
  const quickObject = document.querySelector('#quick-object');
  const quickName = document.querySelector('#quick-name');
  const galaxy = objects.find(object => object.id === 'sgr-a');
  const size = object => object.mass_solar.value < 10 ? 5 : object.mass_solar.value < 30 ? 7 : 10;
  const pointers = new Map();
  const buttons = new Map();
  const view = { mode: 'local', x: 0, y: 0, offsetX: 0, offsetY: 0, yaw: 0, tilt: 0,
                 zoom: 1, width: 0, height: 0, scale: 1 };
  let visible = [];
  let selected = null;
  let gesture = null;

  for (const object of objects) {
    const d = object.distance_pc.value * ly;
    const l = rad(object.coordinates.l_deg);
    const b = rad(object.coordinates.b_deg);
    object.position = {
      x: d * Math.cos(b) * Math.cos(l), y: d * Math.cos(b) * Math.sin(l), z: d * Math.sin(b),
    };
    const row = node('li');
    const button = node('button');
    button.type = 'button';
    button.setAttribute('aria-pressed', 'false');
    button.append(node('span', object.name), node('span', `${format(d)} sv. let`), node('small', object.status));
    button.addEventListener('click', () => select(object, true));
    buttons.set(object.id, button);
    row.append(button);
    list.append(row);
  }

  function select(object, fromList = false) {
    selected = object;
    for (const [id, button] of buttons) button.setAttribute('aria-pressed', String(id === object.id));
    details.hidden = false;
    nameHeading.textContent = object.name;
    document.querySelector('#study-state').textContent = object.status;
    const diam = 5.91 * object.mass_solar.value;
    const z = object.position.z;
    const relativeZ = `${format(Math.abs(z))} sv. let ${z >= 0 ? 'nad' : 'pod'} rovinou`;
    const fields = [
      ['Vzdálenost od Slunce', `${withUncertainty(object.distance_pc, ly, 0)} sv. let`],
      ['Hmotnost', `${withUncertainty(object.mass_solar, 1, 2)} M☉`],
      ['Spin (rotace černé díry)', object.spin === null ? 'nezměřen' : object.spin],
      ['Ekvivalentní průměr', `asi ${format(diam < 1e4 ? diam : Math.round(diam / 10000) * 10000)} km, pokud by černá díra nerotovala`],
      ['Výška z v mapě', relativeZ],
      ['Společník či systém', object.companion],
      ['Metoda zjištění', object.method],
      ['Ověřeno', new Date(`${object.checked}T12:00:00Z`).toLocaleDateString('cs-CZ')],
    ];
    if (object.source_id) fields.push(['Gaia DR4 ID', object.source_id]);
    document.querySelector('#measurements').replaceChildren(...fields.flatMap(([label, value]) => [node('dt', label), node('dd', value)]));
    document.querySelector('#distance-method').textContent = object.distance_method;
    document.querySelector('#sources').replaceChildren(...object.sources.map(source => {
      const item = node('li');
      item.append(link(source));
      return item;
    }));
    quickName.textContent = object.name;
    document.querySelector('#quick-state').textContent = object.status;
    document.querySelector('#quick-metrics').replaceChildren(
      node('span', `${format(object.distance_pc.value * ly)} sv. let`),
      node('span', `${format(object.mass_solar.value, 2)}× hmotnost Slunce`),
    );
    quickHint.hidden = true;
    quickObject.hidden = false;
    comparison(diam, object.id === galaxy.id);
    status.textContent = `Vybráno: ${object.name}.`;
    if (ctx && fromList) {
      if (object.id === galaxy.id) show('galaxy', true);
      else if (view.mode === 'galaxy' || !visible.some(point => point.object === object)) show('local', true);
    }
    draw();
    if (fromList) (ctx ? quickName : nameHeading).focus();
    else if (ctx) quick.scrollIntoView({ block: 'nearest' });
  }

  function comparison(diameter, isGalaxy) {
    const reference = isGalaxy ? {
      km: 149597870.7, name: 'Jedna astronomická jednotka (přibližně střední vzdálenost Země od Slunce)',
      label: 'Definice astronomické jednotky (IAU)', url: 'https://www.iau.org/static/resolutions/IAU2012_English.pdf',
    } : {
      km: 42.195, name: 'Délka maratonu', label: 'Délka maratonu (World Athletics)',
      url: 'https://worldathletics.org/disciplines/road-running/marathon',
    };
    const limit = Math.max(diameter, reference.km);
    function scaleRow(label, length, digits, roundLength = false) {
      const box = node('div');
      box.className = 'scale-row';
      const track = node('div');
      track.className = 'scale-track';
      track.setAttribute('aria-hidden', 'true');
      const line = node('span');
      line.style.width = `${100 * length / limit}%`;
      track.append(line);
      const number = roundLength ? Math.round(length / 10000) * 10000 : length;
      box.append(node('div', `${label} · ${format(number, digits)} km`), track);
      return box;
    }
    document.querySelector('#sizes').replaceChildren(
      scaleRow('Ekvivalentní průměr při nulové rotaci', diameter, 0, isGalaxy),
      scaleRow(reference.name, reference.km, 3),
    );
    document.querySelector('#quick-sizes').replaceChildren(
      scaleRow('Průměr při nulové rotaci', diameter, 0, isGalaxy),
      scaleRow(isGalaxy ? 'Astronomická jednotka' : 'Délka maratonu', reference.km, isGalaxy ? 0 : 3),
    );
    document.querySelector('#reference-source').replaceChildren(link(reference));
  }

  function project(x, y, z) {
    const along = x * Math.cos(view.yaw) - y * Math.sin(view.yaw);
    const across = x * Math.sin(view.yaw) + y * Math.cos(view.yaw);
    return [along, across * Math.cos(view.tilt) + z * Math.sin(view.tilt)];
  }

  function screen(x, y, z = 0) {
    const [u, v] = project(x - view.x, y - view.y, z);
    return [view.width / 2 + (u + view.offsetX) * view.scale, view.height / 2 - (v + view.offsetY) * view.scale];
  }

  function path(points, color, width = 1) {
    ctx.beginPath();
    points.forEach(([x, y], i) => i ? ctx.lineTo(x, y) : ctx.moveTo(x, y));
    ctx.strokeStyle = color;
    ctx.lineWidth = width;
    ctx.stroke();
  }

  function drawDisk() {
    const { x, y } = galaxy.position;
    const [sx, sy] = screen(x, y);
    const radius = data.disk_radius_ly * view.scale;
    const aspect = Math.max(.002, Math.abs(Math.cos(view.tilt)));
    ctx.save();
    ctx.translate(sx, sy);
    ctx.scale(1, aspect);
    const gradient = ctx.createRadialGradient(0, 0, 0, 0, 0, radius);
    gradient.addColorStop(0, '#53453a');
    gradient.addColorStop(.24, '#28354b');
    gradient.addColorStop(.72, '#18253a');
    gradient.addColorStop(1, '#0a111f');
    ctx.beginPath();
    ctx.arc(0, 0, radius, 0, Math.PI * 2);
    ctx.fillStyle = gradient;
    ctx.fill();
    ctx.restore();
    for (let arm = 0; arm < 4; arm++) {
      const points = [];
      for (let step = 0; step < 78; step++) {
        const theta = arm * Math.PI / 2 + step * .055;
        const r = 4300 * Math.exp(step * .030);
        points.push(screen(x + r * Math.cos(theta), y + r * Math.sin(theta)));
      }
      path(points, '#6d839c29', Math.max(2, radius * .075));
      path(points, '#7f91ac21', Math.max(1, radius * .033));
    }
    ctx.beginPath();
    ctx.ellipse(sx, sy, radius, radius * aspect, 0, 0, Math.PI * 2);
    ctx.strokeStyle = '#34495f';
    ctx.lineWidth = 1;
    ctx.stroke();
  }

  function updateRuler() {
    const ideal = Math.min(115, view.width * .3) / view.scale;
    const power = 10 ** Math.floor(Math.log10(ideal));
    const step = [5, 2, 1].find(value => value * power <= ideal) * power;
    document.querySelector('#ruler-line').style.width = `${step * view.scale}px`;
    document.querySelector('#ruler-label').textContent = `${format(step)} sv. let`;
    return step;
  }

  function grid(step) {
    const tiltCos = Math.abs(Math.cos(view.tilt));
    if (tiltCos < .04) {
      const [, y] = screen(0, 0);
      path([[0, y], [view.width, y]], '#46566b');
      return;
    }
    const range = (Math.hypot(view.width, view.height) / view.scale + Math.hypot(view.offsetX, view.offsetY)) / tiltCos;
    const spacing = step * Math.max(1, Math.ceil(.25 / tiltCos));
    const limit = Math.min(range, spacing * 100);
    const xMin = view.x - limit, xMax = view.x + limit;
    const yMin = view.y - limit, yMax = view.y + limit;
    for (let x = Math.ceil(xMin / spacing) * spacing; x <= xMax; x += spacing) {
      path([screen(x, yMin), screen(x, yMax)], x ? '#22324785' : '#46566b');
    }
    for (let y = Math.ceil(yMin / spacing) * spacing; y <= yMax; y += spacing) {
      path([screen(xMin, y), screen(xMax, y)], y ? '#22324785' : '#46566b');
    }
  }

  function compass() {
    const x = view.width - 47, y = 64;
    ctx.fillStyle = '#0a1424ee';
    ctx.fillRect(x - 34, y - 34, 69, 68);
    ctx.font = '650 11px system-ui';
    const axes = [
      ['X', '#ffcf83', [1, 0, 0]], ['Y', '#96bbda', [0, 1, 0]], ['Z', '#c4e7fd', [0, 0, 1]],
    ];
    const positions = [];
    for (const [label, colour, axis] of axes) {
      const [a, b] = project(...axis);
      const length = Math.hypot(a, b);
      ctx.fillStyle = colour;
      if (length < .14) {
        ctx.fillText(`${label} ⊙`, x + 5, y + 13);
        continue;
      }
      path([[x, y], [x + a * 23, y - b * 23]], colour, 1.5);
      let labelX = x + a / length * (length * 23 + 6) - 3;
      const labelY = y - b / length * (length * 23 + 6);
      if (positions.some(([px, py]) => Math.abs(px - labelX) < 10 && Math.abs(py - labelY) < 11)) labelX += 11;
      ctx.fillText(label, labelX, labelY);
      positions.push([labelX, labelY]);
    }
    ctx.beginPath();
    ctx.arc(x, y, 2, 0, Math.PI * 2);
    ctx.fillStyle = '#d4e4f5';
    ctx.fill();
  }

  function marker(x, y, radius, isCandidate, active) {
    ctx.save();
    if (active) {
      ctx.strokeStyle = '#ffe0a2';
      ctx.lineWidth = 1.5;
      ctx.strokeRect(x - radius - 5, y - radius - 5, (radius + 5) * 2, (radius + 5) * 2);
    }
    ctx.beginPath();
    ctx.arc(x, y, radius, 0, Math.PI * 2);
    ctx.fillStyle = '#06070b';
    ctx.fill();
    ctx.strokeStyle = active ? '#ffe4ad' : '#f0c77b';
    ctx.lineWidth = 1.6;
    if (isCandidate) ctx.setLineDash([2.4, 2.4]);
    ctx.stroke();
    ctx.restore();
  }

  function label(text, x, y, radius, occupied) {
    const width = ctx.measureText(text).width + 10;
    const options = [[x + radius + 5, y - 10], [x - width - radius - 5, y - 10],
                     [x - width / 2, y + radius + 5], [x - width / 2, y - radius - 24]];
    const fit = options.find(([left, top]) => left > 4 && top > 25 && left + width < view.width - 4 &&
      (top > 99 || left + width < view.width - 82) &&
      top + 20 < view.height - 31 && !occupied.some(rect => left < rect.x + rect.w && left + width > rect.x && top < rect.y + rect.h && top + 20 > rect.y));
    if (!fit) return;
    const [left, top] = fit;
    ctx.fillStyle = '#0a1424ee';
    ctx.fillRect(left, top, width, 20);
    ctx.fillStyle = '#eef5ff';
    ctx.fillText(text, left + 5, top + 10);
    occupied.push({ x: left, y: top, w: width, h: 20 });
  }

  function draw() {
    if (!ctx || !view.width || !view.height) return;
    view.scale = Math.min(view.width, view.height) * .44 * view.zoom /
      (view.mode === 'local' ? 2000 : data.disk_radius_ly);
    ctx.fillStyle = '#0a111f';
    ctx.fillRect(0, 0, view.width, view.height);
    if (view.mode === 'galaxy') drawDisk();
    grid(updateRuler());

    const near = objects.filter(object => object.id !== galaxy.id);
    const collapse = view.mode === 'galaxy' && view.scale * 1900 < 24;
    const plotted = collapse ? [galaxy] : objects;
    visible = plotted.map(object => {
      const [x, y] = screen(object.position.x, object.position.y, object.position.z);
      return { x, y, radius: size(object), object };
    }).filter(({ x, y }) => x >= 0 && x <= view.width && y >= 0 && y <= view.height);
    const [sx, sy] = screen(0, 0);
    ctx.beginPath();
    ctx.arc(sx, sy, 4, 0, Math.PI * 2);
    ctx.fillStyle = '#ffd58c';
    ctx.fill();
    ctx.font = '600 13px system-ui';
    ctx.textBaseline = 'middle';
    if (collapse) {
      ctx.strokeStyle = '#9bb8d1';
      ctx.setLineDash([2, 3]);
      ctx.beginPath();
      ctx.arc(sx, sy, 10, 0, Math.PI * 2);
      ctx.stroke();
      ctx.setLineDash([]);
    }
    const occupied = visible.map(({ x, y, radius }) => ({ x: x - radius, y: y - radius, w: radius * 2, h: radius * 2 }));
    if (Math.abs(view.tilt) > .08) {
      ctx.setLineDash([3, 4]);
      for (const { x, y, object } of visible) {
        const base = screen(object.position.x, object.position.y);
        path([base, [x, y]], '#91b2d080');
      }
      ctx.setLineDash([]);
    }
    for (const { x, y, radius, object } of visible) marker(x, y, radius, object.candidate, object === selected);
    const active = visible.find(point => point.object === selected);
    if (active) label(active.object.name, active.x, active.y, active.radius, occupied);
    label(collapse ? `Slunce · ${near.length} systémů Gaia v okolí` : 'Slunce', sx, sy, collapse ? 11 : 4, occupied);
    for (const { x, y, radius, object } of visible) {
      if (object !== selected) label(object.name, x, y, radius, occupied);
    }
    compass();
  }

  function resize() {
    view.width = canvas.clientWidth;
    view.height = canvas.clientHeight;
    const dpr = Math.min(window.devicePixelRatio || 1, 3);
    canvas.width = Math.round(dpr * view.width);
    canvas.height = Math.round(dpr * view.height);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    draw();
  }

  function zoomBy(factor, point = [view.width / 2, view.height / 2]) {
    const next = clamp(view.zoom * factor, .4, view.mode === 'local' ? 10 : 5);
    const ratio = 1 - view.zoom / next;
    view.offsetX -= (point[0] - view.width / 2) / view.scale * ratio;
    view.offsetY += (point[1] - view.height / 2) / view.scale * ratio;
    view.zoom = next;
    draw();
  }

  function pan(dx, dy) {
    view.offsetX += dx / view.scale;
    view.offsetY -= dy / view.scale;
    draw();
  }

  function orient(yaw, tilt) {
    view.yaw = yaw;
    view.tilt = clamp(tilt, -Math.PI / 2, Math.PI / 2);
    overhead.setAttribute('aria-pressed', String(Math.abs(view.tilt) < .001));
    side.setAttribute('aria-pressed', String(Math.abs(view.tilt) >= Math.PI / 2 - .001));
    draw();
  }

  function rotate(dx, dy) {
    orient(view.yaw + dx * .008, view.tilt + dy * .008);
  }

  function show(mode, keep = false) {
    view.mode = mode;
    view.x = mode === 'galaxy' ? galaxy.position.x : 0;
    view.y = mode === 'galaxy' ? galaxy.position.y : 0;
    view.offsetX = view.offsetY = 0;
    view.zoom = 1;
    if (!keep) {
      selected = null;
      details.hidden = true;
      quickObject.hidden = true;
      quickHint.hidden = false;
      for (const button of buttons.values()) button.setAttribute('aria-pressed', 'false');
      status.textContent = mode === 'local' ? 'Pohled je vycentrovaný na Slunce.' : 'Pohled na hvězdný disk Mléčné dráhy.';
    }
    localButton.setAttribute('aria-pressed', String(mode === 'local'));
    galaxyButton.setAttribute('aria-pressed', String(mode === 'galaxy'));
    document.querySelector('#mode').textContent = mode === 'local' ? 'Okolí Slunce' : 'Hvězdný disk Mléčné dráhy';
    orient(0, 0);
  }

  function pointerPosition(event) {
    const rect = canvas.getBoundingClientRect();
    return [event.clientX - rect.left, event.clientY - rect.top];
  }

  function pinch() {
    const [a, b] = [...pointers.values()];
    if (!b) return null;
    return { point: [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2], distance: Math.hypot(a[0] - b[0], a[1] - b[1]) };
  }

  function pick([x, y]) {
    const [sx, sy] = screen(0, 0);
    if (view.mode === 'galaxy' && view.scale * 1900 < 24 && Math.hypot(sx - x, sy - y) <= 22) {
      show('local');
      return;
    }
    const hits = visible.map(point => ({ point, distance: Math.hypot(x - point.x, y - point.y) }));
    hits.sort((a, b) => a.distance - b.distance);
    if (hits.length && hits[0].distance <= 22) select(hits[0].point.object);
  }

  if (!ctx) {
    status.textContent = 'Mapové zobrazení není dostupné. Vyberte objekt ze seznamu.';
    return;
  }
  document.querySelector('#interactive').hidden = false;
  localButton.onclick = () => show('local');
  galaxyButton.onclick = () => show('galaxy');
  overhead.onclick = () => orient(0, 0);
  side.onclick = () => orient(view.yaw, Math.PI / 2);
  document.querySelector('#reset').onclick = () => show('local');
  zoomIn.onclick = () => zoomBy(1.35);
  zoomOut.onclick = () => zoomBy(1 / 1.35);
  canvas.addEventListener('wheel', event => {
    event.preventDefault();
    zoomBy(Math.exp(clamp(-event.deltaY, -170, 170) * .0035), pointerPosition(event));
  }, { passive: false });
  canvas.addEventListener('keydown', event => {
    const move = event.shiftKey ? pan : rotate;
    switch (event.key) {
      case 'ArrowLeft': move(35, 0); break;
      case 'ArrowRight': move(-35, 0); break;
      case 'ArrowUp': move(0, 35); break;
      case 'ArrowDown': move(0, -35); break;
      case '+': case '=': zoomBy(1.35); break;
      case '-': zoomBy(1 / 1.35); break;
      case 'Home': show('local'); break;
      default: return;
    }
    event.preventDefault();
  });
  canvas.addEventListener('pointerdown', event => {
    if (event.button !== 0 || pointers.size >= 2) return;
    canvas.setPointerCapture(event.pointerId);
    const point = pointerPosition(event);
    pointers.set(event.pointerId, point);
    gesture = pointers.size === 1 ? { start: point, moved: false } : { start: point, moved: true };
  });
  canvas.addEventListener('pointermove', event => {
    const last = pointers.get(event.pointerId);
    if (!last) return;
    const previousPinch = pinch();
    const point = pointerPosition(event);
    pointers.set(event.pointerId, point);
    if (previousPinch) {
      const next = pinch();
      pan(next.point[0] - previousPinch.point[0], next.point[1] - previousPinch.point[1]);
      if (previousPinch.distance > 0) zoomBy(next.distance / previousPinch.distance, next.point);
    } else if (gesture.moved || Math.hypot(point[0] - gesture.start[0], point[1] - gesture.start[1]) > 5) {
      gesture.moved = true;
      const move = event.shiftKey ? pan : rotate;
      move(point[0] - last[0], point[1] - last[1]);
    }
  });
  canvas.addEventListener('pointerup', event => {
    if (!pointers.has(event.pointerId)) return;
    pointers.delete(event.pointerId);
    if (!gesture.moved && !pointers.size) pick(pointerPosition(event));
  });
  for (const type of ['pointercancel', 'lostpointercapture']) {
    canvas.addEventListener(type, event => pointers.delete(event.pointerId));
  }
  new ResizeObserver(resize).observe(canvas);
  resize();
  show('local');
}

fetch('../../data/blizke-cerne-diry-2026-12-04.json?v=2')
  .then(response => {
    if (!response.ok) throw new Error('Z katalogu nebyla načtena data.');
    return response.json();
  })
  .then(init)
  .catch(() => {
    const source = link({ label: 'Otevřít statický datový soubor', url: '../../data/blizke-cerne-diry-2026-12-04.json' });
    status.replaceChildren('Mapu se nepodařilo načíst. ', source);
  });
