// PNG export of the canvas, drawn with Canvas2D from the same resource
// state the React Flow canvas renders (no new dependency: html-to-image
// is not in package.json, and foreignObject serialization would need
// inlined styles + icons). Layout mirrors App.tsx node sizes and the
// parent-relative positions; NSG associations are dashed lines. Service
// icons are the official unmodified SVGs from /static/icons/ drawn next
// to the product name; kinds without an icon get the generic glyph.
// Limitation: this is a clean diagram render, not a pixel screenshot —
// React Flow controls/handles and the traffic edge are not included.
import { kindIcon } from './icons';
import type { LabResource } from './types';

export interface PngNode {
  id: string;
  kind: string;
  label: string;
  sub: string;
  productName: string;
  iconUrl: string | null;
  x: number;
  y: number;
  width: number;
  height: number;
  group: boolean;
}

export interface PngScene {
  nodes: PngNode[];
  associations: { from: PngNode; to: PngNode }[];
  width: number;
  height: number;
}

const SIZES: Record<string, { width: number; height: number }> = {
  vnet: { width: 640, height: 330 },
  subnet: { width: 270, height: 230 },
  vm: { width: 190, height: 76 },
  nsg: { width: 190, height: 76 },
};
const PAD = 24;
const TITLE_H = 44;

/** Absolute canvas position: x/y are parent-relative (subnet in VNet,
 *  VM/NSG in subnet); walk the parent chain, cycle-safe. */
export function absolutePosition(
  resource: LabResource, byId: Map<string, LabResource>,
): { x: number; y: number } {
  let x = resource.x;
  let y = resource.y;
  const seen = new Set([resource.id]);
  let parentId = resource.parentId;
  while (parentId && byId.has(parentId) && !seen.has(parentId)) {
    const parent = byId.get(parentId) as LabResource;
    x += parent.x;
    y += parent.y;
    seen.add(parent.id);
    parentId = parent.parentId;
  }
  return { x, y };
}

/** Pure scene layout (unit-tested); drawing is renderPngBlob below. */
export function buildPngScene(resources: LabResource[]): PngScene {
  const byId = new Map(resources.map((r) => [r.id, r]));
  const rank: Record<string, number> = { vnet: 0, subnet: 1, vm: 2, nsg: 2 };
  const nodes: PngNode[] = [...resources]
    .sort((a, b) => (rank[a.kind] ?? 3) - (rank[b.kind] ?? 3)
      || a.name.localeCompare(b.name) || a.id.localeCompare(b.id))
    .map((r) => {
      const pos = absolutePosition(r, byId);
      const size = SIZES[r.kind] ?? { width: 190, height: 76 };
      const icon = kindIcon(r.kind);
      return {
        id: r.id,
        kind: r.kind,
        label: r.name,
        sub: r.kind === 'nsg'
          ? `NSG · ${r.rules?.length ?? 0} custom rule(s)`
          : r.addressSpace ?? r.prefix ?? r.privateIp ?? '',
        productName: icon.productName,
        iconUrl: icon.url,
        x: pos.x,
        y: pos.y,
        width: size.width,
        height: size.height,
        group: r.kind === 'vnet' || r.kind === 'subnet',
      };
    });
  const nodeById = new Map(nodes.map((n) => [n.id, n]));
  const associations = resources
    .filter((r) => r.kind === 'subnet' && r.nsgId && nodeById.has(r.nsgId))
    .map((r) => ({
      from: nodeById.get(r.id) as PngNode,
      to: nodeById.get(r.nsgId as string) as PngNode,
    }));
  const minX = Math.min(0, ...nodes.map((n) => n.x));
  const minY = Math.min(0, ...nodes.map((n) => n.y));
  for (const n of nodes) { n.x -= minX; n.y -= minY; }
  const width = Math.max(320, ...nodes.map((n) => n.x + n.width)) + PAD * 2;
  const height = Math.max(200, ...nodes.map((n) => n.y + n.height)) + PAD * 2 + TITLE_H;
  for (const n of nodes) { n.x += PAD; n.y += PAD + TITLE_H; }
  return { nodes, associations, width, height };
}

/** Download filename: `<project-slug>.png`. */
export function pngFilename(projectName: string): string {
  const slug = projectName.trim().toLowerCase()
    .replace(/[^\w]+/g, '-').replace(/^-+|-+$/g, '') || 'azure-playground-design';
  return `${slug}.png`;
}

function loadIcon(url: string): Promise<HTMLImageElement | null> {
  return new Promise((resolve) => {
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = () => resolve(null); // glyph fallback, never block export
    img.src = url;
  });
}

function roundRect(
  ctx: CanvasRenderingContext2D, x: number, y: number, w: number, h: number, r: number,
) {
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
}

/** Render the scene to a PNG Blob at 2x for crisp text/icons. */
export async function renderPngBlob(
  projectName: string, resources: LabResource[],
): Promise<Blob> {
  const scene = buildPngScene(resources);
  const scale = 2;
  const canvas = document.createElement('canvas');
  canvas.width = scene.width * scale;
  canvas.height = scene.height * scale;
  const ctx = canvas.getContext('2d');
  if (!ctx) throw new Error('Canvas 2D is not available in this browser');
  ctx.scale(scale, scale);
  ctx.fillStyle = '#ffffff';
  ctx.fillRect(0, 0, scene.width, scene.height);
  ctx.fillStyle = '#17202a';
  ctx.font = '700 16px system-ui, sans-serif';
  ctx.fillText(projectName || 'Azure Playground design', PAD, PAD + 6);
  ctx.font = '11px system-ui, sans-serif';
  ctx.fillStyle = '#68737d';
  ctx.fillText('Azure Playground — independent lab, not endorsed by Microsoft', PAD, PAD + 24);

  const icons = new Map<string, HTMLImageElement | null>();
  await Promise.all(
    [...new Set(scene.nodes.map((n) => n.iconUrl).filter(Boolean) as string[])]
      .map(async (url) => icons.set(url, await loadIcon(url))),
  );

  for (const n of scene.nodes) {
    if (n.group) {
      ctx.fillStyle = 'rgba(11, 92, 173, 0.05)';
      ctx.strokeStyle = '#0b5cad';
      ctx.setLineDash([6, 4]);
      roundRect(ctx, n.x, n.y, n.width, n.height, 10);
      ctx.fill();
      ctx.stroke();
      ctx.setLineDash([]);
    } else {
      ctx.fillStyle = n.kind === 'nsg' ? '#faf3fd' : '#ffffff';
      ctx.strokeStyle = n.kind === 'nsg' ? '#7b1fa2' : '#0b5cad';
      ctx.lineWidth = 2;
      roundRect(ctx, n.x, n.y, n.width, n.height, 8);
      ctx.fill();
      ctx.stroke();
      ctx.lineWidth = 1;
    }
    const icon = n.iconUrl ? icons.get(n.iconUrl) : null;
    if (icon) {
      ctx.drawImage(icon, n.x + 10, n.y + 8, 24, 24);
    } else {
      ctx.fillStyle = '#68737d';
      ctx.font = '16px system-ui, sans-serif';
      ctx.fillText('◆', n.x + 12, n.y + 27);
    }
    ctx.fillStyle = '#17202a';
    ctx.font = '700 13px system-ui, sans-serif';
    ctx.fillText(n.label, n.x + 42, n.y + 20, n.width - 50);
    ctx.font = '11px system-ui, sans-serif';
    ctx.fillStyle = '#0b5cad';
    ctx.fillText(n.productName, n.x + 42, n.y + 36, n.width - 50);
    if (n.sub) {
      ctx.fillStyle = '#68737d';
      ctx.fillText(n.sub, n.x + 42, n.y + 52, n.width - 50);
    }
  }

  ctx.strokeStyle = '#7b1fa2';
  ctx.setLineDash([5, 4]);
  for (const { from, to } of scene.associations) {
    ctx.beginPath();
    ctx.moveTo(from.x + from.width / 2, from.y + from.height);
    ctx.lineTo(to.x + to.width / 2, to.y);
    ctx.stroke();
  }
  ctx.setLineDash([]);

  return new Promise((resolve, reject) => {
    canvas.toBlob(
      (blob) => (blob ? resolve(blob) : reject(new Error('PNG rendering failed'))),
      'image/png',
    );
  });
}
