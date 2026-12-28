const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const path = require('node:path');
const source = fs.readFileSync(path.join(__dirname, '../assets/lumen-startup.js'), 'utf8');
function setup() {
  let now = 0, poll, fallback, ready;
  const classes = new Set();
  const state = {images: [], video: null};
  const root = {classList: {add: c => classes.add(c), remove: c => classes.delete(c), contains: c => classes.has(c)}};
  vm.runInNewContext(source, {
    document: {documentElement: root, querySelectorAll: () => state.images, getElementById: () => state.video},
    window: {
      addEventListener(name, cb) { assert.equal(name, 'lumen-apps-ready'); ready = cb; },
      removeEventListener() { ready = undefined; }
    },
    Date: {now: () => now},
    setInterval(cb, ms) { assert.equal(ms, 100); poll = cb; return 1; },
    clearInterval() { poll = undefined; },
    setTimeout(cb, ms) { assert.equal(ms, 8000); fallback = cb; return 2; },
    clearTimeout() { fallback = undefined; }
  });
  return {
    state, classes, poll: () => poll(), ready: detail => ready({detail}),
    fallback: () => fallback(), time: value => {now = value;},
    shown() {
      assert(!classes.has('lumen-starting'));
      assert.equal(poll, undefined);
      assert.equal(ready, undefined);
      assert.equal(fallback, undefined);
    }
  };
}

// No extra poll or timeout if the background is ready or intentionally plain.
let t = setup();
t.classes.add('wp-image');
assert(t.classes.has('lumen-starting'));
t.ready(); t.shown();
t = setup(); t.ready({plain: true}); t.shown();
for (const plain of [false, true]) {
  t = setup();
  t.state.images = [{complete: true}, {complete: false}];
  t.ready({plain});
  t.classes.add('wp-image');
  t.poll(); assert(t.classes.has('lumen-starting'));
  t.state.images[1].complete = true;
  t.poll(); t.shown();
}
t = setup(); t.state.video = {readyState: 1}; t.ready({plain: false});
assert(t.classes.has('lumen-starting'));
t.state.video.readyState = 2; t.poll(); t.shown();
t = setup(); t.time(700); t.ready();
t.time(2699); t.poll(); assert(t.classes.has('lumen-starting'));
t.time(2700); t.poll(); t.shown();
t = setup(); t.fallback(); t.shown();
t = setup(); t.ready(); t.fallback(); t.shown();
console.log('Plain, image and video startup, pending icons, timeouts and cleanup passed');
