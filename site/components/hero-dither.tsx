'use client';

import { useEffect, useRef } from 'react';

const CELL = 2;
const vertex = 'attribute vec2 p;void main(){gl_Position=vec4(p,0.,1.);}';
const fragment = `precision mediump float;
uniform vec2 res;uniform float cell;uniform vec4 field;uniform vec3 bg;uniform vec3 ink;
uniform vec4 rects[4];uniform float pads[4];uniform int count;uniform float fade;
float b2(vec2 a){a=floor(a);return fract(a.x/2.+a.y*a.y*.75);}
float b4(vec2 a){return b2(.5*a)*.25+b2(a);}
float b8(vec2 a){return b4(.5*a)*.25+b2(a);}
void main(){
  vec2 px=gl_FragCoord.xy;vec2 c=vec2(px.x,res.y-px.y)*cell;
  float v=field.w*pow(clamp(1.-distance(c,field.xy)/field.z,0.,1.),2.2);
  for(int i=0;i<4;i++){if(i>=count)break;vec4 r=rects[i];vec2 q=abs(c-r.xy)-r.zw;
    v*=smoothstep(0.,pads[i],length(max(q,0.))+min(max(q.x,q.y),0.));}
  v*=smoothstep(0.,fade,res.y*cell-c.y);
  gl_FragColor=vec4(mix(bg,ink,step(b8(px)+.001,v)),1.);
}`;

const rgb = (value: string) => (value.match(/[\d.]+/g) ?? ['0', '0', '0']).slice(0, 3).map((n) => Number(n) / 255);

export function HeroDither() {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const canvas = ref.current!;
    const gl = canvas.getContext('webgl', { antialias: false, alpha: false, powerPreference: 'low-power' });
    if (!gl) return;
    const shader = (type: number, source: string) => {
      const item = gl.createShader(type)!;
      gl.shaderSource(item, source);
      gl.compileShader(item);
      return item;
    };
    const program = gl.createProgram()!;
    gl.attachShader(program, shader(gl.VERTEX_SHADER, vertex));
    gl.attachShader(program, shader(gl.FRAGMENT_SHADER, fragment));
    gl.linkProgram(program);
    gl.useProgram(program);
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
    const at = gl.getAttribLocation(program, 'p');
    gl.enableVertexAttribArray(at);
    gl.vertexAttribPointer(at, 2, gl.FLOAT, false, 0, 0);
    const u = (name: string) => gl.getUniformLocation(program, name);
    const section = canvas.closest('section')!;

    const draw = () => {
      const box = canvas.getBoundingClientRect();
      if (!box.width) return;
      canvas.width = Math.ceil(box.width / CELL);
      canvas.height = Math.ceil(box.height / CELL);
      gl.viewport(0, 0, canvas.width, canvas.height);
      const local = (el: Element | null | undefined, grow: number) => {
        const r = el?.getBoundingClientRect();
        return r && r.width ? [r.left - box.left + r.width / 2, r.top - box.top + r.height / 2, r.width / 2 + grow, r.height / 2 + grow] : null;
      };
      const hub = [...section.querySelectorAll('.swb-cell-hub')].find((el) => el.getBoundingClientRect().width);
      const center = local(hub, 0) ?? [box.width * .7, box.height / 2, 0, 0];
      const rects = new Float32Array(16), pads = new Float32Array(4);
      let count = 0;
      for (const el of [section.querySelector('.swb-hero-copy'), section.querySelector('.swb-hero-controls')]) {
        const r = local(el, 24);
        if (!r) continue;
        rects.set(r, count * 4);
        pads[count++] = 90;
      }
      const style = getComputedStyle(document.body), bg = rgb(style.backgroundColor), fg = rgb(style.color);
      gl.uniform2f(u('res'), canvas.width, canvas.height);
      gl.uniform1f(u('cell'), CELL);
      gl.uniform4f(u('field'), center[0], center[1], Math.min(700, Math.max(360, innerWidth * .32)), .2);
      gl.uniform3fv(u('bg'), bg);
      gl.uniform3fv(u('ink'), bg.map((b, i) => b + (fg[i] - b) * .06));
      gl.uniform4fv(u('rects'), rects);
      gl.uniform1fv(u('pads'), pads);
      gl.uniform1i(u('count'), count);
      gl.uniform1f(u('fade'), 140);
      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    };

    let frame = 0;
    const schedule = () => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(draw);
    };
    const sizes = new ResizeObserver(schedule);
    sizes.observe(canvas);
    sizes.observe(section);
    const theme = new MutationObserver(schedule);
    theme.observe(document.documentElement, { attributes: true, attributeFilter: ['class', 'style'] });
    schedule();
    return () => {
      cancelAnimationFrame(frame);
      sizes.disconnect();
      theme.disconnect();
    };
  }, []);
  return <canvas ref={ref} className="swb-hero-dither" aria-hidden="true" />;
}
