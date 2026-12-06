"use client";

import { Canvas, useFrame } from "@react-three/fiber";
import { useRef } from "react";
import * as THREE from "three";

function FloatingCard({
  position,
  targetPosition,
  color,
  emissive,
  aligned,
  phase,
}: {
  position: [number, number, number];
  targetPosition: [number, number, number];
  color: string;
  emissive: string;
  aligned: boolean;
  phase: number;
}) {
  const meshRef = useRef<THREE.Mesh>(null);

  useFrame((state) => {
    const mesh = meshRef.current;
    if (!mesh) return;
    const t = state.clock.elapsedTime;
    const goalX = aligned ? targetPosition[0] : position[0] + Math.sin(t * 0.7 + phase) * 0.14;
    const goalY = aligned ? targetPosition[1] : position[1] + Math.cos(t * 0.9 + phase) * 0.12;
    const goalZ = aligned ? targetPosition[2] : position[2];

    mesh.position.x = THREE.MathUtils.lerp(mesh.position.x, goalX, 0.06);
    mesh.position.y = THREE.MathUtils.lerp(mesh.position.y, goalY, 0.06);
    mesh.position.z = THREE.MathUtils.lerp(mesh.position.z, goalZ, 0.06);

    const rotX = aligned ? 0 : Math.sin(t * 0.5 + phase) * 0.12;
    const rotY = aligned ? -0.14 : Math.cos(t * 0.4 + phase) * 0.18;
    mesh.rotation.x = THREE.MathUtils.lerp(mesh.rotation.x, rotX, 0.06);
    mesh.rotation.y = THREE.MathUtils.lerp(mesh.rotation.y, rotY, 0.06);
  });

  return (
    <mesh ref={meshRef} position={position}>
      <boxGeometry args={[1.55, 0.58, 0.08]} />
      <meshPhysicalMaterial
        color={color}
        emissive={emissive}
        emissiveIntensity={0.22}
        roughness={0.22}
        metalness={0.08}
        transparent
        opacity={0.9}
      />
    </mesh>
  );
}

function Scene({ aligned }: { aligned: boolean }) {
  const groupRef = useRef<THREE.Group>(null);

  useFrame((state) => {
    const group = groupRef.current;
    if (!group) return;
    group.rotation.y = THREE.MathUtils.lerp(
      group.rotation.y,
      state.pointer.x * 0.18,
      0.05,
    );
    group.rotation.x = THREE.MathUtils.lerp(
      group.rotation.x,
      -state.pointer.y * 0.1,
      0.05,
    );
  });

  return (
    <>
      <ambientLight intensity={0.9} />
      <directionalLight position={[4, 6, 5]} intensity={1.1} />
      <pointLight position={[-3, -2, 3]} intensity={0.6} color="#86efac" />

      <group ref={groupRef}>
        {/* Left: unstructured messy source fragments */}
        <FloatingCard
          position={[-1.45, 0.85, -0.2]}
          targetPosition={[-1.2, 0.8, 0]}
          color="#e2e8f0"
          emissive="#94a3b8"
          aligned={aligned}
          phase={0.2}
        />
        <FloatingCard
          position={[-1.6, 0.0, 0.15]}
          targetPosition={[-1.2, 0.0, 0]}
          color="#fef3c7"
          emissive="#f59e0b"
          aligned={aligned}
          phase={1.4}
        />
        <FloatingCard
          position={[-1.35, -0.85, -0.1]}
          targetPosition={[-1.2, -0.8, 0]}
          color="#e2e8f0"
          emissive="#64748b"
          aligned={aligned}
          phase={2.6}
        />

        {/* Right: structured requirement cards */}
        <FloatingCard
          position={[1.35, 0.9, 0.1]}
          targetPosition={[1.15, 0.8, 0.15]}
          color="#dcfce7"
          emissive="#22c55e"
          aligned={aligned}
          phase={0.8}
        />
        <FloatingCard
          position={[1.5, 0.0, -0.15]}
          targetPosition={[1.15, 0.0, 0.15]}
          color="#fef3c7"
          emissive="#d97706"
          aligned={aligned}
          phase={2.0}
        />
        <FloatingCard
          position={[1.3, -0.9, 0.05]}
          targetPosition={[1.15, -0.8, 0.15]}
          color="#fee2e2"
          emissive="#ef4444"
          aligned={aligned}
          phase={3.1}
        />
      </group>
    </>
  );
}

export default function Hero3DCanvas({ aligned }: { aligned: boolean }) {
  return (
    <Canvas
      dpr={[1, 1.5]}
      camera={{ position: [0, 0, 4.4], fov: 42 }}
      gl={{ antialias: true, alpha: true, powerPreference: "low-power" }}
    >
      <Scene aligned={aligned} />
    </Canvas>
  );
}
