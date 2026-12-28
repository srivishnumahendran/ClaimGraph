import { expect, test } from "vitest";
import type { Graph } from "./api";
import { layout, neighbours, NODE } from "./graphLayout";

const node = (id: string, type: "claim" | "passage" | "version") => ({ id, type, label: id });
const g: Graph = {
  nodes: [node("c1", "claim"), node("c2", "claim"), node("p2", "passage"), node("p1", "passage"), node("v", "version")],
  edges: [
    { from: "c1", to: "p1", relation: "supports" }, { from: "c2", to: "p2", relation: "conflicts" },
    { from: "p1", to: "v", relation: "from" }, { from: "p2", to: "v", relation: "from" },
  ],
};

test("places nodes in columns without overlap and beside their claims", () => {
  const { nodes, height } = layout(g);
  const at = Object.fromEntries(nodes.map((n) => [n.id, n]));
  expect(at.p1!.y).toBeLessThan(at.p2!.y);
  expect(at.c1!.x).toBeLessThan(at.p1!.x);
  for (const a of nodes) for (const b of nodes)
    if (a !== b && a.x === b.x) expect(Math.abs(a.y - b.y)).toBeGreaterThanOrEqual(NODE.height);
  expect(Math.max(...nodes.map((n) => n.y + NODE.height))).toBeLessThanOrEqual(height);
});

test("handles an empty graph", () => expect(layout({ nodes: [], edges: [] }).nodes).toEqual([]));

test("highlights only what a claim is connected to", () => {
  expect([...neighbours(g, "c1")].sort()).toEqual(["c1", "p1", "v"]);
  expect(neighbours(g, "v").size).toBe(5);
});
