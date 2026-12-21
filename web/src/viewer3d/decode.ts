/** Mesh payload decoding, ported from src/viewer/viewer.js. */

export type MeshArrayType = Float32ArrayConstructor | Uint32ArrayConstructor;

/** Base64 -> typed array. The payload is little-endian, as are the typed arrays of every browser platform. */
export function decodeBase64(b64: string, ArrayType: Float32ArrayConstructor): Float32Array;
export function decodeBase64(b64: string, ArrayType: Uint32ArrayConstructor): Uint32Array;
export function decodeBase64(b64: string, ArrayType: MeshArrayType): Float32Array | Uint32Array {
  const binary = atob(b64);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
  if (bytes.length % ArrayType.BYTES_PER_ELEMENT !== 0) throw new Error("mesh payload has a partial element");
  return new ArrayType(bytes.buffer);
}

/** A part's decoded mesh: whole vertices, whole triangles, finite positions and every index on a vertex. */
export interface DecodedMesh {
  positions: Float32Array;
  indices: Uint32Array;
}

/** Decodes and checks a part's mesh; throws on any payload that cannot be drawn as given. */
export function decodeMesh(positionsB64: string, indicesB64: string): DecodedMesh {
  const positions = decodeBase64(positionsB64, Float32Array);
  const indices = decodeBase64(indicesB64, Uint32Array);
  if (positions.length % 3 !== 0 || indices.length % 3 !== 0) throw new Error("mesh payload is not whole triangles");
  if (!positions.every(Number.isFinite)) throw new Error("mesh payload has a non-finite position");
  const vertices = positions.length / 3;
  if (indices.some((index) => index >= vertices)) throw new Error("mesh payload indexes a missing vertex");
  return { positions, indices };
}
