// Run after rebuilding app/. Requires Chrome and Playwright (test only):
// npm install --prefix tools --no-save --package-lock=false playwright
// node tools/test/navigation.cjs [optional path to an unmodified dist/]
const assert = require('node:assert/strict');
const {join, resolve} = require('node:path');
const {pathToFileURL} = require('node:url');
const {chromium} = require('playwright');

const dist = resolve(__dirname, '../../app/dist');
const appIds = ['youtube.leanback.v4', 'netflix', 'amazon', 'cdp-30', 'com.webos.app.browser',
	'com.webos.app.discovery', 'com.webos.app.mediadiscovery', 'org.webosbrew.hbchannel'];
const errors = [];

async function open(browser, build, overrides = {}, time) {
	const page = await browser.newPage({viewport: {width: 1920, height: 1080}, timezoneId: 'UTC'});
	if (time) await page.clock.install({time: new Date(time)});
	page.setDefaultTimeout(6000);
	page.on('pageerror', e => errors.push(e.message));
	await page.route(/^https?:/, route => route.abort());
	await page.addInitScript(config => {
		localStorage.setItem('launcher-config-v2', JSON.stringify(config));
		const format = Date.prototype.toLocaleDateString;
		window.dateCalls = 0;
		Date.prototype.toLocaleDateString = function (...args) {
			window.dateCalls++;
			return format.apply(this, args);
		};
	}, {appIds, appsPerRow: 6, onboarded: true, language: 'en', clockFormat: '24h',
		useHomebrew: false, liveGlass: false, showWeather: false, wallpaper: 'none', ...overrides});
	await page.goto(pathToFileURL(join(build, 'index.html')).href);
	await page.locator(overrides.onboarded === false ? '.slist__row' : '.row .tile').first().waitFor();
	return page;
}

// Flush Preact for every input and check the actual tile, without waiting for
// paint or measuring the automation round trip. Timings are informational.
async function arrows(rounds) {
	const tiles = document.querySelector('.row').querySelectorAll('.tile');
	const calls = window.dateCalls;
	const start = performance.now();
	for (let i = 0; i < rounds; i++) {
		for (const keyCode of [39, 37]) {
			for (let step = 1; step < tiles.length; step++) {
				window.dispatchEvent(new KeyboardEvent('keydown', {keyCode, cancelable: true}));
				await Promise.resolve();
				const index = keyCode === 39 ? step : tiles.length - 1 - step;
				if (!tiles[index].classList.contains('tile--focused')) throw Error('Missed tile ' + index);
			}
		}
	}
	return {ms: performance.now() - start, dateCalls: window.dateCalls - calls};
}

const focused = page => page.locator('.row .tile--focused .tile__label').textContent();
const highlight = page => page.locator('.row').first().evaluate(row => row.style.getPropertyValue('--sel-x'));

async function engage(page) {
	assert.equal(await page.locator('.row .tile').count(), appIds.length);
	await page.keyboard.press('ArrowRight');
	assert.equal(await focused(page), 'YouTube');
}

async function benchmark(browser) {
	const current = await open(browser, dist);
	const pages = [current];
	if (process.argv[2]) pages.unshift(await open(browser, resolve(process.argv[2])));
	const results = new Map();
	for (const page of pages) {
		await engage(page);
		await page.evaluate(arrows, 8);
		results.set(page, []);
	}
	for (let i = 0; i < 10; i++) {
		for (const page of pages) results.get(page).push(await page.evaluate(arrows, 40));
		pages.reverse();
	}
	for (const [page, runs] of results) {
		const ms = runs.map(r => r.ms).sort((a, b) => a - b);
		console.log(page === current ? 'Current' : 'Baseline', '400 moves, median ms:', ((ms[4] + ms[5]) / 2).toFixed(2),
			'date formats per run:', runs.map(r => r.dateCalls));
		if (page === current) assert.ok(runs.every(r => r.dateCalls === 0));
		await page.close();
	}
}

async function exercise(browser, liveGlass) {
	const clockStyle = liveGlass ? 'seconds' : 'digital';
	const page = await open(browser, dist, {liveGlass, clockStyle, wallpaper: 'local:0'});
	await engage(page);
	const first = await highlight(page);
	await page.keyboard.press('ArrowLeft');
	assert.equal(await focused(page), 'YouTube');
	await page.keyboard.press('ArrowRight');
	assert.equal(await focused(page), 'Netflix');
	assert.equal((await highlight(page)) !== first, liveGlass);
	await page.keyboard.press('ArrowDown');
	assert.equal(await focused(page), 'Homebrew');
	await page.keyboard.press('ArrowLeft');
	assert.equal(await focused(page), 'Media Player');
	await page.keyboard.press('ArrowRight');
	await page.keyboard.press('ArrowUp');
	assert.equal(await focused(page), 'Netflix');
	await page.locator('.row .tile').nth(2).hover();
	assert.equal(await focused(page), 'Prime Video');
	await page.keyboard.press('ArrowRight');
	assert.equal(await focused(page), 'Plex');
	await page.keyboard.press('ArrowDown');
	assert.equal(await focused(page), 'Homebrew');
	await page.keyboard.press('Escape');
	assert.equal(await focused(page), 'Plex');

	await page.locator('.topbar .pill').last().click();
	const buttons = page.locator('.cc__circle');
	await buttons.nth(3).waitFor();
	assert.equal(await buttons.locator('svg').count(), await buttons.count());
	await buttons.nth(3).click();
	await page.getByText('Wallpaper', {exact: true}).click();
	await page.getByText('Choose wallpaper', {exact: true}).click();
	// Keep the pointer clear of thumbnails as the grid scrolls under it.
	await page.mouse.move(2, 2);
	await page.locator('.wp__chip').last().dispatchEvent('mouseenter');
	assert.equal(await page.locator('.wp__chip--on').textContent(), 'All');
	const items = page.locator('.wp__item');
	const target = await items.nth(12).locator('.wp__title').textContent();
	// Move from the category bar into the grid and advance three rows before
	// passive effects have a chance to replace the previous key listener.
	await page.evaluate(async () => {
		for (let i = 0; i < 4; i++) {
			window.dispatchEvent(new KeyboardEvent('keydown', {keyCode: 40, cancelable: true}));
			await Promise.resolve();
		}
	});
	assert.equal(await page.locator('.wp__item--focused .wp__title').textContent(), target);
	assert.ok(await items.count() <= 20);
	await page.keyboard.press('Enter');
	assert.equal(await page.locator('.wp__item--current .wp__title').first().textContent(), target);

	// Home remains mounted under Settings. Both clock styles resync on resume.
	await page.clock.setFixedTime(new Date('2025-01-05T16:25:41Z'));
	await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')));
	assert.equal(await page.locator('.status .clock__time').textContent(), liveGlass ? '16:25:41' : '16:25');
	await page.close();
}

async function carousel(browser) {
	const page = await open(browser, dist, {appIds: appIds.slice(0, 5), recentIds: appIds, showRecents: true});
	const track = page.locator('.row').nth(1).locator('.row__track');
	const offset = () => track.evaluate(el => el.style.transform);
	await page.keyboard.press('ArrowRight');
	await page.keyboard.press('ArrowDown');
	const start = await offset();
	for (let i = 1; i < appIds.length; i++) await page.keyboard.press('ArrowRight');
	assert.equal(await focused(page), 'Homebrew');
	assert.notEqual(await offset(), start);
	await page.keyboard.press('ArrowUp');
	assert.equal(await focused(page), 'Browser');
	await page.keyboard.press('ArrowDown');
	assert.equal(await focused(page), 'Browser');
	for (let i = 0; i < 4; i++) await page.keyboard.press('ArrowLeft');
	assert.equal(await offset(), start);
	assert.equal(await focused(page), 'YouTube');
	await page.close();
}

async function calendar(browser) {
	const page = await open(browser, dist, {darkMode: 'auto', wallpaperDim: 'night'}, '2025-01-05T18:59:00Z');
	await page.clock.pauseAt(new Date('2025-01-05T18:59:59Z'));
	const night = () => page.evaluate(() => ['dark', 'night', 'light'].map(c => document.documentElement.classList.contains(c)));
	const date = () => page.locator('.status__date--long').textContent();
	const calls = await page.evaluate(() => window.dateCalls);
	const today = await date();
	assert.deepEqual(await night(), [false, false, true]);
	await page.clock.fastForward(1000);
	assert.deepEqual(await night(), [true, true, false]);
	assert.equal(await page.evaluate(() => window.dateCalls), calls);
	await page.clock.fastForward(5 * 3600000);
	assert.notEqual(await date(), today);
	assert.equal(await page.evaluate(() => window.dateCalls), calls + 2);

	const hide = hidden => page.evaluate(value => {
		Object.defineProperty(document, 'hidden', {configurable: true, value});
		document.dispatchEvent(new Event('visibilitychange'));
	}, hidden);
	await hide(true);
	await page.clock.fastForward(6 * 3600000);
	assert.deepEqual(await night(), [true, true, false]);
	await hide(false);
	assert.deepEqual(await night(), [false, false, true]);
	assert.equal(await page.locator('.status .clock__time').textContent(), '06:00');
	await page.close();
}

(async () => {
	const browser = await chromium.launch({channel: 'chrome'});
	try {
		await benchmark(browser);
		for (const glass of [false, true]) await exercise(browser, glass);
		await carousel(browser);
		await calendar(browser);
		const setup = await open(browser, dist, {onboarded: false});
		await setup.getByText('Get started', {exact: true}).click();
		await setup.getByText('English', {exact: true}).waitFor();
		assert.deepEqual(errors, []);
		console.log('Navigation, controls, wallpaper selection, clock, theme and setup passed.');
	} finally {
		await browser.close();
	}
})().catch(error => { console.error(error); process.exitCode = 1; });
