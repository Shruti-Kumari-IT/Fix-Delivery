/**
 * Real-time 3D scenes (Three.js via react-three-fiber). Loaded lazily so the rest of the app stays light.
 * Every scene respects prefers-reduced-motion (renders a still frame) and is purely decorative.
 */
import { Edges, Float, MeshDistortMaterial, RoundedBox, Sparkles, Torus } from "@react-three/drei";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { useMemo, useRef } from "react";
import * as THREE from "three";

const BLUE = "#2f6bff";
const VIOLET = "#8b5cf6";
const reduce = typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

/** Camera follows the pointer slightly for a parallax 3D feel. */
function PointerRig({ strength = 0.6 }: { strength?: number }) {
  const { camera, pointer } = useThree();
  useFrame(() => {
    camera.position.x = THREE.MathUtils.lerp(camera.position.x, pointer.x * strength, 0.04);
    camera.position.y = THREE.MathUtils.lerp(camera.position.y, pointer.y * strength * 0.6, 0.04);
    camera.lookAt(0, 0, 0);
  });
  return null;
}

function Core({ scale = 1 }: { scale?: number }) {
  const shell = useRef<THREE.Mesh>(null);
  useFrame((_, dt) => {
    if (shell.current) { shell.current.rotation.y += dt * 0.25; shell.current.rotation.x += dt * 0.1; }
  });
  return (
    <group scale={scale}>
      <mesh>
        <icosahedronGeometry args={[1, 24]} />
        <MeshDistortMaterial color={BLUE} emissive={"#1d3fb8"} emissiveIntensity={0.55} roughness={0.15} metalness={0.6}
          distort={0.38} speed={reduce ? 0 : 2.2} />
      </mesh>
      <mesh ref={shell} scale={1.42}>
        <icosahedronGeometry args={[1, 1]} />
        <meshBasicMaterial color={"#8fb1ff"} wireframe transparent opacity={0.22} />
      </mesh>
    </group>
  );
}

/** Small glass "twin" containers orbiting the core. */
function OrbitingTwins({ count = 7, radius = 2.6 }) {
  const group = useRef<THREE.Group>(null);
  const items = useMemo(() => Array.from({ length: count }, (_, i) => ({
    angle: (i / count) * Math.PI * 2, y: Math.sin(i * 1.7) * 0.7, s: 0.22 + (i % 3) * 0.06, color: i % 2 ? VIOLET : BLUE,
  })), [count]);
  useFrame((_, dt) => { if (group.current) group.current.rotation.y += dt * 0.18; });
  return (
    <group ref={group} rotation={[0.35, 0, 0.12]}>
      {items.map((it, i) => (
        <Float key={i} speed={reduce ? 0 : 2} rotationIntensity={1.2} floatIntensity={0.6}>
          <RoundedBox args={[it.s * 2, it.s * 2, it.s * 2]} radius={0.06} position={[Math.cos(it.angle) * radius, it.y, Math.sin(it.angle) * radius]}>
            <meshPhysicalMaterial color={it.color} transmission={0.6} thickness={0.6} roughness={0.12} metalness={0.1}
              emissive={it.color} emissiveIntensity={0.35} transparent opacity={0.9} />
            <Edges color={"#c7d6ff"} />
          </RoundedBox>
        </Float>
      ))}
    </group>
  );
}

function Rings() {
  const a = useRef<THREE.Mesh>(null);
  const b = useRef<THREE.Mesh>(null);
  useFrame((_, dt) => {
    if (a.current) a.current.rotation.z += dt * 0.3;
    if (b.current) b.current.rotation.z -= dt * 0.22;
  });
  return (
    <>
      <Torus ref={a} args={[1.95, 0.012, 16, 160]} rotation={[Math.PI / 2.3, 0.2, 0]}>
        <meshBasicMaterial color={"#5b8cff"} transparent opacity={0.7} />
      </Torus>
      <Torus ref={b} args={[2.35, 0.008, 16, 160]} rotation={[Math.PI / 1.8, -0.4, 0]}>
        <meshBasicMaterial color={VIOLET} transparent opacity={0.55} />
      </Torus>
    </>
  );
}

function Lights() {
  return (
    <>
      <ambientLight intensity={0.35} />
      <pointLight position={[4, 3, 4]} intensity={60} color={"#8fb1ff"} />
      <pointLight position={[-4, -2, 2]} intensity={45} color={VIOLET} />
      <directionalLight position={[0, 5, 5]} intensity={0.8} />
    </>
  );
}

export function HeroScene() {
  return (
    <Canvas dpr={[1, 1.75]} camera={{ position: [0, 0, 7], fov: 45 }} frameloop={reduce ? "demand" : "always"}
      gl={{ antialias: true, alpha: true, powerPreference: "high-performance" }}>
      <Lights />
      <group position={[0.4, 1.05, 0]} scale={0.95}>
        <Float speed={reduce ? 0 : 1.2} floatIntensity={0.8} rotationIntensity={0.3}>
          <Core />
          <Rings />
        </Float>
        <OrbitingTwins />
      </group>
      <Sparkles count={90} scale={[10, 6, 6]} size={2.2} speed={reduce ? 0 : 0.35} color={"#8fb1ff"} opacity={0.7} />
      <PointerRig />
    </Canvas>
  );
}

export function CoreBadge() {
  return (
    <Canvas dpr={[1, 1.5]} camera={{ position: [0, 0, 6.5], fov: 40 }} frameloop={reduce ? "demand" : "always"} gl={{ alpha: true, antialias: true }}>
      <Lights />
      <Core scale={0.95} />
      <Rings />
      <OrbitingTwins count={5} radius={2.4} />
      <PointerRig strength={0.4} />
    </Canvas>
  );
}

/** Error Twin being assembled: layers drop into place, then a protective shield appears. */
function TwinStack() {
  const layers = [
    { y: -0.9, color: "#1e3a8a", label: "code" }, { y: -0.3, color: BLUE, label: "data" },
    { y: 0.3, color: "#6d28d9", label: "mocks" }, { y: 0.9, color: VIOLET, label: "guard" },
  ];
  const refs = useRef<(THREE.Mesh | null)[]>([]);
  const shield = useRef<THREE.Mesh>(null);
  const start = useRef<number | null>(null);
  const group = useRef<THREE.Group>(null);
  useFrame((state, dt) => {
    if (start.current === null) start.current = state.clock.elapsedTime;
    const t = reduce ? 10 : state.clock.elapsedTime - start.current;
    layers.forEach((l, i) => {
      const m = refs.current[i];
      if (!m) return;
      const p = THREE.MathUtils.clamp((t - i * 0.45) / 0.7, 0, 1);
      const ease = 1 - Math.pow(1 - p, 3);
      m.position.y = THREE.MathUtils.lerp(l.y + 4, l.y, ease);
      (m.material as THREE.MeshPhysicalMaterial).opacity = ease * 0.92;
    });
    if (shield.current) {
      const p = THREE.MathUtils.clamp((t - 2.1) / 0.8, 0, 1);
      shield.current.scale.setScalar(0.6 + p * 0.55);
      (shield.current.material as THREE.MeshBasicMaterial).opacity = p * 0.35;
      shield.current.rotation.y += dt * 0.4;
    }
    if (group.current && !reduce) group.current.rotation.y += dt * 0.35;
  });
  return (
    <group ref={group} rotation={[0.25, 0.6, 0]}>
      {layers.map((l, i) => (
        <RoundedBox key={l.label} ref={(r: THREE.Mesh | null) => { refs.current[i] = r; }} args={[2.2, 0.45, 2.2]} radius={0.08} position={[0, l.y + 4, 0]}>
          <meshPhysicalMaterial color={l.color} emissive={l.color} emissiveIntensity={0.45} transmission={0.35} roughness={0.2}
            metalness={0.3} transparent opacity={0} />
          <Edges color={"#c7d6ff"} />
        </RoundedBox>
      ))}
      <mesh ref={shield}>
        <icosahedronGeometry args={[2.1, 2]} />
        <meshBasicMaterial color={"#34d399"} wireframe transparent opacity={0} />
      </mesh>
    </group>
  );
}

export function TwinScene() {
  return (
    <Canvas dpr={[1, 1.5]} camera={{ position: [0, 0.6, 7], fov: 40 }} gl={{ alpha: true, antialias: true }}>
      <Lights />
      <TwinStack />
      <Sparkles count={40} scale={[6, 4, 4]} size={2} speed={reduce ? 0 : 0.4} color={"#a78bfa"} />
    </Canvas>
  );
}

export default HeroScene;
