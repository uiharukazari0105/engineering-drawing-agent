<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { TransformControls } from "three/addons/controls/TransformControls.js";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import {
  Box,
  Circle,
  Maximize2,
  Orbit,
  Ruler,
  X,
} from "@lucide/vue";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import type { GeometryModel, GeometryPartKind } from "@/types/api";

const props = defineProps<{
  geometry: GeometryModel | null;
  highlight: string[];
  kind?: GeometryPartKind | null;
  editingDisabled?: boolean;
  reviewOnly?: boolean;
}>();

const emit = defineEmits<{
  featureResize: [
    payload: {
      operation: string;
      parameters: Record<string, number>;
      featureId?: string | null;
    },
  ];
  faceFeature: [
    payload: {
      operation: string;
      parameters: Record<string, number>;
    },
  ];
}>();

const PART_COLOR = 0x6c8491;
const EDGE_COLOR = 0x44565f;
const HOLE_COLOR = 0x344147;
const HOLE_RIM_COLOR = 0x172126;
const FLAG_COLOR = 0xa65e58;
const MAX_DIM_FALLBACK = 120;
const PART_KIND_LABEL = {
  plate: "板件",
  flange: "法兰",
  bracket: "L 型支架",
  shaft: "阶梯轴",
  construction: "参数化实体",
} as const;

interface SceneContext {
  renderer: THREE.WebGLRenderer;
  scene: THREE.Scene;
  camera: THREE.PerspectiveCamera;
  controls: OrbitControls;
  axes: THREE.AxesHelper;
  modelGroup: THREE.Group | null;
  plateMaterial: THREE.MeshStandardMaterial | null;
  dimensionObjects: THREE.Object3D[];
  holeMaterials: Record<string, THREE.MeshStandardMaterial>;
  flagged: THREE.Object3D[];
  maxDimension: number;
  selectionMarker: THREE.Mesh | null;
  transformControls: TransformControls;
  gizmoProxy: THREE.Mesh;
  viewCubeScene: THREE.Scene;
  viewCubeCamera: THREE.OrthographicCamera;
  viewCubeMesh: THREE.Mesh;
}

interface SelectedFace {
  axis: 0 | 1 | 2;
  direction: -1 | 1;
  point: [number, number, number];
  normal: [number, number, number];
  worldNormal: [number, number, number];
  operation: string | null;
  parameters: Record<string, number> | null;
}

type FeatureDetail = NonNullable<GeometryModel["feature_details"]>[number];

const host = ref<HTMLDivElement | null>(null);
const viewCubeHost = ref<HTMLDivElement | null>(null);
const autoRotate = ref(false);
const wireframe = ref(false);
const dimensions = ref(true);
const selectedFace = ref<SelectedFace | null>(null);
const selectedFeatureId = ref<string | null>(null);
const gizmoVisible = ref(false);
const modelLoading = ref(false);
const modelError = ref<string | null>(null);
let context: SceneContext | null = null;
let animationFrame = 0;
let resizeObserver: ResizeObserver | null = null;
let modelLoadSequence = 0;
let pointerStart: { x: number; y: number } | null = null;
let gizmoDragStart: THREE.Vector3 | null = null;
let gizmoStartHeight = 0;
let gizmoFeature: FeatureDetail | null = null;

const partKind = computed<GeometryPartKind>(
  () => props.geometry?.part_kind ?? props.kind ?? "plate",
);
const ariaLabel = computed(() => {
  if (!props.geometry) return "三维模型预览";
  const kind = PART_KIND_LABEL[partKind.value];
  const holes = props.geometry.hole_count
    ? `，${props.geometry.hole_count} 个孔`
    : "";
  return `三维模型：${kind}，${props.geometry.bbox.length}×${props.geometry.bbox.width}×${props.geometry.bbox.height}${holes}`;
});

const resizableOperationLabel: Record<string, string> = {
  base_box: "长方体高度",
  base_cylinder: "圆柱高度",
  base_cone: "圆锥高度",
  base_loft: "放样高度",
  extrude_boss: "凸台高度",
  loft_boss: "放样高度",
  revolve_boss: "回转体高度",
};

const resizableFeature = computed(() => {
  const operations = props.geometry?.feature_details ?? [];
  const selected = selectedFeatureId.value;
  return (
    operations.find(
      (feature) =>
        feature.id === selected &&
        feature.operation in resizableOperationLabel &&
        typeof feature.parameters.height === "number",
    ) ??
    [...operations]
      .reverse()
      .find(
      (feature) =>
        feature.operation in resizableOperationLabel &&
        typeof feature.parameters.height === "number",
      ) ??
    null
  );
});

const emptyMessage = computed(() =>
  props.kind === "construction"
    ? "从基础体工具栏创建长方体、圆柱、球体或放样体"
    : "解析图纸后在此生成参数化模型",
);

function resolveCurrentTop() {
  const geometry = props.geometry;
  if (!geometry) return 0;
  let top =
    partKind.value === "shaft"
      ? (geometry.segment_lengths ?? []).reduce((sum, item) => sum + item, 0)
      : partKind.value === "plate"
        ? geometry.bbox.height / 2
        : partKind.value === "construction"
          ? 0
          : geometry.bbox.height;
  for (const feature of geometry.feature_details ?? []) {
    const parameters = feature.parameters;
    if (feature.operation.startsWith("base_")) {
      top = Math.max(
        top,
        (parameters.z_offset ?? 0) +
          (parameters.height ?? parameters.diameter ?? parameters.outer_diameter ?? 0),
      );
    } else if (
      feature.operation === "extrude_boss" ||
      feature.operation === "loft_boss" ||
      feature.operation === "revolve_boss"
    ) {
      top += (parameters.height ?? 0) - 0.2;
    }
  }
  return top;
}

function axisLabel(face: SelectedFace) {
  return `${["X", "Y", "Z"][face.axis]}${face.direction > 0 ? "+" : "-"}`;
}

function clearFaceSelection() {
  selectedFace.value = null;
  selectedFeatureId.value = null;
  if (context?.selectionMarker) {
    context.scene.remove(context.selectionMarker);
    disposeObject(context.selectionMarker);
    context.selectionMarker = null;
  }
  if (context?.transformControls) {
    context.transformControls.detach();
    context.transformControls.visible = false;
  }
  gizmoVisible.value = false;
}

function startGizmoDrag() {
  const feature = resizableFeature.value;
  if (!feature || props.editingDisabled || !context) return;
  gizmoFeature = feature;
  gizmoStartHeight = feature.parameters.height ?? 0;
  gizmoDragStart = context.gizmoProxy.position.clone();
}

function finishGizmoDrag() {
  if (
    !context ||
    !gizmoFeature ||
    !gizmoDragStart ||
    !selectedFace.value ||
    props.editingDisabled
  ) {
    gizmoFeature = null;
    gizmoDragStart = null;
    return;
  }
  const delta = context.gizmoProxy.position.clone().sub(gizmoDragStart);
  const normal = new THREE.Vector3(...selectedFace.value.worldNormal);
  const projected = delta.dot(normal);
  const height = Math.max(
    0.5,
    Math.round((gizmoStartHeight + projected) * 10) / 10,
  );
  context.gizmoProxy.position.copy(gizmoDragStart);
  const feature = gizmoFeature;
  gizmoFeature = null;
  gizmoDragStart = null;
  if (Math.abs(height - gizmoStartHeight) > 0.05) {
    emit("featureResize", {
      operation: feature.operation,
      parameters: { ...feature.parameters, height },
      featureId: feature.id ?? null,
    });
  }
}

function faceOffsets(face: SelectedFace) {
  const geometry = props.geometry;
  if (!geometry) return { x: 0, y: 0, z: 0 };
  const kind = partKind.value;
  const centerX = kind === "bracket" ? geometry.bbox.length / 2 : 0;
  const centerY = kind === "bracket" ? geometry.bbox.width / 2 : 0;
  const zMin = kind === "plate" ? -geometry.bbox.height / 2 : 0;
  const currentTop = resolveCurrentTop();
  return {
    x: face.point[0] - centerX,
    y: face.point[1] - centerY,
    z: face.point[2] - (zMin + currentTop) / 2,
  };
}

function applyHoleOnFace() {
  const face = selectedFace.value;
  if (!face) return;
  const offsets = faceOffsets(face);
  emit("faceFeature", {
    operation: "center_hole",
    parameters: {
      diameter: 10,
      axis: 3,
      normal_x: Math.round(face.normal[0] * 1000) / 1000,
      normal_y: Math.round(face.normal[1] * 1000) / 1000,
      normal_z: Math.round(face.normal[2] * 1000) / 1000,
      x_offset: Math.round(offsets.x * 10) / 10,
      y_offset: Math.round(offsets.y * 10) / 10,
      z_offset: Math.round(offsets.z * 10) / 10,
    },
  });
}

function applyBossOnFace() {
  const face = selectedFace.value;
  if (!face || face.axis !== 2 || face.direction < 0) return;
  const offsets = faceOffsets(face);
  emit("faceFeature", {
    operation: "extrude_boss",
    parameters: {
      width: 24,
      depth: 18,
      height: 12,
      x_offset: Math.round(offsets.x * 10) / 10,
      y_offset: Math.round(offsets.y * 10) / 10,
    },
  });
}

function applyCounterboreOnFace() {
  const face = selectedFace.value;
  if (!face || face.axis !== 2 || face.direction < 0) return;
  const offsets = faceOffsets(face);
  emit("faceFeature", {
    operation: "counterbore",
    parameters: {
      diameter: 6,
      counterbore_diameter: 12,
      depth: 4,
      x_offset: Math.round(offsets.x * 10) / 10,
      y_offset: Math.round(offsets.y * 10) / 10,
    },
  });
}

function applyShellOnFace() {
  const face = selectedFace.value;
  if (!face || face.axis !== 2 || face.direction < 0) return;
  emit("faceFeature", {
    operation: "shell",
    parameters: {
      thickness: 2,
    },
  });
}

function pickFace(event: PointerEvent) {
  if (!context || !host.value || event.button !== 0) return;
  const rect = context.renderer.domElement.getBoundingClientRect();
  const pointer = new THREE.Vector2(
    ((event.clientX - rect.left) / rect.width) * 2 - 1,
    -((event.clientY - rect.top) / rect.height) * 2 + 1,
  );
  const raycaster = new THREE.Raycaster();
  raycaster.setFromCamera(pointer, context.camera);
  const intersections = raycaster.intersectObjects(
    context.modelGroup?.children ?? [],
    false,
  );
  const hit = intersections.find(
    (item) => item.object instanceof THREE.Mesh && item.object.userData.selectable,
  );
  if (!hit?.face) {
    clearFaceSelection();
    return;
  }
  const worldNormal = hit.face.normal
    .clone()
    .transformDirection(hit.object.matrixWorld)
    .normalize();
  const localPoint = context.modelGroup!.worldToLocal(hit.point.clone());
  const internalPoint: [number, number, number] =
    partKind.value === "shaft"
      ? [localPoint.y, localPoint.z, localPoint.x]
      : [localPoint.x, localPoint.y, localPoint.z];
  const inverseGroup = context.modelGroup!.quaternion.clone().invert();
  const internalNormal = worldNormal.clone();
  if (partKind.value === "shaft") {
    internalNormal.set(worldNormal.y, worldNormal.z, worldNormal.x);
  } else {
    internalNormal.applyQuaternion(inverseGroup);
  }
  internalNormal.normalize();
  const absolute = [Math.abs(internalNormal.x), Math.abs(internalNormal.y), Math.abs(internalNormal.z)];
  const axis = absolute.indexOf(Math.max(...absolute)) as 0 | 1 | 2;
  const component = [internalNormal.x, internalNormal.y, internalNormal.z][axis]!;
  selectedFace.value = {
    axis,
    direction: component >= 0 ? 1 : -1,
    point: internalPoint,
    normal: [internalNormal.x, internalNormal.y, internalNormal.z],
    worldNormal: [worldNormal.x, worldNormal.y, worldNormal.z],
    operation:
      typeof hit.object.userData.featureOperation === "string"
        ? hit.object.userData.featureOperation
        : null,
    parameters:
      hit.object.userData.featureParameters &&
      typeof hit.object.userData.featureParameters === "object"
        ? (hit.object.userData.featureParameters as Record<string, number>)
        : null,
  };
  selectedFeatureId.value =
    typeof hit.object.userData.featureId === "string"
      ? hit.object.userData.featureId
      : null;

  if (context.selectionMarker) {
    context.scene.remove(context.selectionMarker);
    disposeObject(context.selectionMarker);
  }
  const markerRadius = Math.max(1.5, (context.maxDimension || 120) * 0.035);
  const marker = new THREE.Mesh(
    new THREE.CircleGeometry(markerRadius, 28),
    new THREE.MeshBasicMaterial({
      color: 0xc08a37,
      transparent: true,
      opacity: 0.38,
      side: THREE.DoubleSide,
      depthWrite: false,
    }),
  );
  marker.position.copy(hit.point).addScaledVector(worldNormal, 0.18);
  marker.quaternion.setFromUnitVectors(
    new THREE.Vector3(0, 0, 1),
    worldNormal,
  );
  context.selectionMarker = marker;
  context.scene.add(marker);

  const feature = resizableFeature.value;
  if (feature && !props.editingDisabled && !props.reviewOnly) {
    context.gizmoProxy.position.copy(hit.point).addScaledVector(worldNormal, 0.4);
    context.transformControls.attach(context.gizmoProxy);
    context.transformControls.visible = true;
    gizmoVisible.value = true;
  } else {
    context.transformControls.detach();
    context.transformControls.visible = false;
    gizmoVisible.value = false;
  }
}

function onViewportPointerDown(event: PointerEvent) {
  if (event.button !== 0) return;
  pointerStart = { x: event.clientX, y: event.clientY };
}

function onViewportPointerUp(event: PointerEvent) {
  if (!pointerStart) return;
  const distance = Math.hypot(
    event.clientX - pointerStart.x,
    event.clientY - pointerStart.y,
  );
  pointerStart = null;
  if (distance < 4) pickFace(event);
}

function makeLabel(text: string, color: string) {
  const canvas = document.createElement("canvas");
  const context2d = canvas.getContext("2d");
  if (!context2d) return new THREE.Sprite();
  context2d.font = "600 44px Consolas, monospace";
  canvas.width = context2d.measureText(text).width + 32;
  canvas.height = 72;
  context2d.font = "600 44px Consolas, monospace";
  context2d.fillStyle = "rgba(252,251,247,0.96)";
  context2d.fillRect(0, 0, canvas.width, canvas.height);
  context2d.strokeStyle = color;
  context2d.lineWidth = 3;
  context2d.strokeRect(1.5, 1.5, canvas.width - 3, canvas.height - 3);
  context2d.fillStyle = color;
  context2d.textBaseline = "middle";
  context2d.fillText(text, 16, canvas.height / 2);

  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  const sprite = new THREE.Sprite(
    new THREE.SpriteMaterial({ map: texture, transparent: true, depthWrite: false }),
  );
  sprite.scale.set(canvas.width * 0.09, canvas.height * 0.09, 1);
  return sprite;
}

function disposeObject(object: THREE.Object3D | null) {
  if (!object) return;
  object.traverse((child) => {
    const mesh = child as THREE.Mesh;
    mesh.geometry?.dispose();
    const materials = Array.isArray(mesh.material)
      ? mesh.material
      : mesh.material
        ? [mesh.material]
        : [];
    materials.forEach((material) => {
      const texture = (material as THREE.MeshStandardMaterial).map;
      texture?.dispose();
      material.dispose();
    });
  });
}

function loadEditorModel(group: THREE.Group, url: string, sequence: number) {
  if (!context) return;
  modelLoading.value = true;
  modelError.value = null;
  const loader = new GLTFLoader();
  loader.load(
    url,
    (gltf) => {
      if (sequence !== modelLoadSequence || context?.modelGroup !== group) {
        disposeObject(gltf.scene);
        return;
      }
      const root = gltf.scene;
      group.add(root);
      group.updateMatrixWorld(true);
      const bounds = new THREE.Box3().setFromObject(root);
      if (bounds.isEmpty()) {
        modelError.value = "同步模型没有可显示的几何";
        modelLoading.value = false;
        return;
      }
      const center = bounds.getCenter(new THREE.Vector3());
      root.position.sub(center);
      group.updateMatrixWorld(true);
      const size = bounds.getSize(new THREE.Vector3());
      const maxDimension = Math.max(size.x, size.y, size.z, 1);
      context.maxDimension = maxDimension;
      context.axes.position.set(
        -size.x / 2 - 5,
        -size.y / 2 - 5,
        size.z / 2 + 5,
      );
      context.axes.scale.setScalar(Math.max(0.4, maxDimension / MAX_DIM_FALLBACK));
      const distance = Math.max(maxDimension * 1.8, MAX_DIM_FALLBACK * 0.7);
      context.camera.position.set(distance, distance * 0.9, distance);
      context.controls.target.set(0, 0, 0);
      context.controls.minDistance = maxDimension * 0.2;
      context.controls.maxDistance = maxDimension * 8;
      context.controls.update();
      group.traverse((object) => {
        if (object instanceof THREE.Mesh) {
          object.userData.importedEditorModel = true;
        }
      });
      modelLoading.value = false;
      applyHighlight();
    },
    undefined,
    (caught) => {
      if (sequence !== modelLoadSequence) return;
      modelLoading.value = false;
      modelError.value = `同步模型加载失败：${caught instanceof Error ? caught.message : String(caught)}`;
    },
  );
}

function rebuildModel() {
  if (!context) return;
  const loadSequence = ++modelLoadSequence;
  clearFaceSelection();
  if (context.modelGroup) {
    context.scene.remove(context.modelGroup);
    disposeObject(context.modelGroup);
  }

  const group = new THREE.Group();
  context.modelGroup = group;
  context.scene.add(group);
  context.holeMaterials = {};
  context.flagged = [];
  context.dimensionObjects = [];

  const bbox = props.geometry?.bbox ?? {
    length: MAX_DIM_FALLBACK,
    width: 80,
    height: 6,
  };
  const { length: lengthValue, width, height } = bbox;
  const maxDimension = Math.max(lengthValue, width);
  context.maxDimension = maxDimension;
  modelLoading.value = false;
  modelError.value = null;

  const editorPreviewUrl = props.geometry?.editor_model?.glb_url;
  if (editorPreviewUrl) {
    loadEditorModel(group, editorPreviewUrl, loadSequence);
    return;
  }

  const plateMaterial = new THREE.MeshStandardMaterial({
    color: PART_COLOR,
    metalness: 0.28,
    roughness: 0.46,
    side: THREE.DoubleSide,
    transparent: false,
    opacity: 1,
    wireframe: wireframe.value,
  });
  context.plateMaterial = plateMaterial;
  const edgeMaterial = new THREE.LineBasicMaterial({
    color: EDGE_COLOR,
    transparent: true,
    opacity: 0.7,
  });
  const addSolid = (
    geometry: THREE.BufferGeometry,
    position?: [number, number, number],
    rotation?: [number, number, number],
    feature?: {
      id?: string;
      operation: string;
      parameters: Record<string, number>;
    },
  ) => {
    const mesh = new THREE.Mesh(geometry, plateMaterial);
    mesh.userData.selectable = true;
    if (feature) {
      if (feature.id) mesh.userData.featureId = feature.id;
      mesh.userData.featureOperation = feature.operation;
      mesh.userData.featureParameters = feature.parameters;
    }
    if (position) mesh.position.set(...position);
    if (rotation) mesh.rotation.set(...rotation);
    group.add(mesh);
    const edges = new THREE.LineSegments(new THREE.EdgesGeometry(geometry), edgeMaterial);
    if (position) edges.position.copy(mesh.position);
    if (rotation) edges.rotation.copy(mesh.rotation);
    group.add(edges);
    return mesh;
  };

  const kind = partKind.value;
  const shaftSegments =
    kind === "shaft"
      ? props.geometry?.segment_lengths ?? [lengthValue, 0]
      : [0, 0];
  const shaftLength = shaftSegments[0]! + shaftSegments[1]!;
  const centerX =
    kind === "bracket"
      ? lengthValue / 2
      : 0;
  const centerY =
    kind === "bracket"
      ? width / 2
      : 0;
  const zMin =
    kind === "plate"
      ? -height / 2
      : 0;
  const zMax =
    kind === "shaft"
      ? shaftLength
      : kind === "plate"
        ? height / 2
        : height;
  const mapInternalPoint = (
    point: [number, number, number],
  ): [number, number, number] =>
    kind === "shaft"
      ? [point[2] - shaftLength / 2, point[0], point[1]]
      : point;
  const viewerPoint = (point: THREE.Vector3) =>
    kind === "shaft"
      ? new THREE.Vector3(point.z - shaftLength / 2, point.x, point.y)
      : point.clone();
  const viewerNormal = (normal: THREE.Vector3) =>
    kind === "shaft"
      ? new THREE.Vector3(normal.z, normal.x, normal.y)
      : normal.clone();
  const holeMaterial = (id: string) => {
    const existing = context?.holeMaterials[id];
    if (existing) return existing;
    const material = new THREE.MeshStandardMaterial({
      color: HOLE_COLOR,
      emissive: new THREE.Color(HOLE_COLOR),
      emissiveIntensity: 0.035,
      metalness: 0.08,
      roughness: 0.78,
      side: THREE.DoubleSide,
      depthWrite: false,
      polygonOffset: true,
      polygonOffsetFactor: -4,
      polygonOffsetUnits: -4,
    });
    if (context) context.holeMaterials[id] = material;
    return material;
  };
  const addHoleMouthAtViewer = (
    point: THREE.Vector3,
    normal: THREE.Vector3,
    diameter: number,
    id: string,
    withRim = true,
  ) => {
    if (diameter <= 0) return;
    const radius = diameter / 2;
    const mouth = new THREE.Mesh(
      new THREE.CircleGeometry(radius, 48),
      holeMaterial(id),
    );
    mouth.position.copy(point);
    mouth.quaternion.setFromUnitVectors(
      new THREE.Vector3(0, 0, 1),
      normal.clone().normalize(),
    );
    mouth.name = id;
    mouth.renderOrder = 4;
    mouth.userData.holeMouth = true;
    group.add(mouth);

    if (!withRim) return;
    const points: THREE.Vector3[] = [];
    for (let index = 0; index < 64; index += 1) {
      const angle = (index / 64) * Math.PI * 2;
      points.push(
        new THREE.Vector3(Math.cos(angle) * radius, Math.sin(angle) * radius, 0),
      );
    }
    const rim = new THREE.LineLoop(
      new THREE.BufferGeometry().setFromPoints(points),
      new THREE.LineBasicMaterial({
        color: HOLE_RIM_COLOR,
        transparent: true,
        opacity: 0.9,
        depthWrite: false,
        polygonOffset: true,
        polygonOffsetFactor: -5,
        polygonOffsetUnits: -5,
      }),
    );
    rim.position.copy(mouth.position);
    rim.quaternion.copy(mouth.quaternion);
    rim.renderOrder = 5;
    rim.userData.holeMouth = true;
    group.add(rim);
  };
  const addHoleMouth = (
    internalPoint: THREE.Vector3,
    internalNormal: THREE.Vector3,
    diameter: number,
    id: string,
    withRim = true,
  ) => {
    addHoleMouthAtViewer(
      viewerPoint(internalPoint),
      viewerNormal(internalNormal),
      diameter,
      id,
      withRim,
    );
  };
  const addThroughHoleMouths = (
    first: THREE.Vector3,
    firstNormal: THREE.Vector3,
    second: THREE.Vector3,
    secondNormal: THREE.Vector3,
    diameter: number,
    id: string,
  ) => {
    addHoleMouth(first, firstNormal, diameter, id);
    addHoleMouth(second, secondNormal, diameter, id);
  };
  const holeSurfaceHits = (
    internalCenter: THREE.Vector3,
    internalDirection: THREE.Vector3,
  ) => {
    const solids = group.children.filter(
      (child): child is THREE.Mesh =>
        child instanceof THREE.Mesh && child.userData.selectable === true,
    );
    if (!solids.length) return [];
    group.updateMatrixWorld(true);
    const direction = viewerNormal(internalDirection).normalize();
    const center = viewerPoint(internalCenter);
    const span = Math.max(maxDimension, lengthValue, width, height) * 4 + 20;
    const raycaster = new THREE.Raycaster(
      center.clone().addScaledVector(direction, -span),
      direction,
      0,
      span * 2,
    );
    const hits = raycaster.intersectObjects(solids, false);
    const epsilon = Math.max(0.02, maxDimension * 0.0005);
    const deduped: THREE.Intersection[] = [];
    for (const hit of hits) {
      const previous = deduped.at(-1);
      if (previous && Math.abs(previous.distance - hit.distance) <= epsilon) {
        continue;
      }
      deduped.push(hit);
    }
    const normalMatrix = new THREE.Matrix3();
    return deduped
      .filter((hit) => Boolean(hit.face))
      .map((hit) => ({
        point: hit.point.clone(),
        normal: hit.face!.normal
          .clone()
          .applyMatrix3(normalMatrix.getNormalMatrix(hit.object.matrixWorld))
          .normalize(),
        distance: hit.distance,
      }));
  };
  const addHoleThroughSolid = (
    internalCenter: THREE.Vector3,
    internalDirection: THREE.Vector3,
    diameter: number,
    id: string,
  ) => {
    const hits = holeSurfaceHits(internalCenter, internalDirection);
    if (!hits.length) return hits;
    const first = hits[0]!;
    const last = hits[hits.length - 1]!;
    addHoleMouthAtViewer(first.point, first.normal, diameter, id);
    if (last.distance - first.distance > Math.max(0.05, maxDimension * 0.0008)) {
      addHoleMouthAtViewer(last.point, last.normal, diameter, id);
    }
    return hits;
  };
  if (kind === "flange") {
    const outerDiameter = props.geometry?.outer_diameter ?? lengthValue;
    addSolid(
      new THREE.CylinderGeometry(outerDiameter / 2, outerDiameter / 2, height, 64),
      [0, 0, height / 2],
      [Math.PI / 2, 0, 0],
    );
    const innerDiameter = props.geometry?.inner_diameter;
    if (innerDiameter) {
      addThroughHoleMouths(
        new THREE.Vector3(0, 0, 0),
        new THREE.Vector3(0, 0, -1),
        new THREE.Vector3(0, 0, height),
        new THREE.Vector3(0, 0, 1),
        innerDiameter,
        "center_bore",
      );
    }
  } else if (kind === "bracket") {
    const baseThickness = props.geometry?.base_thickness ?? 8;
    const wallThickness = props.geometry?.wall_thickness ?? 8;
    addSolid(
      new THREE.BoxGeometry(lengthValue, width, baseThickness),
      [lengthValue / 2, width / 2, baseThickness / 2],
    );
    addSolid(
      new THREE.BoxGeometry(lengthValue, wallThickness, height),
      [lengthValue / 2, width - wallThickness / 2, height / 2],
    );
  } else if (kind === "shaft") {
    const diameters = props.geometry?.diameters ?? [width, width];
    const segments = shaftSegments;
    const totalLength = segments[0]! + segments[1]!;
    let cursor = -totalLength / 2;
    segments.forEach((segmentLength, index) => {
      const diameter = diameters[index] ?? diameters[0] ?? width;
      const center = cursor + segmentLength / 2;
      addSolid(
        new THREE.CylinderGeometry(diameter / 2, diameter / 2, segmentLength, 48),
        [center, 0, 0],
        [0, 0, Math.PI / 2],
      );
      cursor += segmentLength;
    });
    const coaxialHoleDiameter = props.geometry?.coaxial_hole_diameter;
    if (coaxialHoleDiameter && coaxialHoleDiameter > 0) {
      addThroughHoleMouths(
        new THREE.Vector3(0, 0, 0),
        new THREE.Vector3(0, 0, -1),
        new THREE.Vector3(0, 0, totalLength),
        new THREE.Vector3(0, 0, 1),
        coaxialHoleDiameter,
        "shaft_coaxial_hole",
      );
    }
  } else if (kind !== "construction") {
    addSolid(new THREE.BoxGeometry(lengthValue, width, height));
  }

  let featureTop = kind === "construction" ? 0 : zMax;
  for (const feature of props.geometry?.feature_details ?? []) {
    const parameters = feature.parameters;
    if (feature.operation === "base_box") {
      const boxWidth = parameters.width ?? 0;
      const boxDepth = parameters.depth ?? 0;
      const boxHeight = parameters.height ?? 0;
      addSolid(
        new THREE.BoxGeometry(boxWidth, boxDepth, boxHeight),
        [
          parameters.x_offset ?? 0,
          parameters.y_offset ?? 0,
          (parameters.z_offset ?? 0) + boxHeight / 2,
        ],
        undefined,
        { id: feature.id, operation: feature.operation, parameters },
      );
      featureTop = Math.max(
        featureTop,
        (parameters.z_offset ?? 0) + boxHeight,
      );
    } else if (feature.operation === "base_cylinder") {
      const cylinderHeight = parameters.height ?? 0;
      addSolid(
        new THREE.CylinderGeometry(
          (parameters.diameter ?? 0) / 2,
          (parameters.diameter ?? 0) / 2,
          cylinderHeight,
          48,
        ),
        [
          parameters.x_offset ?? 0,
          parameters.y_offset ?? 0,
          (parameters.z_offset ?? 0) + cylinderHeight / 2,
        ],
        [Math.PI / 2, 0, 0],
        { id: feature.id, operation: feature.operation, parameters },
      );
      featureTop = Math.max(
        featureTop,
        (parameters.z_offset ?? 0) + cylinderHeight,
      );
    } else if (feature.operation === "base_sphere") {
      addSolid(
        new THREE.SphereGeometry((parameters.diameter ?? 0) / 2, 40, 24),
        [
          parameters.x_offset ?? 0,
          parameters.y_offset ?? 0,
          parameters.z_offset ?? 0,
        ],
        undefined,
        { id: feature.id, operation: feature.operation, parameters },
      );
      featureTop = Math.max(
        featureTop,
        (parameters.z_offset ?? 0) + (parameters.diameter ?? 0),
      );
    } else if (feature.operation === "base_cone") {
      const coneHeight = parameters.height ?? 0;
      addSolid(
        new THREE.CylinderGeometry(
          (parameters.top_diameter ?? 0) / 2,
          (parameters.bottom_diameter ?? 0) / 2,
          coneHeight,
          48,
        ),
        [
          parameters.x_offset ?? 0,
          parameters.y_offset ?? 0,
          (parameters.z_offset ?? 0) + coneHeight / 2,
        ],
        [Math.PI / 2, 0, 0],
        { id: feature.id, operation: feature.operation, parameters },
      );
      featureTop = Math.max(
        featureTop,
        (parameters.z_offset ?? 0) + coneHeight,
      );
    } else if (feature.operation === "base_loft") {
      const bottomWidth = parameters.bottom_width ?? 0;
      const bottomDepth = parameters.bottom_depth ?? 0;
      const topWidth = parameters.top_width ?? 0;
      const topDepth = parameters.top_depth ?? 0;
      const loftHeight = parameters.height ?? 0;
      const vertices = new Float32Array([
        -bottomWidth / 2, -bottomDepth / 2, -loftHeight / 2,
        bottomWidth / 2, -bottomDepth / 2, -loftHeight / 2,
        bottomWidth / 2, bottomDepth / 2, -loftHeight / 2,
        -bottomWidth / 2, bottomDepth / 2, -loftHeight / 2,
        -topWidth / 2, -topDepth / 2, loftHeight / 2,
        topWidth / 2, -topDepth / 2, loftHeight / 2,
        topWidth / 2, topDepth / 2, loftHeight / 2,
        -topWidth / 2, topDepth / 2, loftHeight / 2,
      ]);
      const geometry = new THREE.BufferGeometry();
      geometry.setAttribute("position", new THREE.BufferAttribute(vertices, 3));
      geometry.setIndex([
        0, 2, 1, 0, 3, 2,
        4, 5, 6, 4, 6, 7,
        0, 1, 5, 0, 5, 4,
        1, 2, 6, 1, 6, 5,
        2, 3, 7, 2, 7, 6,
        3, 0, 4, 3, 4, 7,
      ]);
      geometry.computeVertexNormals();
      addSolid(
        geometry,
        [
          parameters.x_offset ?? 0,
          parameters.y_offset ?? 0,
          (parameters.z_offset ?? 0) + loftHeight / 2,
        ],
        undefined,
        { id: feature.id, operation: feature.operation, parameters },
      );
      featureTop = Math.max(
        featureTop,
        (parameters.z_offset ?? 0) + loftHeight,
      );
    } else if (feature.operation === "base_ring") {
      const ringHeight = parameters.height ?? 0;
      const position: [number, number, number] = [
        parameters.x_offset ?? 0,
        parameters.y_offset ?? 0,
        (parameters.z_offset ?? 0) + ringHeight / 2,
      ];
      addSolid(
        new THREE.CylinderGeometry(
          (parameters.outer_diameter ?? 0) / 2,
          (parameters.outer_diameter ?? 0) / 2,
          ringHeight,
          48,
        ),
        position,
        [Math.PI / 2, 0, 0],
        { id: feature.id, operation: feature.operation, parameters },
      );
      addThroughHoleMouths(
        new THREE.Vector3(
          parameters.x_offset ?? 0,
          parameters.y_offset ?? 0,
          parameters.z_offset ?? 0,
        ),
        new THREE.Vector3(0, 0, -1),
        new THREE.Vector3(
          parameters.x_offset ?? 0,
          parameters.y_offset ?? 0,
          (parameters.z_offset ?? 0) + ringHeight,
        ),
        new THREE.Vector3(0, 0, 1),
        parameters.inner_diameter ?? 0,
        `${feature.id ?? "base_ring"}_bore`,
      );
      featureTop = Math.max(
        featureTop,
        (parameters.z_offset ?? 0) + ringHeight,
      );
    } else if (feature.operation === "extrude_boss") {
      const boxWidth = parameters.width ?? 0;
      const boxDepth = parameters.depth ?? 0;
      const boxHeight = parameters.height ?? 0;
      const internalCenter: [number, number, number] = [
        centerX + (parameters.x_offset ?? 0),
        centerY + (parameters.y_offset ?? 0),
        featureTop + boxHeight / 2 - 0.2,
      ];
      addSolid(
        kind === "shaft"
          ? new THREE.BoxGeometry(boxHeight, boxWidth, boxDepth)
          : new THREE.BoxGeometry(boxWidth, boxDepth, boxHeight),
        mapInternalPoint(internalCenter),
        undefined,
        { id: feature.id, operation: feature.operation, parameters },
      );
      featureTop += boxHeight - 0.2;
    } else if (feature.operation === "loft_boss") {
      const loftHeight = parameters.height ?? 0;
      const internalCenter: [number, number, number] = [
        centerX + (parameters.x_offset ?? 0),
        centerY + (parameters.y_offset ?? 0),
        featureTop + loftHeight / 2 - 0.2,
      ];
      addSolid(
        new THREE.CylinderGeometry(
          (parameters.top_diameter ?? 0) / 2,
          (parameters.bottom_diameter ?? 0) / 2,
          loftHeight,
          48,
        ),
        mapInternalPoint(internalCenter),
        kind === "shaft" ? [0, 0, Math.PI / 2] : [Math.PI / 2, 0, 0],
        { id: feature.id, operation: feature.operation, parameters },
      );
      featureTop += loftHeight - 0.2;
    } else if (feature.operation === "revolve_boss") {
      const bossHeight = parameters.height ?? 0;
      const internalCenter: [number, number, number] = [
        centerX + (parameters.x_offset ?? 0),
        centerY + (parameters.y_offset ?? 0),
        featureTop + bossHeight / 2 - 0.2,
      ];
      const position = mapInternalPoint(internalCenter);
      const rotation: [number, number, number] =
        kind === "shaft" ? [0, 0, Math.PI / 2] : [Math.PI / 2, 0, 0];
      addSolid(
        new THREE.CylinderGeometry(
          (parameters.outer_diameter ?? 0) / 2,
          (parameters.outer_diameter ?? 0) / 2,
          bossHeight,
          48,
        ),
        position,
        rotation,
        { id: feature.id, operation: feature.operation, parameters },
      );
      addThroughHoleMouths(
        new THREE.Vector3(
          centerX + (parameters.x_offset ?? 0),
          centerY + (parameters.y_offset ?? 0),
          featureTop - 0.2,
        ),
        new THREE.Vector3(0, 0, -1),
        new THREE.Vector3(
          centerX + (parameters.x_offset ?? 0),
          centerY + (parameters.y_offset ?? 0),
          featureTop + bossHeight - 0.2,
        ),
        new THREE.Vector3(0, 0, 1),
        parameters.inner_diameter ?? 0,
        `${feature.id ?? "revolve_boss"}_bore`,
      );
      featureTop += bossHeight - 0.2;
    } else if (feature.operation === "center_hole") {
      const diameter = parameters.diameter ?? 0;
      const axis = Math.round(parameters.axis ?? 2);
      const x = centerX + (parameters.x_offset ?? 0);
      const y = centerY + (parameters.y_offset ?? 0);
      const z = (zMin + featureTop) / 2 + (parameters.z_offset ?? 0);
      const holeId = feature.id ?? "center_hole";
      if (axis === 3) {
        const normal = new THREE.Vector3(
          parameters.normal_x ?? 0,
          parameters.normal_y ?? 0,
          parameters.normal_z ?? 1,
        ).normalize();
        addHoleThroughSolid(
          new THREE.Vector3(x, y, z),
          normal.clone().negate(),
          diameter,
          holeId,
        );
      } else if (axis === 0) {
        addHoleThroughSolid(
          new THREE.Vector3(x, y, z),
          new THREE.Vector3(1, 0, 0),
          diameter,
          holeId,
        );
      } else if (axis === 1) {
        addHoleThroughSolid(
          new THREE.Vector3(x, y, z),
          new THREE.Vector3(0, 1, 0),
          diameter,
          holeId,
        );
      } else {
        addHoleThroughSolid(
          new THREE.Vector3(x, y, z),
          new THREE.Vector3(0, 0, 1),
          diameter,
          holeId,
        );
      }
    } else if (feature.operation === "cross_hole") {
      const diameter = parameters.diameter ?? 0;
      addHoleThroughSolid(
        new THREE.Vector3(
          centerX,
          centerY,
          zMin + (parameters.z_offset ?? 0),
        ),
        new THREE.Vector3(1, 0, 0),
        diameter,
        feature.id ?? "cross_hole",
      );
    } else if (feature.operation === "counterbore") {
      const x = centerX + (parameters.x_offset ?? 0);
      const y = centerY + (parameters.y_offset ?? 0);
      const holeId = feature.id ?? "counterbore";
      const hits = addHoleThroughSolid(
        new THREE.Vector3(x, y, zMin),
        new THREE.Vector3(0, 0, 1),
        parameters.diameter ?? 0,
        holeId,
      );
      const top = hits.at(-1);
      if (top) {
        addHoleMouthAtViewer(
          top.point,
          top.normal,
          parameters.counterbore_diameter ?? 0,
          `${holeId}_counterbore`,
        );
      }
    } else if (
      feature.operation === "linear_hole_pattern" ||
      feature.operation === "circular_hole_pattern"
    ) {
      const count = Math.max(0, Math.round(parameters.count ?? 0));
      const diameter = parameters.diameter ?? 0;
      for (let index = 0; index < count; index += 1) {
        let x = centerX;
        let y = centerY;
        if (feature.operation === "linear_hole_pattern") {
          const spacing = parameters.spacing ?? 0;
          x = centerX - (count - 1) * spacing / 2 + index * spacing;
          y = centerY + (parameters.y_offset ?? 0);
        } else {
          const angle = 2 * Math.PI * index / count;
          x = centerX + (parameters.radius ?? 0) * Math.cos(angle);
          y = centerY + (parameters.radius ?? 0) * Math.sin(angle);
        }
        addHoleThroughSolid(
          new THREE.Vector3(x, y, zMin),
          new THREE.Vector3(0, 0, 1),
          diameter,
          `${feature.id ?? feature.operation}_${index + 1}`,
        );
      }
    }
  }

  for (const hole of props.geometry?.holes ?? []) {
    if (hole.d == null) continue;
    const x = hole.x - lengthValue / 2;
    const y = hole.y - width / 2;
    addHoleThroughSolid(
      new THREE.Vector3(x, y, zMin),
      new THREE.Vector3(0, 0, 1),
      hole.d,
      hole.id,
    );
  }

  if (kind !== "shaft") group.rotation.x = -Math.PI / 2;
  context.axes.position.set(-lengthValue / 2 - 6, -height / 2, width / 2 + 6);
  context.axes.scale.setScalar(Math.max(0.4, maxDimension / MAX_DIM_FALLBACK));

  const lineMaterial = new THREE.LineBasicMaterial({
    color: 0x8b6b38,
    transparent: true,
    opacity: 0.78,
  });
  const offset = height / 2 + 5;
  const lengthLine = new THREE.BufferGeometry().setFromPoints([
    new THREE.Vector3(-lengthValue / 2, -width / 2 - 6, offset),
    new THREE.Vector3(lengthValue / 2, -width / 2 - 6, offset),
  ]);
  const widthLine = new THREE.BufferGeometry().setFromPoints([
    new THREE.Vector3(-lengthValue / 2 - 6, -width / 2, offset),
    new THREE.Vector3(-lengthValue / 2 - 6, width / 2, offset),
  ]);
  const lengthLabel = makeLabel(String(lengthValue), "#785b2d");
  lengthLabel.position.set(0, -width / 2 - 10, offset);
  const widthLabel = makeLabel(String(width), "#785b2d");
  widthLabel.position.set(-lengthValue / 2 - 12, 0, offset);
  context.dimensionObjects = [
    new THREE.Line(lengthLine, lineMaterial),
    new THREE.Line(widthLine, lineMaterial),
    lengthLabel,
    widthLabel,
  ];
  context.dimensionObjects.forEach((object) => {
    object.visible = dimensions.value;
    group.add(object);
  });

  const distance =
    Math.hypot(
      context.camera.position.x,
      context.camera.position.y,
      context.camera.position.z,
    ) || maxDimension;
  context.camera.position.multiplyScalar((maxDimension * 1.2) / distance);
  context.controls.minDistance = maxDimension * 0.6;
  context.controls.maxDistance = maxDimension * 4;
  context.controls.update();
  applyHighlight();
}

function applyHighlight() {
  if (!context) return;
  context.flagged = [];
  for (const [id, material] of Object.entries(context.holeMaterials)) {
    const active = props.highlight.includes(id);
    material.color.set(active ? FLAG_COLOR : HOLE_COLOR);
    material.emissive.set(active ? FLAG_COLOR : HOLE_COLOR);
    material.emissiveIntensity = active ? 0.46 : 0.035;
    material.opacity = 1;
  }
  context.modelGroup?.traverse((object) => {
    if (props.highlight.includes(object.name)) context?.flagged.push(object);
  });
}

function resetView() {
  if (!context) return;
  const dimension = context.maxDimension || MAX_DIM_FALLBACK;
  context.camera.position.set(dimension * 1.05, dimension * 1.15, dimension * 1.15);
  context.controls.target.set(0, 0, 0);
  context.controls.update();
}

function createViewCubeFace(label: string, background: string) {
  const canvas = document.createElement("canvas");
  canvas.width = 160;
  canvas.height = 160;
  const ctx = canvas.getContext("2d");
  if (ctx) {
    ctx.fillStyle = background;
    ctx.fillRect(0, 0, 160, 160);
    ctx.strokeStyle = "rgba(255,255,255,0.55)";
    ctx.lineWidth = 6;
    ctx.strokeRect(3, 3, 154, 154);
    ctx.fillStyle = "#fff";
    ctx.font = "600 48px Consolas, monospace";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(label, 80, 84);
  }
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  return new THREE.MeshBasicMaterial({ map: texture });
}

function createViewCubeResources() {
  const scene = new THREE.Scene();
  const camera = new THREE.OrthographicCamera(-1.65, 1.65, 1.65, -1.65, 0.1, 10);
  camera.position.set(2.8, 2.4, 2.8);
  camera.lookAt(0, 0, 0);
  const materials = [
    createViewCubeFace("右", "#b65b56"),
    createViewCubeFace("左", "#8d4a46"),
    createViewCubeFace("上", "#5e8b62"),
    createViewCubeFace("下", "#476b4b"),
    createViewCubeFace("前", "#4f7393"),
    createViewCubeFace("后", "#3f5e78"),
  ];
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(1.55, 1.55, 1.55), materials);
  const edges = new THREE.LineSegments(
    new THREE.EdgesGeometry(mesh.geometry),
    new THREE.LineBasicMaterial({ color: 0xf3eee5, transparent: true, opacity: 0.75 }),
  );
  scene.add(mesh, edges);
  return { scene, camera, mesh };
}

let viewCubeDrag: { x: number; y: number; lastX: number; lastY: number } | null = null;

function onViewCubePointerDown(event: PointerEvent) {
  if (event.button !== 0) return;
  event.preventDefault();
  viewCubeDrag = {
    x: event.clientX,
    y: event.clientY,
    lastX: event.clientX,
    lastY: event.clientY,
  };
  const move = (moveEvent: PointerEvent) => {
    if (!context || !viewCubeDrag) return;
    const dx = moveEvent.clientX - viewCubeDrag.lastX;
    const dy = moveEvent.clientY - viewCubeDrag.lastY;
    viewCubeDrag.lastX = moveEvent.clientX;
    viewCubeDrag.lastY = moveEvent.clientY;
    const offset = context.camera.position.clone().sub(context.controls.target);
    const spherical = new THREE.Spherical().setFromVector3(offset);
    spherical.theta -= dx * 0.012;
    spherical.phi = THREE.MathUtils.clamp(
      spherical.phi - dy * 0.012,
      0.06,
      Math.PI - 0.06,
    );
    context.camera.position
      .copy(context.controls.target)
      .add(new THREE.Vector3().setFromSpherical(spherical));
    context.camera.lookAt(context.controls.target);
    context.controls.update();
  };
  const up = (upEvent: PointerEvent) => {
    window.removeEventListener("pointermove", move);
    window.removeEventListener("pointerup", up);
    if (!context || !viewCubeHost.value || !viewCubeDrag) return;
    const distance = Math.hypot(
      upEvent.clientX - viewCubeDrag.x,
      upEvent.clientY - viewCubeDrag.y,
    );
    if (distance < 4) selectViewCubeFace(upEvent);
    viewCubeDrag = null;
  };
  window.addEventListener("pointermove", move);
  window.addEventListener("pointerup", up, { once: true });
}

function selectViewCubeFace(event: PointerEvent) {
  if (!context || !viewCubeHost.value) return;
  const rect = viewCubeHost.value.getBoundingClientRect();
  const pointer = new THREE.Vector2(
    ((event.clientX - rect.left) / rect.width) * 2 - 1,
    -((event.clientY - rect.top) / rect.height) * 2 + 1,
  );
  const raycaster = new THREE.Raycaster();
  raycaster.setFromCamera(pointer, context.viewCubeCamera);
  const hit = raycaster.intersectObject(context.viewCubeMesh, false)[0];
  if (!hit?.face) return;
  const axes = [
    new THREE.Vector3(1, 0, 0),
    new THREE.Vector3(-1, 0, 0),
    new THREE.Vector3(0, 1, 0),
    new THREE.Vector3(0, -1, 0),
    new THREE.Vector3(0, 0, 1),
    new THREE.Vector3(0, 0, -1),
  ];
  const direction = axes[hit.face.materialIndex] ?? axes[4]!;
  const distance = Math.max(
    1,
    context.camera.position.distanceTo(context.controls.target),
  );
  context.camera.up.set(0, 1, 0);
  if (Math.abs(direction.y) > 0.5) context.camera.up.set(0, 0, -Math.sign(direction.y));
  context.camera.position
    .copy(context.controls.target)
    .addScaledVector(direction, distance);
  context.camera.lookAt(context.controls.target);
  context.controls.update();
}

onMounted(() => {
  const element = host.value;
  if (!element) return;
  const width = element.clientWidth || 560;
  const height = element.clientHeight || 380;
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.setSize(width, height);
  renderer.setClearAlpha(0);
  element.appendChild(renderer.domElement);

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(42, width / height, 0.1, 8000);
  scene.add(new THREE.HemisphereLight(0xffffff, 0xd4cfc6, 1.45));
  const key = new THREE.DirectionalLight(0xffffff, 1.55);
  key.position.set(160, -220, 260);
  scene.add(key);
  const rim = new THREE.DirectionalLight(0x8fa8b4, 0.55);
  rim.position.set(-240, 140, -180);
  scene.add(rim);

  const axes = new THREE.AxesHelper(26);
  const axisMaterial = axes.material as THREE.Material;
  axisMaterial.transparent = true;
  axisMaterial.opacity = 0.42;
  scene.add(axes);

  const controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true;
  controls.dampingFactor = 0.08;
  controls.rotateSpeed = 0.7;
  controls.minDistance = MAX_DIM_FALLBACK * 0.6;
  controls.maxDistance = MAX_DIM_FALLBACK * 4;
  controls.autoRotateSpeed = 1.1;
  controls.target.set(0, 0, 0);
  camera.position.set(126, 138, 138);
  controls.update();

  const gizmoProxy = new THREE.Mesh(
    new THREE.SphereGeometry(0.001, 4, 4),
    new THREE.MeshBasicMaterial({ visible: false }),
  );
  scene.add(gizmoProxy);
  const transformControls = new TransformControls(camera, renderer.domElement);
  transformControls.setMode("translate");
  transformControls.setSize(0.72);
  transformControls.attach(gizmoProxy);
  transformControls.visible = false;
  transformControls.addEventListener("dragging-changed", (event) => {
    controls.enabled = !Boolean(event.value);
  });
  transformControls.addEventListener("mouseDown", startGizmoDrag);
  transformControls.addEventListener("mouseUp", finishGizmoDrag);
  scene.add(transformControls);

  const viewCube = createViewCubeResources();

  context = {
    renderer,
    scene,
    camera,
    controls,
    axes,
    modelGroup: null,
    plateMaterial: null,
    dimensionObjects: [],
    holeMaterials: {},
    flagged: [],
    maxDimension: MAX_DIM_FALLBACK,
    selectionMarker: null,
    transformControls,
    gizmoProxy,
    viewCubeScene: viewCube.scene,
    viewCubeCamera: viewCube.camera,
    viewCubeMesh: viewCube.mesh,
  };
  renderer.domElement.addEventListener("pointerdown", onViewportPointerDown);
  renderer.domElement.addEventListener("pointerup", onViewportPointerUp);

  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const clock = new THREE.Clock();
  const animate = () => {
    animationFrame = requestAnimationFrame(animate);
    if (!reducedMotion && context?.flagged.length) {
      const pulse = 1 + 0.06 * Math.sin(clock.getElapsedTime() * 3.4);
      context.flagged.forEach((object) => object.scale.set(pulse, 1, pulse));
    }
    controls.update();
    renderer.autoClear = true;
    renderer.render(scene, camera);
    if (context?.modelGroup) {
      const viewport = new THREE.Vector4();
      renderer.getViewport(viewport);
      const canvasWidth = renderer.domElement.clientWidth;
      const canvasHeight = renderer.domElement.clientHeight;
      const dim = 88;
      const x = canvasWidth - dim - 8;
      const y = canvasHeight - dim - 48;
      context.viewCubeMesh.quaternion.copy(camera.quaternion).invert();
      renderer.autoClear = false;
      renderer.clearDepth();
      renderer.setScissorTest(true);
      renderer.setScissor(x, y, dim, dim);
      renderer.setViewport(x, y, dim, dim);
      renderer.render(context.viewCubeScene, context.viewCubeCamera);
      renderer.setScissorTest(false);
      renderer.setViewport(viewport.x, viewport.y, viewport.z, viewport.w);
      renderer.autoClear = true;
    }
  };
  animate();

  const resize = () => {
    if (!host.value) return;
    const nextWidth = host.value.clientWidth;
    const nextHeight = host.value.clientHeight;
    renderer.setSize(nextWidth, nextHeight);
    camera.aspect = nextWidth / nextHeight;
    camera.updateProjectionMatrix();
  };
  resizeObserver = new ResizeObserver(resize);
  resizeObserver.observe(element);
  window.addEventListener("resize", resize);
  rebuildModel();
});

watch(
  () => props.geometry,
  () => rebuildModel(),
  { deep: true },
);
watch(() => props.highlight, applyHighlight, { deep: true });
watch(wireframe, (value) => {
  if (context?.plateMaterial) context.plateMaterial.wireframe = value;
  context?.modelGroup?.traverse((object) => {
    if (!(object instanceof THREE.Mesh)) return;
    const materials = Array.isArray(object.material)
      ? object.material
      : [object.material];
    materials.forEach((material) => {
      if ("wireframe" in material) {
        (material as THREE.MeshStandardMaterial).wireframe = value;
      }
    });
  });
});
watch(dimensions, (value) => context?.dimensionObjects.forEach((object) => (object.visible = value)));
watch(autoRotate, (value) => {
  if (context) context.controls.autoRotate = value;
});

onBeforeUnmount(() => {
  modelLoadSequence += 1;
  cancelAnimationFrame(animationFrame);
  resizeObserver?.disconnect();
  if (!context) return;
  context.renderer.domElement.removeEventListener(
    "pointerdown",
    onViewportPointerDown,
  );
  context.renderer.domElement.removeEventListener(
    "pointerup",
    onViewportPointerUp,
  );
  if (context.selectionMarker) {
    context.scene.remove(context.selectionMarker);
    disposeObject(context.selectionMarker);
  }
  disposeObject(context.modelGroup);
  context.transformControls.dispose();
  context.scene.remove(context.transformControls);
  disposeObject(context.viewCubeScene);
  context.controls.dispose();
  context.renderer.dispose();
  context.renderer.forceContextLoss?.();
  context = null;
});
</script>

<template>
  <div
    class="viewport-shell"
    role="img"
    :aria-label="ariaLabel"
    :data-part-kind="geometry ? partKind : undefined"
    :data-gizmo-visible="gizmoVisible ? 'true' : 'false'"
  >
    <div ref="host" class="viewport-canvas" />
    <div
      v-if="!geometry"
      class="absolute inset-0 grid content-center justify-items-center gap-2 bg-[#e8e5ded6] text-center text-[11px] text-muted-foreground"
    >
      <Box :size="26" />
      <span>{{ emptyMessage }}</span>
    </div>
    <div v-else class="absolute left-2 top-2 flex gap-1">
      <Badge>{{ PART_KIND_LABEL[partKind] }}</Badge>
      <Badge>{{ geometry.bbox.length }}×{{ geometry.bbox.width }}×{{ geometry.bbox.height }}</Badge>
      <Badge v-if="geometry.hole_count">孔 {{ geometry.hole_count }}</Badge>
      <Badge v-if="geometry.editor_model" variant="info">CHILI3D 已同步</Badge>
    </div>
    <div
      v-if="modelLoading"
      class="pointer-events-none absolute inset-0 grid place-items-center bg-[#e8e5decc] text-[10px] text-muted-foreground"
    >
      <div class="flex items-center gap-2">
        <Orbit :size="14" class="animate-spin" />
        正在读取 Chili3D 模型
      </div>
    </div>
    <div
      v-if="modelError"
      class="absolute inset-x-3 top-12 border border-red-300 bg-red-50/95 px-3 py-2 text-[10px] text-red-800"
    >
      {{ modelError }}
    </div>
    <div class="absolute right-2 top-2 flex gap-0.5 rounded border border-border bg-card/95 p-0.5">
      <Button
        variant="ghost"
        size="icon"
        class="size-7"
        :class="{ 'bg-primary text-primary-foreground hover:bg-primary': autoRotate }"
        title="自动旋转"
        @click="autoRotate = !autoRotate"
      >
        <Orbit :size="15" />
      </Button>
      <Button
        variant="ghost"
        size="icon"
        class="size-7"
        :class="{ 'bg-primary text-primary-foreground hover:bg-primary': wireframe }"
        title="线框"
        @click="wireframe = !wireframe"
      >
        <Box :size="15" />
      </Button>
      <Button
        variant="ghost"
        size="icon"
        class="size-7"
        :class="{ 'bg-primary text-primary-foreground hover:bg-primary': dimensions }"
        title="尺寸标注"
        @click="dimensions = !dimensions"
      >
        <Ruler :size="15" />
      </Button>
      <Button variant="ghost" size="icon" class="size-7" title="重置视角" @click="resetView">
        <Maximize2 :size="15" />
      </Button>
    </div>
    <div
      v-if="selectedFace && !reviewOnly"
      class="selected-face-tools"
      data-testid="selected-face-tools"
    >
      <span class="face-normal">
        面法向 {{ axisLabel(selectedFace) }}
      </span>
      <Button
        size="sm"
        variant="outline"
        class="h-7 px-2 text-[9px]"
        :disabled="editingDisabled"
        @click="applyHoleOnFace"
      >
        <Circle :size="12" />
        在此打孔
      </Button>
      <Button
        v-if="selectedFace.axis === 2 && selectedFace.direction > 0"
        size="sm"
        variant="outline"
        class="h-7 px-2 text-[9px]"
        :disabled="editingDisabled"
        @click="applyBossOnFace"
      >
        <Box :size="12" />
        拉出凸台
      </Button>
      <Button
        v-if="selectedFace.axis === 2 && selectedFace.direction > 0"
        size="sm"
        variant="outline"
        class="h-7 px-2 text-[9px]"
        :disabled="editingDisabled"
        @click="applyCounterboreOnFace"
      >
        沉孔
      </Button>
      <Button
        v-if="selectedFace.axis === 2 && selectedFace.direction > 0"
        size="sm"
        variant="outline"
        class="h-7 px-2 text-[9px]"
        :disabled="editingDisabled"
        @click="applyShellOnFace"
      >
        抽壳
      </Button>
      <Button
        variant="ghost"
        size="icon"
        class="size-7"
        title="取消面选择"
        @click="clearFaceSelection"
      >
        <X :size="12" />
      </Button>
    </div>
    <div
      v-if="geometry"
      ref="viewCubeHost"
      class="view-cube-hit-area"
      title="拖动旋转视角；点击面切换标准视图"
      data-testid="view-cube"
      @pointerdown.stop.prevent="onViewCubePointerDown"
    >
      <span>VIEW</span>
    </div>
  </div>
</template>

<style scoped>
.view-cube-hit-area {
  position: absolute;
  top: 48px;
  right: 8px;
  z-index: 3;
  width: 88px;
  height: 88px;
  border: 1px solid rgb(120 122 116 / 32%);
  border-radius: 4px;
  background: rgb(244 241 235 / 18%);
  cursor: grab;
  touch-action: none;
}

.view-cube-hit-area:active {
  cursor: grabbing;
}

.view-cube-hit-area span {
  position: absolute;
  right: 3px;
  bottom: 2px;
  color: rgb(52 95 115 / 62%);
  font-family: var(--font-mono);
  font-size: 7px;
  pointer-events: none;
}

.selected-face-tools {
  position: absolute;
  bottom: 10px;
  left: 10px;
  display: flex;
  max-width: calc(100% - 74px);
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
  border: 1px solid #a98b55;
  border-radius: 4px;
  background: rgb(252 251 247 / 96%);
  padding: 4px;
  box-shadow: 0 3px 12px rgb(37 38 32 / 14%);
}

.face-normal {
  padding: 0 4px;
  color: #785b2d;
  font-family: var(--font-mono);
  font-size: 8px;
}
</style>
