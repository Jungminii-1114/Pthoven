// 3D view of the prologue: the designer's flat buildings, extruded into a toy town.
import * as THREE from 'three';
import {SVGLoader} from 'three/addons/loaders/SVGLoader.js';
import {mergeGeometries} from 'three/addons/utils/BufferGeometryUtils.js';

const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
const town = document.getElementById('town');
const renderer = new THREE.WebGLRenderer({antialias: true});
renderer.shadowMap.enabled = true;
renderer.setPixelRatio(Math.min(devicePixelRatio, 2));

const scene = new THREE.Scene();
scene.background = new THREE.Color('#e8f4f8');
scene.fog = new THREE.Fog('#e8f4f8', 1700, 4600);
const camera = new THREE.PerspectiveCamera(38, 1, 10, 8000);
const ambient = new THREE.HemisphereLight('#ffffff', '#e6ebdf', 2.1);
const sun = new THREE.DirectionalLight('#fffaf2', 2);
sun.position.set(-700, 1300, 1100);
sun.castShadow = true;
sun.shadow.mapSize.set(2048, 2048);
sun.shadow.radius = 5;
Object.assign(sun.shadow.camera, {left: -1200, right: 1200, top: 1000, bottom: -700, near: 100, far: 3800});
scene.add(ambient, sun);

const mesh = (geometry, color, parent = scene) => {
  const m = new THREE.Mesh(geometry, new THREE.MeshStandardMaterial({color, roughness: .8}));
  m.castShadow = m.receiveShadow = true;
  parent.add(m);
  return m;
};
const ground = mesh(new THREE.CircleGeometry(6000, 64), '#dee8ba');
ground.rotation.x = -Math.PI / 2;
ground.castShadow = false;

// Every painted shape becomes a solid. Later shapes sit slightly in front, as in the drawing.
const parts = new Map();
const svg = await new SVGLoader().loadAsync('title/town.svg');
for (const path of svg.paths) {
  const id = path.userData.node.parentNode.id;
  if (!parts.has(id)) parts.set(id, []);
  parts.get(id).push(path);
}
function paint(geometry, color) {
  const colors = new Float32Array(geometry.attributes.position.count * 3);
  for (let k = 0; k < colors.length; k += 3) color.toArray(colors, k);
  return geometry.setAttribute('color', new THREE.BufferAttribute(colors, 3));
}
function solid(paths, depth, relief) {
  const bounds = new THREE.Box2();
  const shapes = paths.flatMap(path => path.toShapes().map(shape => {
    const box = new THREE.Box2().setFromPoints(shape.getPoints());
    bounds.union(box);
    return {shape, box, color: path.color};
  }));
  const size = bounds.getSize(new THREE.Vector2()), middle = bounds.getCenter(new THREE.Vector2());
  const geometry = mergeGeometries(shapes.map(({shape, box, color}, i) => {
    const s = box.getSize(new THREE.Vector2());
    const body = s.x * s.y > size.x * size.y * .04;
    // A shape repeated later with the same outline keeps only a thin face, or their side walls flicker.
    const covered = shapes.some((o, j) => j > i && o.box.min.distanceTo(box.min) + o.box.max.distanceTo(box.max) < 2);
    const front = depth + i * relief, back = covered ? front - .1 : body ? 0 : depth * .7;
    const g = new THREE.ExtrudeGeometry(shape, {depth: front - back, bevelEnabled: false, curveSegments: 8});
    g.translate(-middle.x, -bounds.max.y, back - depth / 2);
    return paint(g, color);
  }));
  // SVG y points down: a half turn plus a mirror would flip the art, so mirror y and reverse the faces.
  geometry.scale(1, -1, 1);
  const p = geometry.attributes;
  for (const a of [p.position, p.normal, p.color, p.uv])
    for (let i = 0; i < a.count; i += 3)
      for (let k = 0; k < a.itemSize; k++) {
        const t = a.getComponent(i, k);
        a.setComponent(i, k, a.getComponent(i + 1, k));
        a.setComponent(i + 1, k, t);
      }
  const m = mesh(geometry, '#fff');
  m.material.vertexColors = true;
  return m;
}

const homes = [];
for (let i = 0; i < 8; i++) {
  const m = solid(parts.get('b' + (i + 1)), 120, .15);
  const k = i - 3.5, side = Math.sign(k);
  homes.push({
    m,
    // A gently curved street, and the same street opened around the piano.
    street: [k * 182, k * k * 14 - 120, -k * .07],
    open: [side * (330 + (Math.abs(k) - .5) * 175), -260 + (Math.abs(k) - .5) * 190, -side * (.3 + Math.abs(k) * .11)],
  });
}

// Quiet surroundings in pale colours, all in one mesh, so the eight main buildings stay in focus.
const bits = [];
const put = (geometry, color, x, y, z, turn = 0) => {
  const g = geometry.index ? geometry.toNonIndexed() : geometry;
  bits.push(paint(g.rotateY(turn).translate(x, y, z), new THREE.Color(color)));
};
let seed = 7;
const random = () => (seed = seed * 16807 % 2147483647) / 2147483647;
const pick = list => list[Math.floor(random() * list.length)];

for (const [x, z, w, h] of [[-1500, -1900, 900, 260], [-500, -2100, 800, 330], [500, -2000, 900, 250], [1500, -1900, 950, 320]])
  put(new THREE.SphereGeometry(1, 40, 20).scale(w, h, 320), pick(['#c4d8a6', '#cfe0b2', '#bcd2a4']), x, 0, z);

const tree = (x, z, size = .8 + random() * .5) => {
  const green = pick(['#8fb98a', '#a3c691', '#86b39a', '#b5cf95']);
  put(new THREE.CylinderGeometry(5 * size, 7 * size, 44 * size, 8), '#b08a68', x, 22 * size, z);
  if (random() < .35) put(new THREE.ConeGeometry(34 * size, 110 * size, 12), green, x, 90 * size, z);
  else {
    put(new THREE.IcosahedronGeometry(36 * size, 2), green, x, 72 * size, z);
    put(new THREE.IcosahedronGeometry(24 * size, 2), green, x + 20 * size, 54 * size, z + 8);
  }
};
const house = (x, z) => {
  const w = 90 + random() * 60, floors = 1 + Math.floor(random() * 3), h = 40 + floors * 38, turn = -x * .00025;
  const at = (geometry, color, dx, y, dz) => put(geometry.translate(dx, 0, dz), color, x, y, z, turn);
  at(new THREE.BoxGeometry(w, h, 90), pick(['#dcd6dd', '#d3dfe2', '#e6dfcb', '#d6e0d0', '#e2d3cc']), 0, h / 2, 0);
  if (random() < .6) at(new THREE.ConeGeometry(.71, 1, 4).rotateY(Math.PI / 4).scale(w + 12, 44, 102), pick(['#cfaea4', '#b7bfd0', '#c4b79c']), 0, h + 22, 0);
  else at(new THREE.BoxGeometry(w + 8, 8, 98), '#c9cdd2', 0, h + 4, 0);
  for (let f = 0; f < floors; f++) for (const dx of [-w * .27, 0, w * .27])
    at(new THREE.BoxGeometry(15, 20, 2), '#b4cdd9', dx, 44 + f * 38, 45.5);
};
for (let row = 0; row < 3; row++)
  for (let x = -1500 - row * 250; x <= 1500 + row * 250; x += 165 + random() * 45) {
    const z = -500 - row * 270 + x * x * .00012;
    // A small park behind the piano instead of houses.
    if (row === 0 && Math.abs(x) < 190) continue;
    house(x, z);
    if (random() < .7) tree(x + 88, z + 60);
  }
for (const [x, z] of [[-150, -470], [-70, -540], [20, -480], [95, -560], [160, -460], [-1040, -210], [-1130, -60], [-1010, 60], [1030, -230], [1140, -90], [1020, 40]]) tree(x, z);

// One road in front of the town, bending with the street.
const bend = x => 300 + x * x * .00042;
const ribbon = (width, color, y) => {
  const g = new THREE.PlaneGeometry(3400, width, 80, 1).rotateX(-Math.PI / 2), p = g.attributes.position;
  for (let i = 0; i < p.count; i++) p.setZ(i, p.getZ(i) + bend(p.getX(i)));
  put(g, color, 0, y, 0);
};
ribbon(190, '#ebe6d8', 1);
ribbon(132, '#bfc3ca', 2);
for (let x = -1230; x <= 1230; x += 82) if (Math.abs(x) > 100) put(new THREE.BoxGeometry(40, 1, 5), '#f7f5ee', x, 2.5, bend(x), -x * .00084);
for (let x = -60; x <= 60; x += 24) put(new THREE.BoxGeometry(12, 1, 104), '#f7f5ee', x, 2.5, bend(x));
for (const x of [-660, -270, 270, 660]) {
  const z = bend(x) - 82;
  put(new THREE.CylinderGeometry(2.5, 3.5, 130, 8), '#7d8794', x, 65, z);
  put(new THREE.SphereGeometry(10, 16, 12), '#fff3cf', x, 136, z);
}
for (const [x, side, color] of [[-470, 32, '#d9a7b4'], [400, -32, '#9dc3d6']]) {
  const at = (geometry, tint, dx, y, dz) => put(geometry.translate(dx, 0, dz), tint, x, y, bend(x) + side, -x * .00084);
  at(new THREE.BoxGeometry(92, 24, 42), color, 0, 23, 0);
  at(new THREE.BoxGeometry(50, 20, 36), '#dfeaf0', -4, 45, 0);
  for (const dx of [-28, 28]) at(new THREE.CylinderGeometry(10, 10, 46, 16).rotateX(Math.PI / 2), '#5d6470', dx, 11, 0);
}
mesh(mergeGeometries(bits), '#fff').material.vertexColors = true;

const [, ...air] = parts.get('sky');
const clouds = [[0], [1, 2], [4, 5], [6], [7, 9], [8, 10]].map((ids, i) => {
  const m = solid(ids.map(id => air[id]), 50, 8);
  m.position.set([-420, -760, -1180, 520, 60, 1050][i], [560, 900, 640, 700, 960, 860][i], -900 - i % 3 * 160);
  m.scale.setScalar(1.5);
  m.castShadow = false;
  return m;
});
const sunBall = new THREE.Mesh(new THREE.SphereGeometry(110, 40, 24), new THREE.MeshBasicMaterial({color: '#e6ac57', fog: false}));
sunBall.position.set(-820, 760, -1300);
scene.add(sunBall);

// Placeholder piano: the draft leaves this spot empty.
const piano = new THREE.Group();
scene.add(piano);
const outline = new THREE.Shape();
outline.moveTo(-95, 0).lineTo(95, 0).lineTo(95, 70).bezierCurveTo(95, 130, 40, 120, 20, 170)
  .bezierCurveTo(0, 225, -95, 225, -95, 150).closePath();
const slab = (depth, color, parent) => {
  const m = mesh(new THREE.ExtrudeGeometry(outline, {depth, bevelSize: 3, bevelThickness: 3, bevelSegments: 3}), color, parent);
  m.rotation.x = -Math.PI / 2;
  return m;
};
slab(34, '#ffffff', piano).position.y = 80;
slab(5, '#c98f5e', piano).position.y = 114;
const lid = new THREE.Group();
lid.position.set(-98, 122, 0);
lid.rotation.z = .75;
piano.add(lid);
slab(5, '#4671a5', lid).position.x = 98;
const box = (w, h, d, x, y, z, color) => mesh(new THREE.BoxGeometry(w, h, d), color, piano).position.set(x, y, z);
box(196, 16, 46, 0, 88, 22, '#c98f5e');
for (let i = 0; i < 14; i++) box(12, 6, 36, -84.5 + i * 13, 99, 22, '#ffffff');
for (const i of [0, 1, 3, 4, 5, 7, 8, 10, 11, 12]) box(7, 7, 22, -78 + i * 13, 104, 14, '#2b2b4a');
for (const [x, z] of [[-78, 0], [78, 0], [-55, -165]]) box(14, 80, 14, x, 40, z, '#c98f5e');
box(110, 10, 44, 0, 52, 110, '#bb5f7e');
for (const x of [-44, 44]) box(8, 50, 30, x, 25, 110, '#c98f5e');
piano.rotation.y = .45;

const beam = new THREE.Mesh(
  new THREE.CylinderGeometry(120, 290, 1100, 48, 1, true).translate(0, 550, 0),
  new THREE.ShaderMaterial({
    transparent: true, depthWrite: false, side: THREE.BackSide, uniforms: {power: {value: 0}},
    vertexShader: 'varying vec2 u;varying vec3 n,e;void main(){u=uv;vec4 p=modelViewMatrix*vec4(position,1.);n=normalMatrix*normal;e=-p.xyz;gl_Position=projectionMatrix*p;}',
    fragmentShader: 'uniform float power;varying vec2 u;varying vec3 n,e;void main(){float f=abs(dot(normalize(n),normalize(e)));gl_FragColor=vec4(1.,.98,.9,power*pow(f,1.6)*(1.-u.y)*.75);}',
  }));
scene.add(beam);
const lamp = new THREE.PointLight('#fff0c8', 0, 1400, 1);
lamp.position.set(0, 420, 120);
scene.add(lamp);

const notes = ['#bb5f7e', '#4671a5', '#eecf80', '#58a585', '#735f8f', '#39a8cf'].flatMap((color, i) => [0, 1].map(j => {
  const g = new THREE.Group(), head = mesh(new THREE.SphereGeometry(15, 20, 14), color, g);
  head.scale.set(1.25, .9, .8);
  head.rotation.z = .4;
  mesh(new THREE.BoxGeometry(4, 58, 4), color, g).position.set(15, 31, 0);
  mesh(new THREE.BoxGeometry(24, 8, 4), color, g).position.set(26, 55, 0);
  scene.add(g);
  return {g, phase: (i * 2 + j) / 12, angle: (i + j * 6) * 2.4};
}));

// Per scene: camera position and target, street opened, piano size, light, music.
const shots = [
  {eye: [-240, 270, 1430], at: [0, 165, 0], open: 0, piano: 0, light: 0, day: 1},
  {eye: [170, 300, 1130], at: [0, 135, -60], open: 1, piano: 1, light: 1, day: .8},
  {eye: [-240, 500, 1680], at: [0, 110, -60], open: 1, piano: 1, light: 0, day: .72},
  {eye: [280, 130, 1330], at: [0, 185, 0], open: 0, piano: 0, light: 0, day: .85},
];
const mix = THREE.MathUtils.lerp, current = structuredClone(shots[0]);
function step(dt, time) {
  if (still) time = 0;
  const shot = shots[document.body.dataset.scene], k = still ? 1 : 1 - Math.exp(-dt * 1.9);
  for (const key of ['open', 'piano', 'light', 'day']) current[key] = mix(current[key], shot[key], k);
  for (const key of ['eye', 'at']) current[key] = current[key].map((v, i) => mix(v, shot[key][i], k));
  const sway = still ? 0 : Math.sin(time * .25) * 60;
  camera.position.set((current.eye[0] + sway) * far, current.eye[1] * far, current.eye[2] * far);
  camera.lookAt(...current.at);
  ambient.intensity = 2.1 * current.day;
  sun.intensity = 2 * current.day;
  lamp.intensity = current.light * 260;
  beam.material.uniforms.power.value = current.light;
  beam.visible = current.light > .01;
  piano.visible = current.piano > .01;
  piano.scale.setScalar(current.piano * 1.25);
  const playing = still ? 0 : Math.max(shot.day === 1 ? 1 : 0, current.light);
  homes.forEach(({m, street, open}, i) => {
    const [x, z, turn] = street.map((v, j) => mix(v, open[j], current.open));
    m.position.set(x, 0, z);
    m.rotation.y = turn;
    const beat = Math.max(0, Math.sin(time * 5 - i * .55)) * playing;
    m.scale.set(1 - beat * .015, 1 + beat * .045, 1);
  });
  clouds.forEach((m, i) => { m.position.x += still ? 0 : dt * (6 + i * 2); if (m.position.x > 1900) m.position.x = -1900; });
  for (const {g, phase, angle} of notes) {
    const t = (phase + time * .09) % 1, r = 130 + t * 170;
    g.position.set(Math.cos(angle + time * .3) * r, 170 + t * 560, Math.sin(angle + time * .3) * r - 40);
    g.rotation.y = Math.sin(time + angle) * .5;
    const size = current.light * Math.sin(t * Math.PI) * 1.1;
    g.visible = size > .05;
    g.scale.setScalar(size);
  }
}
// Tall screens need more distance to keep the whole street in view, so the fog moves back too.
let far = 1;
function fit() {
  renderer.setSize(innerWidth, innerHeight, false);
  camera.aspect = innerWidth / innerHeight;
  far = Math.max(1, 1.6 / camera.aspect);
  Object.assign(scene.fog, {near: 1700 * far, far: 4600 * far});
  camera.far = 8000 * far;
  camera.updateProjectionMatrix();
}
addEventListener('resize', fit);
fit();
let last = performance.now();
const started = last;
renderer.setAnimationLoop(now => {
  step(Math.min(.05, (now - last) / 1000), (now - started) / 1000);
  last = now;
  renderer.render(scene, camera);
});
town.append(renderer.domElement);
