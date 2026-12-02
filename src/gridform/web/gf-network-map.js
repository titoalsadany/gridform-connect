// Offline topology view. All engineering results remain in the project panels.
import { busName } from './gf-viz.js';
import { t } from './gf-i18n.js';

export function drawNetworkMap(host, topo, onPick) {
  const make = (name, attrs) => {
    const node = document.createElementNS('http://www.w3.org/2000/svg', name);
    for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
    return node;
  };
  const xs = topo.buses.map(b => b.x), ys = topo.buses.map(b => -b.y);
  const x = Math.min(...xs), y = Math.min(...ys);
  const width = Math.max(1, Math.max(...xs) - x), height = Math.max(1, Math.max(...ys) - y);
  const radius = Math.max(width, height) / 110;
  const pad = radius * 4;
  const svg = make('svg', { class: 'pj-map', role: 'group', 'aria-label': t('Network'),
    viewBox: [x-pad, y-pad, width+2*pad, height+2*pad].join(' ') });
  const points = new Map(topo.buses.map(b => [b.id, b]));
  for (const line of topo.lines) {
    const a = points.get(line.from), b = points.get(line.to);
    svg.append(make('line', { x1: a.x, y1: -a.y, x2: b.x, y2: -b.y }));
  }
  for (const b of topo.buses) {
    if (b.kind !== 'home') continue;
    const node = make('circle', { cx: b.x, cy: -b.y, r: radius, role: 'button',
      tabindex: 0, 'data-bus': b.id, 'aria-label': busName(b.id) });
    const title = make('title', {});
    title.textContent = busName(b.id);
    node.append(title);
    node.addEventListener('click', () => onPick(b.id));
    node.addEventListener('keydown', e => {
      if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onPick(b.id); }
    });
    svg.append(node);
  }
  host.append(svg);
}
