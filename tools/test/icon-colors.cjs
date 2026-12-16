// Same prerequisites as navigation.cjs. Optional argument: an unmodified dist/.
const assert = require('node:assert/strict');
const {join, resolve} = require('node:path');
const {pathToFileURL} = require('node:url');
const {chromium} = require('playwright');

const dist = resolve(__dirname, '../../app/dist');
const errors = [];

// Supply a synthetic app list and cached image data. No TV or network needed.
function fixture() {
	const launchPoints = Array.from({length: 6}, (_, i) => ({id: 'demo.' + i, title: 'Demo ' + i, icon: '/demo/' + i}));
	window.PalmServiceBridge = class {
		call(uri, params) {
			const list = (JSON.parse(params).command || '').includes('listLaunchPoints');
			this.onservicecallback(JSON.stringify(list ? {stdoutString: JSON.stringify({launchPoints})} : {}));
		}
	};
	localStorage.setItem('launcher-config-v2', JSON.stringify({
		appIds: launchPoints.map(p => p.id), useHomebrew: true, onboarded: true,
		wallpaper: 'none', videoWallpaper: false, showWeather: false, showRecents: false
	}));
	const icons = {};
	for (const {icon} of launchPoints) {
		// Moving a rectangle changes the art without changing the URI length.
		const x = icon === '/demo/0' && localStorage.colored ? 1 : 5;
		const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16">
			<rect x="${x}" y="8" width="1" height="1" fill="#123456"/>
			<rect x="8" y="1" width="1" height="1" fill="#abcdef" opacity="${localStorage.probe || '0.000'}"/>
			<rect x="14" y="8" width="1" height="1" fill="#fedcba" opacity="${localStorage.probe ? 1 : 0}"/></svg>`;
		icons[icon] = 'data:image/svg+xml;base64,' + btoa(svg);
	}
	localStorage.setItem('launcher-icon-cache-v1', JSON.stringify(icons));

	window.counts = {reads: 0, writes: 0};
	const read = CanvasRenderingContext2D.prototype.getImageData;
	CanvasRenderingContext2D.prototype.getImageData = function (...args) {
		if (this.canvas.width === 16 && this.canvas.height === 16) {
			window.counts.reads++;
			if (localStorage.blockCanvas) throw new Error('Canvas unavailable');
		}
		return read.apply(this, args);
	};
	const write = Storage.prototype.setItem;
	Storage.prototype.setItem = function (key, value) {
		if (key.startsWith('launcher-icon-colors-')) {
			window.counts.writes++;
			if (localStorage.full) throw new Error('Quota exceeded');
		}
		return write.call(this, key, value);
	};
	window.addEventListener('lumen-apps-ready', event => {
		window.counts.plain = !!event.detail?.plain;
		window.counts.complete = [...document.querySelectorAll('.tile__image')].every(image => image.complete);
		// Check at the end of event dispatch, without a timing threshold.
		queueMicrotask(() => { window.counts.immediate = !document.documentElement.classList.contains('lumen-starting'); });
	}, {once: true});
}

async function measure(browser, build, baseline) {
	const page = await browser.newPage();
	page.setDefaultTimeout(6000);
	page.on('pageerror', e => errors.push(e.message));
	await page.route(/^https?:/, route => route.abort());
	await page.addInitScript(fixture);
	async function load() {
		await page.goto(pathToFileURL(join(build, 'index.html')).href);
		await page.waitForFunction(() => window.counts.immediate !== undefined && !document.documentElement.classList.contains('lumen-starting'));
		assert.equal(await page.locator('.row .tile__image--icon').count(), 6);
		return page.evaluate(() => ({
			...window.counts,
			color: document.querySelector('.row .tile__box').style.backgroundColor
		}));
	}
	const cold = await load();
	const warm = await load();
	console.log(baseline ? 'Baseline' : 'Current', {cold, warm});
	if (!baseline) {
		assert.deepEqual([cold.reads, cold.writes, warm.reads, warm.writes], [6, 1, 0, 0]);
		assert.equal(cold.color, warm.color);
		assert.ok(cold.plain && warm.plain);
		assert.equal(warm.immediate, warm.complete);
		await page.evaluate(() => { localStorage.colored = '1'; });
		const changed = await load();
		assert.equal(changed.reads, 1);
		assert.equal(changed.color, 'rgb(18, 52, 86)');
		assert.equal((await load()).reads, 0);
		await page.evaluate(() => {
			const key = 'launcher-icon-colors-v2';
			const cached = JSON.parse(localStorage.getItem(key));
			cached['app:demo.0'][1] = 'invalid';
			localStorage.setItem(key, JSON.stringify(cached));
		});
		assert.equal((await load()).color, changed.color);

		// The first opaque probe wins. Alpha 200 falls through to the right edge.
		await page.evaluate(() => { localStorage.probe = '1.000'; });
		assert.equal((await load()).color, changed.color);
		await page.evaluate(() => { delete localStorage.colored; });
		assert.equal((await load()).color, 'rgb(171, 205, 239)');
		await page.evaluate(() => { localStorage.probe = '0.784'; });
		assert.equal((await load()).color, 'rgb(254, 220, 186)');

		// Failures must not poison the cache or prevent the app list from appearing.
		await page.evaluate(() => {
			delete localStorage.probe;
			localStorage.colored = '1';
			localStorage.setItem('launcher-icon-colors-v2', '{');
			localStorage.blockCanvas = '1';
		});
		const failed = await load();
		assert.equal(failed.reads, 6);
		assert.equal(failed.writes, 0);
		await page.evaluate(() => { delete localStorage.blockCanvas; localStorage.full = '1'; });
		assert.equal((await load()).color, changed.color);
		await page.evaluate(() => { delete localStorage.full; });
		assert.equal((await load()).reads, 6);
		assert.equal((await load()).reads, 0);
	}
	await page.close();
}

(async () => {
	const browser = await chromium.launch({channel: 'chrome'});
	try {
		if (process.argv[2]) await measure(browser, resolve(process.argv[2]), true);
		await measure(browser, dist, false);
		assert.deepEqual(errors, []);
	} finally {
		await browser.close();
	}
})().catch(error => { console.error(error); process.exitCode = 1; });
