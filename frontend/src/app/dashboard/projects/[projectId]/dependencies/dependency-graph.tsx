"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  ReactFlow,
  Background,
  Controls,
  MiniMap,
  useNodesState,
  useEdgesState,
  type Node,
  type Edge,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";

import type { Dependency } from "@/lib/dependencies";
import type { Requirement } from "@/lib/analysis";

interface Props {
  requirements: Requirement[];
  dependencies: Dependency[];
}

function detectCycles(deps: Dependency[]): Set<string> {
  const adj = new Map<string, string[]>();
  for (const d of deps) {
    if (!adj.has(d.source_requirement_id)) adj.set(d.source_requirement_id, []);
    adj.get(d.source_requirement_id)!.push(d.target_requirement_id);
  }
  const GRAY = 1, BLACK = 2;
  const color = new Map<string, number>();
  const inCycle = new Set<string>();
  function dfs(u: string, stack: string[]) {
    color.set(u, GRAY);
    stack.push(u);
    for (const v of adj.get(u) ?? []) {
      if (!color.has(v)) dfs(v, stack);
      else if (color.get(v) === GRAY) {
        // cycle found
        const idx = stack.indexOf(v);
        for (let i = idx; i < stack.length; i++) inCycle.add(stack[i]);
      }
    }
    stack.pop();
    color.set(u, BLACK);
  }
  for (const n of adj.keys()) {
    if (!color.has(n)) dfs(n, []);
  }
  return inCycle;
}

export default function DependencyGraph({ requirements, dependencies }: Props) {
  const reqById = useMemo(() => new Map(requirements.map((r) => [r.id, r])), [requirements]);
  const cycles = useMemo(() => detectCycles(dependencies), [dependencies]);

  const [selected, setSelected] = useState<string | null>(null);
  const [mobile] = useState(() => (typeof window !== "undefined" ? window.innerWidth < 640 : false));

  const upstream = useMemo(() => {
    if (!selected) return new Set<string>();
    const set = new Set<string>();
    const queue = [selected];
    while (queue.length) {
      const u = queue.shift()!;
      for (const d of dependencies) {
        if (d.target_requirement_id === u && !set.has(d.source_requirement_id)) {
          set.add(d.source_requirement_id);
          queue.push(d.source_requirement_id);
        }
      }
    }
    set.delete(selected);
    return set;
  }, [selected, dependencies]);

  const downstream = useMemo(() => {
    if (!selected) return new Set<string>();
    const set = new Set<string>();
    const queue = [selected];
    while (queue.length) {
      const u = queue.shift()!;
      for (const d of dependencies) {
        if (d.source_requirement_id === u && !set.has(d.target_requirement_id)) {
          set.add(d.target_requirement_id);
          queue.push(d.target_requirement_id);
        }
      }
    }
    set.delete(selected);
    return set;
  }, [selected, dependencies]);

  const initialNodes: Node[] = useMemo(
    () =>
      requirements.map((r, i) => {
        const isSel = r.id === selected;
        const isUp = upstream.has(r.id);
        const isDown = downstream.has(r.id);
        const isCycle = cycles.has(r.id);
        return {
          id: r.id,
          position: { x: (i % 4) * 260, y: Math.floor(i / 4) * 120 },
          data: { label: r.statement.slice(0, 60) },
          style: {
            background: isCycle ? "#fecaca" : isSel ? "#bfdbfe" : isUp ? "#fef3c7" : isDown ? "#ddd6fe" : r.status === "confirmed" ? "#dcfce7" : r.status === "unclear" ? "#fef9c3" : "#e5e7eb",
            border: isCycle ? "2px solid #ef4444" : "1px solid #9ca3af",
            borderRadius: 8,
            padding: 6,
            fontSize: 11,
            width: 220,
          },
        };
      }),
    [requirements, selected, upstream, downstream, cycles],
  );

  const initialEdges: Edge[] = useMemo(
    () =>
      dependencies.map((d) => {
        const inPath = selected && (d.source_requirement_id === selected || d.target_requirement_id === selected || (upstream.has(d.source_requirement_id) && downstream.has(d.target_requirement_id)));
        return {
          id: d.id,
          source: d.source_requirement_id,
          target: d.target_requirement_id,
          label: d.dependency_type,
          animated: d.status === "suggested",
          style: { stroke: cycles.has(d.source_requirement_id) && cycles.has(d.target_requirement_id) ? "#ef4444" : inPath ? "#f59e0b" : d.status === "rejected" ? "#ef4444" : "#6366f1", strokeWidth: inPath ? 3 : 1 },
        };
      }),
    [dependencies, selected, upstream, downstream, cycles],
  );

  const [nodes, setNodes, onNodesChange] = useNodesState(initialNodes);
  const [edges, setEdges, onEdgesChange] = useEdgesState(initialEdges);

  useEffect(() => {
    setNodes(initialNodes);
    setEdges(initialEdges);
  }, [initialNodes, initialEdges, setNodes, setEdges]);

  const onNodeClick = useCallback((_e: unknown, node: Node) => {
    setSelected((prev) => (prev === node.id ? null : node.id));
  }, []);

  const onInit = useCallback((instance: { fitView: () => void }) => {
    instance.fitView();
  }, []);

  if (requirements.length === 0) {
    return <p className="text-sm text-muted-foreground">No requirements to graph.</p>;
  }

  if (mobile) {
    return (
      <div className="space-y-2">
        <p className="text-xs text-muted-foreground">Mobile view: dependency list</p>
        <ul className="space-y-1 text-sm">
          {dependencies.map((d) => (
            <li key={d.id} className="rounded border p-2">
              {reqById.get(d.source_requirement_id)?.statement?.slice(0, 40) ?? d.source_requirement_id} →{" "}
              {reqById.get(d.target_requirement_id)?.statement?.slice(0, 40) ?? d.target_requirement_id} ({d.dependency_type})
            </li>
          ))}
        </ul>
      </div>
    );
  }

  const impacted = selected ? [...upstream, ...downstream] : [];

  return (
    <div className="space-y-2">
      <div style={{ height: 500, width: "100%" }} className="rounded-lg border border-border">
        <ReactFlow
          nodes={nodes}
          edges={edges}
          onNodesChange={onNodesChange}
          onEdgesChange={onEdgesChange}
          onNodeClick={onNodeClick}
          onInit={onInit}
          fitView
        >
          <Background />
          <Controls />
          <MiniMap />
        </ReactFlow>
      </div>
      {selected ? (
        <div className="rounded border p-2 text-xs space-y-1">
          <p className="font-semibold">Selected: {reqById.get(selected)?.statement}</p>
          <p>Upstream: {upstream.size} · Downstream: {downstream.size} · Cycle: {cycles.has(selected) ? "yes" : "no"}</p>
          {impacted.length > 0 ? (
            <ul className="list-disc pl-5">
              {impacted.map((id) => (
                <li key={id}>{reqById.get(id)?.statement?.slice(0, 80)}</li>
              ))}
            </ul>
          ) : null}
          <ButtonSmall onClick={() => setSelected(null)}>Clear</ButtonSmall>
        </div>
      ) : null}
    </div>
  );
}

function ButtonSmall({ onClick, children }: { onClick: () => void; children: React.ReactNode }) {
  return (
    <button onClick={onClick} className="rounded border px-2 py-0.5 text-xs hover:bg-accent">
      {children}
    </button>
  );
}
