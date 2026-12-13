// Decode a (possibly meshopt-compressed / quantized) GLB into flat
// binary arrays for the Python navmesh pipeline
// (app/navigation/build.py). Usage:
//   node decode_glb.mjs <input.glb> <output-dir>
// Writes manifest.json + per-layer .pos.f32 / .col.u8 / .idx.u32 with
// node transforms applied (scene coordinates).
//
// @gltf-transform + meshoptimizer are resolved from
// $POKEBIO_GLTF_NODE_MODULES (a node_modules directory), falling back
// to this script's own resolution context.
import fs from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

const [input, outDir] = process.argv.slice(2);
if (!input || !outDir) {
  console.error('usage: node decode_glb.mjs <input.glb> <output-dir>');
  process.exit(2);
}

async function loadModule(name) {
  const base = process.env.POKEBIO_GLTF_NODE_MODULES;
  if (base) {
    const pkgDir = path.join(base, name);
    const pkg = JSON.parse(
      fs.readFileSync(path.join(pkgDir, 'package.json'), 'utf8'));
    const entry = pkg.exports?.['.']?.import || pkg.exports?.['.']?.default
      || pkg.module || pkg.main || 'index.js';
    return import(pathToFileURL(path.join(pkgDir, entry)).href);
  }
  return import(name);
}

const { NodeIO } = await loadModule('@gltf-transform/core');
const { ALL_EXTENSIONS } = await loadModule('@gltf-transform/extensions');
const { MeshoptDecoder } = await loadModule('meshoptimizer');
await MeshoptDecoder.ready;

const io = new NodeIO().registerExtensions(ALL_EXTENSIONS)
  .registerDependencies({ 'meshopt.decoder': MeshoptDecoder });
const doc = await io.read(input);
fs.mkdirSync(outDir, { recursive: true });

function applyMatrix(pos, m) {
  // Column-major 4x4 (glTF convention), positions are xyz triples.
  const out = new Float32Array(pos.length);
  for (let i = 0; i < pos.length; i += 3) {
    const x = pos[i], y = pos[i + 1], z = pos[i + 2];
    out[i] = m[0] * x + m[4] * y + m[8] * z + m[12];
    out[i + 1] = m[1] * x + m[5] * y + m[9] * z + m[13];
    out[i + 2] = m[2] * x + m[6] * y + m[10] * z + m[14];
  }
  return out;
}

const manifest = [];
let layerIndex = 0;
for (const node of doc.getRoot().listNodes()) {
  const mesh = node.getMesh();
  if (!mesh) continue;
  const matrix = node.getWorldMatrix();
  for (const prim of mesh.listPrimitives()) {
    const name = (node.getName() || `layer${layerIndex}`)
      .replace(/[^A-Za-z0-9_-]/g, '_');
    const posAttr = prim.getAttribute('POSITION');
    const rawPos = posAttr.getArray();
    // Dequantize normalized integer positions to floats in [-1, 1];
    // the node world matrix carries the dequantization scale/offset.
    let pos;
    if (rawPos instanceof Int16Array || rawPos instanceof Int8Array) {
      const max = rawPos instanceof Int16Array ? 32767 : 127;
      pos = new Float32Array(rawPos.length);
      for (let i = 0; i < rawPos.length; i++) {
        pos[i] = Math.max(rawPos[i] / max, -1);
      }
    } else if (rawPos instanceof Uint16Array || rawPos instanceof Uint8Array) {
      const max = rawPos instanceof Uint16Array ? 65535 : 255;
      pos = new Float32Array(rawPos.length);
      for (let i = 0; i < rawPos.length; i++) pos[i] = rawPos[i] / max;
    } else {
      pos = Float32Array.from(rawPos);
    }
    pos = applyMatrix(pos, matrix);

    const base = `${layerIndex}-${name}`;
    fs.writeFileSync(path.join(outDir, `${base}.pos.f32`),
      Buffer.from(pos.buffer, pos.byteOffset, pos.byteLength));

    let colorsFile = null;
    const colAttr = prim.getAttribute('COLOR_0');
    if (colAttr) {
      const rawCol = colAttr.getArray();
      let col;
      if (rawCol instanceof Uint8Array) {
        col = rawCol.length % 4 === 0 ? rawCol : (() => {
          const rgba = new Uint8Array((rawCol.length / 3) * 4);
          for (let i = 0, j = 0; i < rawCol.length; i += 3, j += 4) {
            rgba.set(rawCol.subarray(i, i + 3), j);
            rgba[j + 3] = 255;
          }
          return rgba;
        })();
      } else {
        const comps = rawCol.length / posAttr.getCount();
        col = new Uint8Array(posAttr.getCount() * 4);
        for (let i = 0; i < posAttr.getCount(); i++) {
          for (let c = 0; c < 3; c++) {
            col[i * 4 + c] = Math.round(
              Math.min(1, Math.max(0, rawCol[i * comps + c])) * 255);
          }
          col[i * 4 + 3] = 255;
        }
      }
      colorsFile = `${base}.col.u8`;
      fs.writeFileSync(path.join(outDir, colorsFile),
        Buffer.from(col.buffer, col.byteOffset, col.byteLength));
    }

    const idxAttr = prim.getIndices();
    let idx;
    if (idxAttr) {
      idx = Uint32Array.from(idxAttr.getArray());
    } else {
      idx = new Uint32Array(posAttr.getCount());
      for (let i = 0; i < idx.length; i++) idx[i] = i;
    }
    fs.writeFileSync(path.join(outDir, `${base}.idx.u32`),
      Buffer.from(idx.buffer, idx.byteOffset, idx.byteLength));

    manifest.push({
      name: node.getName() || `layer${layerIndex}`,
      positions: `${base}.pos.f32`,
      colors: colorsFile,
      indices: `${base}.idx.u32`,
      vertices: posAttr.getCount(),
      triangles: idx.length / 3,
    });
    layerIndex++;
  }
}
fs.writeFileSync(path.join(outDir, 'manifest.json'),
  JSON.stringify(manifest, null, 1));
console.log(`decoded ${manifest.length} layer(s) from ${input}`);
