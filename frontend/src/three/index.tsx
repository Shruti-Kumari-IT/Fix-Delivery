import { Component, lazy, Suspense, type ReactNode } from "react";

/** Lazy wrappers so Three.js is only downloaded where a 3D scene is shown. */
const LazyHero = lazy(() => import("./Scenes").then((m) => ({ default: m.HeroScene })));
const LazyCore = lazy(() => import("./Scenes").then((m) => ({ default: m.CoreBadge })));
const LazyTwin = lazy(() => import("./Scenes").then((m) => ({ default: m.TwinScene })));

export function webglAvailable(): boolean {
  try {
    const c = document.createElement("canvas");
    return !!(window.WebGLRenderingContext && (c.getContext("webgl2") || c.getContext("webgl")));
  } catch {
    return false;
  }
}

class Boundary extends Component<{ children: ReactNode; fallback: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  render() { return this.state.failed ? this.props.fallback : this.props.children; }
}

function Safe({ children, fallback = null }: { children: ReactNode; fallback?: ReactNode }) {
  if (typeof window === "undefined" || !webglAvailable()) return <>{fallback}</>;
  return <Boundary fallback={fallback}><Suspense fallback={fallback}>{children}</Suspense></Boundary>;
}

export const Hero3D = ({ fallback }: { fallback?: ReactNode }) => <Safe fallback={fallback}><LazyHero /></Safe>;
export const Core3D = ({ fallback }: { fallback?: ReactNode }) => <Safe fallback={fallback}><LazyCore /></Safe>;
export const Twin3D = ({ fallback }: { fallback?: ReactNode }) => <Safe fallback={fallback}><LazyTwin /></Safe>;
