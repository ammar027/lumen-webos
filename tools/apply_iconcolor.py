#!/usr/bin/env python3
"""Forty-sixth patch layer: the first-launch freeze. Measured on the TV with the boot log: the app froze for about 2.4 s right before the app list appeared
(frames of 2400 ms at 4.3 s after start), then hitched for another second. Cause: for every app with a plain icon, the whole icon was drawn into a canvas and read back
(getImageData) to find its background colour, one after another, on every launch. Now the icon is drawn into a 16 x 16 canvas (the readback is tiny) and the colour is
remembered in localStorage, so only an icon seen for the first time costs anything."""
import os
p = os.path.expanduser('~/Developer/webos-launcher-tvos/app/src/lib/apps.ts')
s = open(p).read()
a = s.index("function sampleColor (url: string)")
b = s.index("/** What a fresh install shows")
new = r'''const COLOR_CACHE_KEY = 'launcher-icon-colors-v2';
type ColorCache = Record<string, [string, string | null]>;

function readColorCache (): ColorCache {
	try {
		const cached = JSON.parse(localStorage.getItem(COLOR_CACHE_KEY) || '{}');
		if (cached && typeof cached === 'object' && !Array.isArray(cached)) return cached;
	} catch { /* storage unavailable or corrupt */ }
	return {};
}

// A replacement data URI can have the same length. Keep one fingerprint per app.
function iconStamp (url: string): string {
	let hash = 2166136261;
	for (let i = 0; i < url.length; i++) hash = Math.imul(hash ^ url.charCodeAt(i), 16777619);
	return url.length + ':' + (hash >>> 0);
}

// null means all three samples were transparent. Undefined means retry next time.
function sampleColor (url: string): Promise<string | null | undefined> {
	return new Promise((resolve) => {
		const img = new Image();
		img.onload = () => {
			try {
				// One GPU readback, preserving the original probe order and alpha threshold.
				const c = document.createElement('canvas');
				c.width = 16; c.height = 16;
				const g = c.getContext('2d');
				if (!g) { resolve(undefined); return; }
				g.drawImage(img, 0, 0, 16, 16);
				const d = g.getImageData(0, 0, 16, 16).data;
				for (const [x, y] of [[1, 8], [8, 1], [14, 8]]) {
					const i = (y * 16 + x) * 4;
					if (d[i + 3] > 200) { resolve(`rgb(${d[i]}, ${d[i + 1]}, ${d[i + 2]})`); return; }
				}
				resolve(null);
			} catch { resolve(undefined); }
		};
		img.onerror = () => resolve(undefined);
		img.src = url;
	});
}

async function withIconColors (entries: AppEntry[]): Promise<AppEntry[]> {
	const cached = readColorCache();
	const additions: ColorCache = {};
	const apps = await Promise.all(entries.map(async (entry) => {
		if (!entry.plain || !entry.iconUrl) return entry;
		const key = 'app:' + entry.id;
		const stamp = iconStamp(entry.iconUrl);
		const hit = cached[key];
		if (Array.isArray(hit) && hit[0] === stamp) {
			if (hit[1] === null) return entry;
			if (typeof hit[1] === 'string' && /^rgb\(\d{1,3}, \d{1,3}, \d{1,3}\)$/.test(hit[1])) return {...entry, color: hit[1]};
		}
		const color = await sampleColor(entry.iconUrl);
		if (color !== undefined) additions[key] = [stamp, color];
		return color ? {...entry, color} : entry;
	}));
	if (Object.keys(additions).length) {
		// Another refresh may have finished while these images were loading.
		try { localStorage.setItem(COLOR_CACHE_KEY, JSON.stringify({...readColorCache(), ...additions})); }
		catch { /* quota exceeded: sample again next time */ }
	}
	return apps;
}

'''
s = s[:a] + new + s[b:]
for old, replacement in [
    ('Promise.all(catalogEntries(APP_CATALOG).map(withIconColor))', 'withIconColors(catalogEntries(APP_CATALOG))'),
    ('Promise.all(catalogEntries(APP_CATALOG.filter((_, i) => present[i])).map(withIconColor))',
     'withIconColors(catalogEntries(APP_CATALOG.filter((_, i) => present[i])))'),
    ('(icons) => Promise.all(points.map((p) => {', '(icons) => withIconColors(points.map((p) => {'),
    ('}).map(withIconColor)));', '})));'),
]:
    if s.count(old) != 1:
        raise ValueError(f'Unexpected icon provider in apps.ts: {old}')
    s = s.replace(old, replacement)
open(p, 'w').write(s)
