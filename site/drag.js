// The hero's window: drag it, or use the arrow keys, to move it from the laptop (0) to the tablet (1).
const stage = document.getElementById('stage'), slider = document.getElementById('window'), hint = document.getElementById('hint');
let at = 0, grabbed = null, gliding = 0;
function place(p) {
  at = Math.min(1, Math.max(0, p));
  stage.style.setProperty('--p', at);
  slider.setAttribute('aria-valuenow', Math.round(at * 100));
  slider.setAttribute('aria-valuetext', at < .3 ? 'On the laptop' : at > .95 ? 'On the tablet' : 'Across both screens');
  if (at === 1) hint.textContent = 'That is the whole idea. Now try it with a real one.';
}
for (const el of stage.querySelectorAll('.window')) {
  el.onpointerdown = e => { cancelAnimationFrame(gliding); grabbed = { x: e.clientX, at }; el.setPointerCapture(e.pointerId); };
  el.onpointermove = e => { if (grabbed) place(grabbed.at + (e.clientX - grabbed.x) / (stage.clientWidth * .53)); };
  el.onpointerup = el.onpointercancel = () => { grabbed = null; };
}
slider.onkeydown = e => {
  const to = { ArrowLeft: at - .1, ArrowDown: at - .1, ArrowRight: at + .1, ArrowUp: at + .1, Home: 0, End: 1 }[e.key];
  if (to === undefined) return;
  e.preventDefault(); cancelAnimationFrame(gliding); place(to);
};
// On arrival it glides halfway over once, to show that it can lie on both.
const half = .72;
if (matchMedia('(prefers-reduced-motion: reduce)').matches) place(half);
else {
  let start;
  const step = now => {
    start ??= now + 500;
    const t = Math.min(1, Math.max(0, (now - start) / 1400));
    place(half * (1 - (1 - t) ** 3));
    if (t < 1) gliding = requestAnimationFrame(step);
  };
  gliding = requestAnimationFrame(step);
}
