/**
 * The scene's objects, ported from src/viewer/viewer.js: the aircraft's parts, the CG marker, the ground grids, the
 * scale bar and the replay trail, plus `disposeTree`, which frees everything under an object. Drawing only (N4).
 */
import {
  Box3, BoxGeometry, BufferAttribute, BufferGeometry, DoubleSide, GridHelper, Group, Light, Line, LineBasicMaterial,
  Material, Mesh, MeshBasicMaterial, MeshStandardMaterial, type Object3D, Sphere, SphereGeometry, Texture, Vector3,
} from "three";
import { cadToBody } from "./frames";
import type { SceneData, ScenePart } from "./sceneTypes";

/** Colours from the page's `--viewer-*` tokens (light or dark), as CSS colour strings. */
export interface SceneColors {
  background: string;
  gridFine: string;
  gridCoarse: string;
  skin: string;
  structure: string;
  trail: string;
  cg: string;
  /** At least 3:1 against `background` (a graphical object, WCAG 1.4.11). */
  scaleBar: string;
}

/** Component colours, in part order (viewer.js's palette). */
export const COMPONENT_PALETTE: readonly string[] = [
  "#e6194b", "#3cb44b", "#4363d8", "#f58231", "#911eb4", "#42d4f4", "#f032e6", "#bfef45",
  "#469990", "#9a6324", "#800000", "#808000", "#000075", "#fabed4", "#ffd8b1", "#aaffc3",
];
/** Build-kit structure colours by part name; any other structure part takes the theme's structure colour. */
export const KIT_STRUCTURE_COLORS: Readonly<Record<string, string>> = Object.freeze({
  "structure (ply)": "#c9a66b",
  "structure (carbon)": "#2e3238",
  "structure (foam)": "#e8e4d8",
});
// Body axes: x forward red, y right green, z down blue.
const AXIS_COLORS: readonly [string, string, string] = ["#e53935", "#43a047", "#1e88e5"];
const CG_SPHERE_FRACTION = 0.025; // CG sphere radius as a fraction of the aircraft's bounding radius
const CG_AXIS_FRACTION = 0.3;     // CG axis length as a fraction of the bounding radius
const CG_SPHERE_WIDTH_SEGMENTS = 16;
const CG_SPHERE_HEIGHT_SEGMENTS = 12;
const ON_TOP_RENDER_ORDER = 10;
const MIN_RADIUS_M = 0.1;
export const GROUND_CLEARANCE_M = 0.01;
const FINE_GRID_M = 40;           // 1 m cells around the start point
const COARSE_GRID_M = 4000;       // 10 m cells out to the flight path
const COARSE_GRID_CELL_M = 10;
const SCALE_BAR_LENGTH_M = 1;
const SCALE_BAR_HEIGHT_M = 0.01;
const SCALE_BAR_DEPTH_M = 0.04;
const PART_METALNESS = 0.1;
const PART_ROUGHNESS = 0.7;

/** Which theme colour repaints a part on `setColors`; null for fixed palette colours. */
type ThemedColor = "skin" | "structure" | null;

export interface PartEntry {
  part: ScenePart;
  mesh: Mesh<BufferGeometry, MeshStandardMaterial>;
  themed: ThemedColor;
}

export interface Aircraft {
  group: Group;
  entries: PartEntry[];
  /** Bounding radius in metres (at least MIN_RADIUS_M). */
  radius: number;
  /** The farthest point from the CG, which the camera looks at, in metres (at least MIN_RADIUS_M). */
  reach: number;
  /** Body z of the lowest point (body z is down), for resting the aircraft on the grid. */
  lowestBodyZ: number;
}

function partGeometry(part: ScenePart, cg: readonly number[]): BufferGeometry {
  const geometry = new BufferGeometry();
  geometry.setAttribute("position", new BufferAttribute(cadToBody(part.positions, cg), 3));
  geometry.setIndex(new BufferAttribute(part.indices, 1));
  geometry.computeVertexNormals();
  return geometry;
}

function partColor(part: ScenePart, componentIndex: number, colors: SceneColors): { color: string; themed: ThemedColor } {
  if (part.group === "skin") return { color: colors.skin, themed: "skin" };
  if (part.group === "structure") {
    const kit = Object.hasOwn(KIT_STRUCTURE_COLORS, part.name) ? KIT_STRUCTURE_COLORS[part.name] : undefined;
    return kit === undefined ? { color: colors.structure, themed: "structure" } : { color: kit, themed: null };
  }
  return { color: COMPONENT_PALETTE[componentIndex % COMPONENT_PALETTE.length] ?? colors.structure, themed: null };
}

/** Each part's colour, in part order: components take the palette in turn. The X-ray legend shows the same swatches. */
export function partColors(
  parts: readonly ScenePart[], colors: SceneColors,
): { part: ScenePart; color: string; themed: ThemedColor }[] {
  let componentIndex = 0;
  return parts.map((part) => {
    const painted = partColor(part, componentIndex, colors);
    if (part.group === "component") componentIndex += 1;
    return { part, ...painted };
  });
}

/** One mesh per part, in body coordinates about the CG, each with its own material (X-ray changes the skin's). */
export function buildAircraft(data: SceneData, colors: SceneColors): Aircraft {
  const group = new Group();
  group.name = "aircraft";
  const entries = partColors(data.parts, colors).map(({ part, color, themed }): PartEntry => {
    const material = new MeshStandardMaterial({
      color, side: DoubleSide, metalness: PART_METALNESS, roughness: PART_ROUGHNESS,
    });
    const mesh = new Mesh(partGeometry(part, data.cg_m), material);
    mesh.name = part.name;
    mesh.userData.part = part;
    group.add(mesh);
    return { part, mesh, themed };
  });
  const box = new Box3().setFromObject(group);
  if (box.isEmpty()) box.setFromCenterAndSize(new Vector3(), new Vector3(1, 1, 1));
  const radius = Math.max(box.getBoundingSphere(new Sphere()).radius, MIN_RADIUS_M);
  return { group, entries, radius, reach: Math.max(reachOf(entries), MIN_RADIUS_M), lowestBodyZ: box.max.z };
}

/** The distance from the CG, the origin of body coordinates, to the farthest vertex of the parts. */
function reachOf(entries: readonly PartEntry[]): number {
  return Math.sqrt(entries.reduce((farthest, { mesh }) => {
    const { array } = mesh.geometry.getAttribute("position");
    let squared = farthest;
    for (let i = 0; i < array.length; i += 3) {
      squared = Math.max(squared, array[i]! ** 2 + array[i + 1]! ** 2 + array[i + 2]! ** 2);
    }
    return squared;
  }, 0));
}

/** Repaints the parts that take a theme colour. */
export function repaintParts(entries: readonly PartEntry[], colors: SceneColors): void {
  for (const { mesh, themed } of entries) {
    if (themed !== null) mesh.material.color.set(colors[themed]);
  }
}

function axisLine(direction: Vector3, length: number, color: string): Line {
  const geometry = new BufferGeometry().setFromPoints([new Vector3(), direction.clone().multiplyScalar(length)]);
  return new Line(geometry, new LineBasicMaterial({ color, depthTest: false }));
}

export interface CgMarker {
  marker: Group;
  sphereMaterial: MeshBasicMaterial;
}

/** CG sphere and body axes, drawn on top of the skin; hidden until X-ray. */
export function buildCgMarker(radius: number, colors: SceneColors): CgMarker {
  const marker = new Group();
  marker.name = "cg-marker";
  const sphereMaterial = new MeshBasicMaterial({ color: colors.cg, depthTest: false });
  const sphereGeometry = new SphereGeometry(radius * CG_SPHERE_FRACTION, CG_SPHERE_WIDTH_SEGMENTS,
    CG_SPHERE_HEIGHT_SEGMENTS);
  const length = radius * CG_AXIS_FRACTION;
  const [xColor, yColor, zColor] = AXIS_COLORS;
  marker.add(new Mesh(sphereGeometry, sphereMaterial), axisLine(new Vector3(1, 0, 0), length, xColor),
    axisLine(new Vector3(0, 1, 0), length, yColor), axisLine(new Vector3(0, 0, 1), length, zColor));
  marker.traverse((object) => { object.renderOrder = ON_TOP_RENDER_ORDER; });
  marker.visible = false;
  return { marker, sphereMaterial };
}

/** Replaces the ground's grids with ones in the given colours, freeing the old ones. */
export function paintGround(ground: Group, colors: SceneColors): void {
  for (const child of ground.children.slice()) {
    disposeTree(child);
    ground.remove(child);
  }
  const coarse = new GridHelper(COARSE_GRID_M, COARSE_GRID_M / COARSE_GRID_CELL_M, colors.gridCoarse,
    colors.gridCoarse);
  const fine = new GridHelper(FINE_GRID_M, FINE_GRID_M, colors.gridFine, colors.gridFine);
  fine.position.y = GROUND_CLEARANCE_M / 2; // above the coarse grid so the two never z-fight
  ground.add(coarse, fine);
}

export function buildGround(colors: SceneColors): Group {
  const ground = new Group();
  ground.name = "ground";
  paintGround(ground, colors);
  return ground;
}

/** A 1 m bar lying on the ground along scene X (east), `offsetM` south of the start point. */
export function buildScaleBar(offsetM: number, colors: SceneColors): Mesh<BoxGeometry, MeshBasicMaterial> {
  const geometry = new BoxGeometry(SCALE_BAR_LENGTH_M, SCALE_BAR_HEIGHT_M, SCALE_BAR_DEPTH_M);
  const bar = new Mesh(geometry, new MeshBasicMaterial({ color: colors.scaleBar }));
  bar.name = "scale-bar";
  bar.position.set(SCALE_BAR_LENGTH_M / 2, GROUND_CLEARANCE_M, offsetM);
  return bar;
}

/** The flight path through every sample's position; the engine reveals it up to the current sample. */
export function buildTrail(positions: readonly Vector3[], colors: SceneColors): Line<BufferGeometry, LineBasicMaterial> {
  const geometry = new BufferGeometry().setFromPoints(positions.slice());
  geometry.setDrawRange(0, 1);
  const trail = new Line(geometry, new LineBasicMaterial({ color: colors.trail }));
  trail.name = "replay-trail";
  return trail;
}

function disposeMaterial(material: Material): void {
  for (const value of Object.values(material)) {
    if (value instanceof Texture) value.dispose();
  }
  material.dispose();
}

/** Frees every geometry, material, texture and light under `root` (three frees none of them on its own). */
export function disposeTree(root: Object3D): void {
  root.traverse((object) => {
    if ("geometry" in object && object.geometry instanceof BufferGeometry) object.geometry.dispose();
    if ("material" in object) {
      const materials: unknown[] = Array.isArray(object.material) ? object.material : [object.material];
      for (const item of materials) if (item instanceof Material) disposeMaterial(item);
    }
    if (object instanceof Light) object.dispose();
  });
}
