import type { Graph, GraphNode } from "./api";

export const COLUMN = { claim: 0, passage: 1, version: 2 } as const;
export const NODE = { width: 290, height: 92, gapX: 90, gapY: 16 };
export interface Placed extends GraphNode { x: number; y: number }

/** Three columns: claims, passages, document versions. Each column is ordered by
 *  the average position of its neighbours to the left, which keeps links short. */
export function layout(graph: Graph): { nodes: Placed[]; width: number; height: number } {
  const order = new Map<string, number>();
  const columns = (["claim", "passage", "version"] as const).map((type) => {
    const items = graph.nodes.filter((n) => n.type === type);
    const rank = (n: GraphNode, i: number) => {
      const near = graph.edges.filter((e) => e.to === n.id).map((e) => order.get(e.from) ?? 0);
      return near.length ? near.reduce((a, b) => a + b, 0) / near.length : i;
    };
    const ranked = items.map((n, i) => ({ n, r: rank(n, i) })).sort((a, b) => a.r - b.r).map(({ n }) => n);
    ranked.forEach((n, i) => order.set(n.id, i));
    return ranked;
  });
  const step = NODE.height + NODE.gapY;
  const height = Math.max(1, ...columns.map((c) => c.length)) * step - NODE.gapY;
  const nodes = columns.flatMap((column, c) => {
    const top = (height - (column.length * step - NODE.gapY)) / 2;
    return column.map((n, i) => ({ ...n, x: c * (NODE.width + NODE.gapX), y: top + i * step }));
  });
  return { nodes, width: 3 * NODE.width + 2 * NODE.gapX, height };
}

export function neighbours(graph: Graph, id: string): Set<string> {
  const seen = new Set([id]);
  const walk = (from: "from" | "to", to: "from" | "to") => {
    let frontier = [id];
    while (frontier.length) {
      frontier = graph.edges.filter((e) => frontier.includes(e[from])).map((e) => e[to]).filter((x) => !seen.has(x));
      frontier.forEach((x) => seen.add(x));
    }
  };
  walk("from", "to");
  walk("to", "from");
  return seen;
}
