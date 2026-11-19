import { useEffect, useRef } from 'react'

// Full-screen sky and sea, drawn by one fragment shader: a cloudy sky, and an open sea whose waves
// reflect that sky. No textures or video, so it works offline.
const VERTEX = `
attribute vec2 aPos;
void main() { gl_Position = vec4(aPos, 0.0, 1.0); }
`

const FRAGMENT = `
precision highp float;
uniform vec2 uRes;
uniform float uTime;

// Sun high and ahead, just above the frame: its glitter lands on the water, its disc stays out of the text.
const vec3 SUN = vec3(0.35, 0.62, -0.7);

float hash(vec2 p) {
  p = fract(p * vec2(123.34, 456.21));
  p += dot(p, p + 45.32);
  return fract(p.x * p.y);
}

float noise(vec2 p) {
  vec2 i = floor(p);
  vec2 f = fract(p);
  vec2 u = f * f * (3.0 - 2.0 * f);
  return mix(mix(hash(i), hash(i + vec2(1.0, 0.0)), u.x), mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0, 1.0)), u.x), u.y);
}

float fbm(vec2 p) {
  float v = 0.0;
  float a = 0.5;
  mat2 m = mat2(1.6, 1.2, -1.2, 1.6);
  for (int i = 0; i < 5; i++) {
    v += a * noise(p);
    p = m * p;
    a *= 0.5;
  }
  return v;
}

// Long swell plus ridged chop. detail fades the chop out with distance to avoid shimmer.
float waves(vec2 p, float t, float detail) {
  float h = 0.0;
  h += 0.34 * sin(dot(p, vec2(0.96, 0.29)) * 0.19 + t * 0.85);
  h += 0.22 * sin(dot(p, vec2(0.76, -0.65)) * 0.29 + t * 1.05);
  h += 0.14 * sin(dot(p, vec2(-0.37, 0.93)) * 0.47 + t * 1.35);
  float amp = 0.16;
  float freq = 0.55;
  mat2 m = mat2(1.6, 1.2, -1.2, 1.6);
  vec2 q = p;
  for (int i = 0; i < 4; i++) {
    float n = noise(q * freq + vec2(t * 0.3 * float(i + 1), t * 0.18));
    h += amp * detail * (1.0 - abs(n * 2.0 - 1.0));
    q = m * q;
    amp *= 0.5;
  }
  return h;
}

vec3 skyBase(vec3 d) {
  float y = max(d.y, 0.0);
  vec3 col = mix(vec3(0.76, 0.88, 0.96), vec3(0.16, 0.45, 0.82), pow(y, 0.5));
  float s = max(dot(d, normalize(SUN)), 0.0);
  col += vec3(1.0, 0.97, 0.9) * pow(s, 12.0) * 0.22;
  return col;
}

vec3 sky(vec3 d, float t) {
  vec3 col = skyBase(d);
  if (d.y > 0.0) {
    vec2 uv = d.xz / (d.y + 0.08) * 0.75 + vec2(t * 0.015, t * 0.005);
    float base = fbm(uv);
    float c = smoothstep(0.36, 0.66, base);
    // Lit tops, greyer bellies: sample the cloud a little towards the sun.
    float shade = smoothstep(0.0, 0.25, base - fbm(uv + normalize(SUN.xz) * 0.08));
    vec3 cloud = mix(vec3(1.0, 1.0, 0.99), vec3(0.66, 0.73, 0.82), shade * 0.8);
    col = mix(col, cloud, c * 0.95 * smoothstep(0.04, 0.3, d.y));
  }
  return col;
}

void main() {
  vec2 uv = (gl_FragCoord.xy - 0.5 * uRes) / uRes.y;
  float t = uTime;
  vec3 ro = vec3(0.0, 3.2, 0.0);
  // Horizon a little below the middle, so the headline sits in the sky.
  vec3 d = normalize(vec3(uv.x, uv.y + 0.2, -1.5));
  vec3 haze = vec3(0.62, 0.78, 0.9);

  vec3 col;
  if (d.y >= 0.0) {
    col = sky(d, t);
    col = mix(col, haze, exp(-d.y * 40.0) * 0.7);
  } else {
    float dist = -ro.y / d.y;
    vec3 p = ro + d * dist;
    float detail = clamp(1.0 - dist / 140.0, 0.0, 1.0);
    float e = 0.03 + dist * 0.003;
    float h = waves(p.xz, t, detail);
    vec3 n = normalize(vec3(h - waves(p.xz + vec2(e, 0.0), t, detail), e, h - waves(p.xz + vec2(0.0, e), t, detail)));
    n = normalize(mix(n, vec3(0.0, 1.0, 0.0), clamp(dist / 260.0, 0.0, 0.85)));

    vec3 r = reflect(d, n);
    r.y = abs(r.y);
    float fres = pow(clamp(1.0 - dot(n, -d), 0.0, 1.0), 3.0) * 0.7 + 0.04;
    vec3 deep = vec3(0.02, 0.17, 0.36);
    vec3 shallow = vec3(0.07, 0.38, 0.60);
    vec3 body = mix(deep, shallow, clamp(h * 0.9 + 0.35, 0.0, 1.0));
    col = mix(body, sky(r, t), fres);
    col += vec3(1.0, 0.96, 0.88) * pow(max(dot(r, normalize(SUN)), 0.0), 180.0) * 1.4;
    col = mix(col, haze, (1.0 - exp(-dist * 0.0045)) * 0.85);
  }

  gl_FragColor = vec4(pow(col, vec3(0.95)), 1.0);
}
`

function compile(gl: WebGLRenderingContext, type: number, source: string): WebGLShader | null {
  const shader = gl.createShader(type)
  if (!shader) return null
  gl.shaderSource(shader, source)
  gl.compileShader(shader)
  if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
    console.error(gl.getShaderInfoLog(shader))
    return null
  }
  return shader
}

/** Animated sky and sea. Renders only while `active`; a single still frame when motion is reduced. */
export function SeaCanvas({ active, reduced }: { active: boolean; reduced: boolean }) {
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const activeRef = useRef(active)
  activeRef.current = active

  useEffect(() => {
    const canvas = canvasRef.current
    const gl = canvas?.getContext('webgl', { antialias: false, alpha: false })
    if (!canvas || !gl) return

    const vs = compile(gl, gl.VERTEX_SHADER, VERTEX)
    const fs = compile(gl, gl.FRAGMENT_SHADER, FRAGMENT)
    const program = gl.createProgram()
    if (!vs || !fs || !program) return
    gl.attachShader(program, vs)
    gl.attachShader(program, fs)
    gl.linkProgram(program)
    gl.useProgram(program)

    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer())
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW)
    const aPos = gl.getAttribLocation(program, 'aPos')
    gl.enableVertexAttribArray(aPos)
    gl.vertexAttribPointer(aPos, 2, gl.FLOAT, false, 0, 0)
    const uRes = gl.getUniformLocation(program, 'uRes')
    const uTime = gl.getUniformLocation(program, 'uTime')

    // shortcut: fixed 0.6 render scale keeps it smooth on laptops; raise it if the sea looks soft on big screens.
    const scale = 0.6
    const resize = (): void => {
      canvas.width = Math.round(canvas.clientWidth * scale)
      canvas.height = Math.round(canvas.clientHeight * scale)
      gl.viewport(0, 0, canvas.width, canvas.height)
    }
    resize()
    window.addEventListener('resize', resize)

    const started = performance.now()
    let frame = 0
    const draw = (now: number): void => {
      if (activeRef.current || reduced) {
        gl.uniform2f(uRes, canvas.width, canvas.height)
        gl.uniform1f(uTime, reduced ? 8 : (now - started) / 1000 + 8)
        gl.drawArrays(gl.TRIANGLES, 0, 3)
      }
      if (!reduced) frame = requestAnimationFrame(draw)
    }
    frame = requestAnimationFrame(draw)

    return () => {
      cancelAnimationFrame(frame)
      window.removeEventListener('resize', resize)
    }
  }, [reduced])

  return <canvas ref={canvasRef} className="ocean-sea" />
}
