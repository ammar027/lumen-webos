#!/usr/bin/env python3
"""Avoid rebuilding tiles, clocks and the wallpaper picker on remote input."""
from pathlib import Path
from textwrap import indent

SRC = Path(__file__).resolve().parents[1] / 'app' / 'src'


def edit(name, pairs):
    path = SRC / name
    source = path.read_text(encoding='utf-8')
    for old, new in pairs:
        if source.count(old) != 1:
            raise ValueError(f'Expected one match in {name} for {old[:80]!r}')
        source = source.replace(old, new)
    path.write_text(source, encoding='utf-8')


def patch_rows():
    # As in useOkPress, keep the listener mounted and update the handler
    # immediately. Two key events can arrive before passive effects run.
    edit('hooks/useKeys.ts', [
        ("import {useEffect} from 'preact/hooks';", "import {useEffect, useRef} from 'preact/hooks';"),
        ('\tuseEffect(() => {', '''	const latest = useRef(handler);
	latest.current = handler;
	useEffect(() => {'''),
        ('if (handler(key, e) !== false)', 'if (latest.current(key, e) !== false)'),
        ('}, [handler, active]);', '}, [active]);'),
    ])

    # Keep one resting VNode per tile. The highlighted copy only lives for
    # the current render. Refreshed handlers see the latest menu and row state.
    edit('components/Row.tsx', [
        ("import {LAYOUT}", "import {cloneElement, type RefObject} from 'preact';\n"
         "import {useLayoutEffect, useMemo, useRef, useState} from 'preact/hooks';\nimport {LAYOUT}"),
        ('interface Props {', '''export interface ActiveRow {
	items: TileModel[];
	refresh: () => void;
}

interface Props {'''),
        ('\tselected: number;', '\tgetSelected: () => number;\n\tactiveRow: RefObject<ActiveRow>;'),
        ('\tcompact?: boolean;', '\tcompact?: boolean;\n\thighlight?: boolean;'),
        ('selected, emptyText, compact, hidden, rest,', 'getSelected, activeRow, emptyText, compact, highlight, hidden, rest,'),
        ('--sel-x:${selX}px', '--sel-x:${highlight ? selX : 0}px'),
        ('\tconst size = compact', '''	// Home owns the column. A horizontal move only needs to redraw this row,
	// including the carousel offset, pointer handlers and Live Glass highlight.
	const selected = getSelected();
	const [, redraw] = useState(0);
	useLayoutEffect(() => {
		if (!focused || rest || hidden) return;
		const handle = {items, refresh: () => redraw((n) => n + 1)};
		activeRow.current = handle;
		return () => { if (activeRow.current === handle) activeRow.current = null; };
	}, [activeRow, focused, rest, hidden, items]);
	const handlers = useRef({onSelect, onActivate});
	handlers.current = {onSelect, onActivate};
	const tiles = useMemo(() => items.map((item, i) => (
		<Tile
			key={item.key}
			model={item}
			focused={false}
			onHover={() => handlers.current.onSelect(i)}
			onActivate={() => handlers.current.onActivate(i)}
		/>
	)), [items]);

	const size = compact'''),
        ('''{items.map((item, i) => (
							<Tile
								key={item.key}
								model={item}
								focused={focused && !rest && i === selected}
								onHover={() => onSelect(i)}
								onActivate={() => onActivate(i)}
							/>
						))}''', '''{tiles.map((tile, i) =>
							focused && !rest && i === selected ? cloneElement(tile, {focused: true}) : tile
						)}'''),
    ])

    # Create the date and clock in App. Their own timers and updates from App
    # still work, while a Home redraw no longer formats the date twice.
    edit('app.tsx', [
        ("import {setClockFace,", "import {Status} from './components/Status';\nimport {setClockFace,"),
        ('<Home rows={rows}', '<Home liveGlass={config.liveGlass} rows={rows}'),
        ('folders={folderMap} weatherText={weatherText} dockHide=',
         '''folders={folderMap}
				status={<Status weatherText={weatherText} showPeriod={config.showAmPm} />}
				dockHide='''),
    ])
    edit('screens/Home.tsx', [
        ("import {Row} from '../components/Row';", "import {Row, type ActiveRow} from '../components/Row';"),
        ('\tconst nav = useRef<Nav>', '\tconst activeRow = useRef<ActiveRow>(null);\n\tconst nav = useRef<Nav>'),
        ("import {Status} from '../components/Status';", "import type {ComponentChildren} from 'preact';"),
        ('\t/** the weather line shown under the date at the top of the time-pill menu */\n\tweatherText?: string;',
         '\tstatus: ComponentChildren;\n\tliveGlass: boolean;'),
        ('folders, weatherText, dockHide', 'folders, status, liveGlass, dockHide'),
        ('<Status weatherText={weatherText} showPeriod={showPeriod} />', '{status}'),
        ('\t\t\t\t\t\tkey={row.id}', '\t\t\t\t\t\tkey={row.id}\n\t\t\t\t\t\thighlight={liveGlass && i === 0}'),
        ('selected={columnOf(row)}', 'activeRow={activeRow}\n\t\t\t\t\t\tgetSelected={() => columnOf(row)}'),
        ('\tconst activateTop =', '''	const selectColumn = (row: HomeRow, col: number) => {
		nav.current.columns[row.id] = col;
		const active = activeRow.current;
		if (active && active.items === row.items) active.refresh();
		else render();
	};

	const activateTop ='''),
        ('''n.mode = 'pointer'; n.engaged = true; n.zone = 'rows'; n.rowIndex = i; n.columns[row.id] = col; render();''',
         '''n.mode = 'pointer'; n.engaged = true; n.zone = 'rows'; n.rowIndex = i; selectColumn(row, col);'''),
        ('''			case 'left': n.columns[row.id] = clamp(columnOf(row) - 1, 0, row.items.length - 1); break;
			case 'right': n.columns[row.id] = clamp(columnOf(row) + 1, 0, row.items.length - 1); break;''',
         '''			case 'left':
			case 'right': {
				const from = columnOf(row);
				const to = clamp(from + (key === 'left' ? -1 : 1), 0, Math.max(0, row.items.length - 1));
				if (from === to) return true;
				selectColumn(row, to);
				return true;
			}'''),
    ])


def patch_settings():
    # Keep the existing catalogue builder intact. The memoized tab owns its
    # entries, invalidating them when preferences or Immich albums change.
    app = (SRC / 'app.tsx').read_text(encoding='utf-8')
    start = app.index('\t\tconst entries: WallpaperEntry[] = [];')
    end = app.index('\t\treturn {\n\t\t\tcategories: config.videoWallpaper', start)
    builder = app[start:end]
    config = '\tconst [config, setConfig] = useState<UserConfig>(loadConfig);\n'
    screen = '\tconst [screen, setScreen] = useState<Screen>('
    edit('app.tsx', [
        (config, ''),
        (screen + '!loadConfig().onboarded', config + screen + '() => !config.onboarded'),
        ('>({ok: !!cachedServer(), albums: []});', '>(() => ({ok: !!cachedServer(), albums: []}));'),
        ('const tabs: SettingsTab[] = useMemo(() => [', "const tabs: SettingsTab[] = useMemo(() => screen !== 'settings' ? [] : ["),
        ('], [apps, inputs, shownApps, shownInputs, config.language]);', '], [screen, apps, inputs, shownApps, shownInputs, config.language]);'),
        ('\tconst optionBase:', "\tconst needsOptions = screen === 'settings' || screen === 'onboarding';\n\tconst optionBase:"),
        ("'choice'>[] = useMemo(() => [", "'choice'>[] = useMemo(() => !needsOptions ? [] : ["),
        ('], [config.weatherCountry, config.dockHide, config.videoPlaces,', '], [needsOptions, config.weatherCountry, config.dockHide, config.videoPlaces,'),
        ('const options: OptionItem[] = useMemo(() => {', 'const options: OptionItem[] = useMemo(() => {\n\t\tif (!needsOptions) return [];'),
        ('}, [optionBase, config.weatherCountry,', '}, [needsOptions, optionBase, config.weatherCountry,'),
        (builder, '\t\tlet cached: WallpaperEntry[] | undefined;\n\t\tconst buildEntries = () => {\n'
         + indent(builder, '\t') + '\t\t\treturn entries;\n\t\t};\n'),
        ('\t\t\tentries,\n\t\t\tcurrent: config.videoWallpaper',
         '\t\t\tget entries() { return cached || (cached = buildEntries()); },\n\t\t\tcurrent: config.videoWallpaper'),
        ("showToast(has ? 'Removed from Favorites' : 'Added to Favorites');\n\t\t\t}\n\t\t};\n\t}, [config]);",
         "showToast(has ? 'Removed from Favorites' : 'Added to Favorites');\n\t\t\t}\n\t\t};\n\t}, [config, immich]);"),
    ])
    edit('screens/Settings.tsx', [
        ("import {useRef, useState} from 'preact/hooks';", "import {useMemo, useRef, useState} from 'preact/hooks';"),
        ('const wpList = wallpaper.entries.filter', '''const wpList = useMemo(() => {
		if (!onWallpaper) return [];
		return wallpaper.entries.filter'''),
        (': e.category === wpName));', ': e.category === wpName));\n\t}, [onWallpaper, wallpaper, wpName]);'),
        ('wallpaper.entries.filter((e) => e.key === wallpaper.current)[0]', 'wallpaper.entries.find((e) => e.key === wallpaper.current)'),
    ])
    # Keep the original absolute index for focus, click, and hold after slicing.
    edit('components/WallpaperPicker.tsx', [
        ('\tconst offset = total', '''	const first = Math.max(0, row - ROWS_BEFORE) * WALLPAPER_COLUMNS;
	const visible = entries.slice(first, (row + ROWS_AFTER) * WALLPAPER_COLUMNS);
	const offset = total'''),
        ('entries.map((e, i) => ({e, i})).slice(Math.max(0, row - ROWS_BEFORE) * WALLPAPER_COLUMNS, '
         '(row + ROWS_AFTER) * WALLPAPER_COLUMNS).map(({e, i}) => (\n\t\t\t\t\t\t<div',
         '''visible.map((e, index) => {
						const i = first + index;
						return <div'''),
        ('\t\t\t\t\t\t</div>\n\t\t\t\t\t))}', '\t\t\t\t\t\t</div>;\n\t\t\t\t\t})}'),
    ])


def patch_clock():
    edit('components/Clock.tsx', [
        ("import {getClockMode} from '../lib/i18n';\n", ''),
        ('''/** Self-contained: only this small pill re-renders each second, not the rows and tiles. Styles and colours are Settings > Language > Clock style and Clock colour. */
export function Clock ({showPeriod}: {showPeriod?: boolean}) {
	const now = useClock();
	const tvFormat = useTimeFormat();
	const mode = getClockMode();
	const {time, period} = timeParts(now, mode === '12h' || mode === '24h' ? mode : tvFormat);
	const {style, color} = face;
	const analog = style === 'analog' || style === 'both';''',
         '''export function Clock ({showPeriod}: {showPeriod?: boolean}) {
	const {style, color} = face;
	const analog = style === 'analog' || style === 'both';
	const now = useClock(analog || style === 'seconds');
	const format = useTimeFormat();
	const {time, period} = timeParts(now, format);'''),
    ])

    edit('hooks/useClock.ts', [
        ('''/** Current time, re-rendered once a second (only changes when the minute changes
 *  matter to the UI, but a 1s tick keeps the displayed minute exact). */
export function useClock (): Date {
	const [now, setNow] = useState(() => new Date());
	useEffect(() => {
		const id = window.setInterval(() => setNow(new Date()), TIMING.clockTickMs);
		return () => window.clearInterval(id);
	}, []);''',
         '''// The status clock stays mounted across screens. Share its wall-clock
// ticks with the calendar and automatic theme instead of polling separately.
const hourListeners = new Set<(now: Date) => void>();
let previousHour: number | undefined;

export function watchHour (update: (now: Date) => void) {
	hourListeners.add(update);
	update(new Date());
	return () => { hourListeners.delete(update); };
}

function notifyHour (now: Date) {
	const hour = Math.floor((now.getTime() - now.getTimezoneOffset() * 60000) / 3600000);
	if (previousHour === hour) return;
	previousHour = hour;
	hourListeners.forEach((update) => update(now));
}

/** Align ticks to the wall clock, including after a delayed callback or resume. */
export function useClock (showSeconds: boolean): Date {
	const [now, setNow] = useState(() => new Date());
	const interval = showSeconds ? TIMING.clockTickMs : 60_000;
	useEffect(() => {
		let timer: number;
		const refresh = () => {
			window.clearTimeout(timer);
			if (document.hidden) return;
			const current = new Date();
			notifyHour(current);
			const ms = current.getTime();
			setNow((prev) => Math.floor(prev.getTime() / interval) === Math.floor(ms / interval) ? prev : current);
			timer = window.setTimeout(refresh, interval - ms % interval);
		};
		refresh();
		document.addEventListener('visibilitychange', refresh);
		return () => {
			window.clearTimeout(timer);
			document.removeEventListener('visibilitychange', refresh);
		};
	}, [interval]);'''),
    ])

    edit('components/Status.tsx', [
        ("import {useEffect, useState} from 'preact/hooks';",
         "import {useEffect, useMemo, useState} from 'preact/hooks';\nimport {watchHour} from '../hooks/useClock';"),
        ('''	const [, bump] = useState(0);
	const date = dateText();

	useEffect(() => {
		const tick = () => { if (!document.hidden) bump((n) => n + 1); };
		const id = window.setInterval(tick, 30000);
		document.addEventListener('visibilitychange', tick);
		return () => { window.clearInterval(id); document.removeEventListener('visibilitychange', tick); };
	}, []);''',
         '''	const [day, setDay] = useState(() => new Date().toDateString());
	useEffect(() => watchHour((now) => setDay(now.toDateString())), []);
	const [date, fullDate] = useMemo(() => [dateText(), longDate()], [day, langLocale()]);'''),
        ('{longDate()}', '{fullDate}'),
    ])
    edit('app.tsx', [
        ("import {Status} from './components/Status';",
         "import {Status} from './components/Status';\nimport {watchHour} from './hooks/useClock';"),
        ('''		const apply = () => { const h = new Date().getHours(); document.documentElement.classList.toggle('night', config.wallpaperDim === 'always' || (config.wallpaperDim === 'night' && (h >= 19 || h < 6))); };
		apply();
		const id = window.setInterval(apply, 60000);
		return () => { window.clearInterval(id); document.documentElement.classList.remove('night'); };
	}, [config.wallpaperDim]);
	useEffect(() => {
		const apply = () => { const dark = isDark(config.darkMode); document.documentElement.classList.toggle('dark', dark); document.documentElement.classList.toggle('light', !dark); };
		apply();
		const id = window.setInterval(apply, 60000);
		return () => window.clearInterval(id);
	}, [config.darkMode]);''',
         '''		const {wallpaperDim, darkMode} = config;
		const apply = (now: Date) => {
			const classes = document.documentElement.classList;
			const dark = isDark(darkMode, now);
			classes.toggle('night', wallpaperDim === 'always' || (wallpaperDim === 'night' && isDark('auto', now)));
			classes.toggle('dark', dark);
			classes.toggle('light', !dark);
		};
		if (wallpaperDim === 'night' || darkMode === 'auto') return watchHour(apply);
		apply(new Date());
	}, [config.wallpaperDim, config.darkMode]);'''),
    ])

    edit('hooks/useTimeFormat.ts', [
        ("import type {TimeFormat} from '../lib/clock';",
         "import type {TimeFormat} from '../lib/clock';\nimport {getClockMode} from '../lib/i18n';"),
        ('''/** The TV's 12/24-hour setting, re-read whenever the app comes to the foreground
 *  (the user may have changed it in LG's settings meanwhile). */
export function useTimeFormat (): TimeFormat {
	const [format, setFormat] = useState<TimeFormat>(DEFAULT_TIME_FORMAT);
	useEffect(() => {''',
         '''/** Only Auto needs the TV preference at startup and on resume. */
export function useTimeFormat (): TimeFormat {
	const mode = getClockMode();
	const fixed = mode === '12h' || mode === '24h' ? mode : null;
	const [format, setFormat] = useState<TimeFormat>(DEFAULT_TIME_FORMAT);
	useEffect(() => {
		if (fixed) return;'''),
        ('\t}, []);\n\treturn format;', '\t}, [fixed]);\n\treturn fixed ?? format;'),
    ])


if __name__ == '__main__':
    patch_rows()
    patch_settings()
    patch_clock()
