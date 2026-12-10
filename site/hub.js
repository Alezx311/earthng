// The hub block of the page: what is published, what the server is building, where each map is and
// what it holds. Everything is read from two files beside the packs, index.json (the build server
// rewrites it after each pack) and status.json (after each change of what it builds).
(function () {
  const ROOT = 'https://dl.earthng.com/';
  const EARTH_KM = 40075;
  const list = document.getElementById('maps-list');
  const status = document.getElementById('maps-status');
  if (!list || !status || !window.fetch) return;

  // ---- words and numbers
  const size = (bytes) => bytes >= 1e9 ? (bytes / 1e9).toFixed(1) + ' GB'
    : (bytes >= 1e7 ? Math.round(bytes / 1e6) : Math.max(0.1, bytes / 1e6).toFixed(1)) + ' MB';
  const day = (stamp) => {
    const date = new Date(stamp);
    return isNaN(date) ? '' : date.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' });
  };
  const make = (tag, className, text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  };
  // 1,284 stays whole, 12.9K and 4.2M are shortened; the exact number is in the tile's title.
  const compact = (number) => number >= 10000
    ? new Intl.NumberFormat('en', { notation: 'compact', maximumFractionDigits: 1 }).format(number)
    : Math.round(number).toLocaleString('en');
  const whole = (number) => Math.round(number).toLocaleString('en');
  const plural = (count, word) => count + ' ' + word + (count === 1 ? '' : 's');
  const metres = (value) => whole(value) + ' m';
  const km = (value) => (value < 100 ? (Math.round(value * 10) / 10).toLocaleString('en') : whole(value)) + ' km';
  // the numbers a pack was counted with: 1 the first list, 2 adds the kinds of road and the records
  const counts = (country, version) => !!country.stats && (country.stats.v || 1) >= (version || 1);
  // 95 s -> "1 min 35 s", 9000 s -> "2 h 30 min", 200000 s -> "2 days 8 h"
  const span = (seconds) => {
    seconds = Math.max(0, Math.round(seconds));
    if (seconds < 60) return seconds + ' s';
    if (seconds < 3600) return Math.floor(seconds / 60) + ' min' + (seconds % 60 && seconds < 600 ? ' ' + (seconds % 60) + ' s' : '');
    if (seconds < 86400) return Math.floor(seconds / 3600) + ' h' + (Math.floor(seconds % 3600 / 60) ? ' ' + Math.floor(seconds % 3600 / 60) + ' min' : '');
    const days = Math.floor(seconds / 86400);
    if (days < 365) return plural(days, 'day') + (Math.floor(seconds % 86400 / 3600) ? ' ' + Math.floor(seconds % 86400 / 3600) + ' h' : '');
    return plural(Math.floor(days / 365), 'year') + (days % 365 ? ' ' + plural(days % 365, 'day') : '');
  };
  const ago = (stamp) => {
    const then = new Date(stamp);
    if (isNaN(then)) return '';
    const seconds = (Date.now() - then) / 1000;
    return seconds < 90 ? 'just now' : span(seconds).split(' ').slice(0, 2).join(' ') + ' ago';
  };

  // ---- a country's own index, read once for the list, the map and the search
  const held = {};
  const indexOf = (country) => {
    if (!held[country.id]) {
      held[country.id] = fetch(ROOT + country.index).then((answer) => {
        if (!answer.ok) throw new Error(answer.status);
        return answer.json();
      }).catch((error) => {
        delete held[country.id];
        throw error;
      });
    }
    return held[country.id];
  };
  // A region the pack keeps for its ground alone: sea or bare land, no road and no building.
  const bare = (section) => !!section.stats && !section.stats.roads && !section.stats.buildings;
  const named = (country, section) => {
    const b = section.bounds;
    if (bare(section)) {
      return 'Open water or bare ground' + (b ? ' (' + ((b[1] + b[3]) / 2).toFixed(2) + ', ' + ((b[0] + b[2]) / 2).toFixed(2) + ')' : '');
    }
    return section.title.replace(country.title + ': ', '') || country.title;
  };
  const holds = (stats) => stats
    ? whole(stats.area_km2) + ' km² · ' + whole(stats.road_km) + ' km of roads · ' + whole(stats.buildings) + ' buildings'
    : '';
  const download = (item, className, text) => {
    const link = make('a', className, text);
    link.href = ROOT + item.key;
    link.setAttribute('download', item.file);
    return link;
  };

  // ---- the numbers of everything published
  const tiles = (index, server) => {
    const box = document.getElementById('maps-stats');
    if (!box) return;
    const countries = index.countries || [];
    const sum = (key) => countries.reduce((total, country) => total + ((country.stats || {})[key] || 0), 0);
    const rows = [
      [countries.length, 'maps published'],
      [countries.reduce((total, country) => total + (country.sections || 0), 0), 'regions to download'],
    ];
    const counted = countries.some((country) => country.stats);
    if (counted) {
      rows.push([sum('area_km2'), 'km² of mapped ground'], [sum('road_km'), 'km of roads and paths'],
        [sum('buildings'), 'buildings'], [sum('points'), 'trees, signs and street objects']);
    }
    if (server && server.hub) rows.push([server.hub.edits, 'community edits']);
    box.textContent = '';
    rows.forEach(([value, label]) => {
      const tile = make('div', 'maps-stat');
      tile.title = whole(value) + ' ' + label;
      tile.appendChild(make('span', 'maps-stat-value', compact(value)));
      tile.appendChild(make('span', 'maps-stat-label', label));
      box.appendChild(tile);
    });
    const facts = document.getElementById('maps-facts');
    if (!facts) return;
    const said = [];
    if (counted) {
      const km = sum('road_km');
      const round = km / EARTH_KM;
      said.push('End to end, the mapped roads reach ' + (round >= 1 ? round.toFixed(1) + ' times round the Earth'
        : Math.round(round * 100) + '% of the way round the Earth'));
      if (sum('area_km2')) said.push(whole(sum('buildings') / sum('area_km2')) + ' buildings on an average km²');
    }
    if (server && server.build_seconds) {
      said.push('the server has spent ' + span(server.build_seconds) + ' building ' + plural(server.built || 0, 'map'));
    }
    facts.textContent = said.length ? said.join(' · ') + '.' : '';
    // the records: which map holds the most of something; its name brings the map to it
    const records = document.getElementById('maps-records');
    if (!records) return;
    records.textContent = '';
    [['Tallest building', 'tallest_m', metres], ['Highest ground', 'highest_m', metres],
      ['Most road in tunnels', 'tunnel_km', km], ['Most road on bridges', 'bridge_km', km]].forEach(([label, key, say]) => {
      const top = countries.filter((country) => counts(country, 2) && country.stats[key])
        .sort((a, b) => b.stats[key] - a.stats[key])[0];
      if (!top) return;
      const item = make('span', 'maps-record', label + ': ' + say(top.stats[key]) + ', ');
      const where = make('button', 'maps-link', top.title);
      where.type = 'button';
      where.title = 'Show ' + top.title + ' on the map';
      where.addEventListener('click', () => show(top));
      item.appendChild(where);
      records.appendChild(item);
    });
  };

  // ---- what the build server is doing
  const building = (index, server) => {
    const box = document.getElementById('maps-build');
    if (!box || !server || !server.declared) return;
    const now = server.building || [];
    const waiting = server.waiting || [];
    const planned = new Set(server.planned || []);
    const done = planned.size
      ? (index.countries || []).filter((country) => planned.has(country.id)).length
      : Math.min(server.declared, (index.countries || []).length);
    document.getElementById('maps-build-now').textContent = now.length
      ? 'The server is building ' + now.map((job) => job.title).join(', ')
      : (waiting.length ? 'The server is between two maps' : 'Every planned map is built');
    document.getElementById('maps-build-count').textContent = done + ' of ' + server.declared + ' planned maps published';
    const meter = document.getElementById('maps-meter');
    meter.setAttribute('aria-valuemax', server.declared);
    meter.setAttribute('aria-valuenow', done);
    document.getElementById('maps-meter-fill').style.width = (100 * done / server.declared).toFixed(1) + '%';
    const next = waiting.slice(0, 4).map((job) => job.title);
    document.getElementById('maps-build-next').textContent = next.length
      ? 'Next: ' + next.join(', ') + (waiting.length > next.length ? ' and ' + (waiting.length - next.length) + ' more' : '') + '.'
      : '';
    const feed = document.getElementById('maps-feed');
    if (feed) {
      feed.textContent = '';
      (server.recent || []).slice(0, 6).forEach((job) => {
        const row = make('li');
        row.appendChild(make('strong', '', job.title));
        row.appendChild(make('span', '', 'built in ' + span(job.seconds || 0) + (job.megabytes ? ' · ' + size(job.megabytes * 1e6) : '')));
        row.appendChild(make('time', '', ago(job.finished)));
        feed.appendChild(row);
      });
      feed.hidden = !feed.children.length;
    }
    box.hidden = false;
  };

  // ---- the list: a country, its one-file download, its regions
  const regions = (country, holder) => {
    holder.textContent = '';
    holder.appendChild(make('span', 'maps-status', 'Loading…'));
    return indexOf(country).then((doc) => {
      holder.textContent = '';
      const row = (section, into) => {
        const line = make('div', 'maps-section');
        line.title = bare(section) ? '' : holds(section.stats);
        line.appendChild(download(section, '', named(country, section)));
        line.appendChild(make('span', '', (section.stats && !bare(section) ? whole(section.stats.area_km2) + ' km² · ' : '') + size(section.size)));
        into.appendChild(line);
      };
      const sorted = doc.sections.slice().sort((a, b) => named(country, a).localeCompare(named(country, b)));
      const full = sorted.filter((section) => !bare(section));
      if (doc.whole && sorted.length > 1) {
        holder.appendChild(make('p', 'maps-pick', 'The button above is the whole country in one file. Or take only the regions you need:'));
      }
      full.forEach((section) => row(section, holder));
      const rest = sorted.filter(bare);
      if (rest.length) {
        const more = make('details', 'maps-bare');
        more.appendChild(make('summary', '', plural(rest.length, 'more region') + ' with nothing to drive on (sea or bare ground)'));
        const inner = make('div', 'maps-sections');
        rest.forEach((section) => row(section, inner));
        more.appendChild(inner);
        holder.appendChild(more);
      }
      return doc;
    }).catch(() => {
      holder.textContent = '';
      holder.appendChild(make('span', 'maps-status', 'The regions did not load. Close and open the country to try again.'));
    });
  };

  // ---- the map: every published country as a box, opened into its regions when the view comes
  // near or the box is clicked. The library and the street tiles are asked for only when the block
  // is about to be seen, or when something on the page wants to show a place.
  const LEAFLET = 'https://unpkg.com/leaflet@1.9.4/dist/leaflet';
  const ASK = 'https://github.com/Alezx311/earthng/issues/new';
  const chart = (L, countries) => {
    // no keyboard handler: it takes the focus on a click and the page jumps under the pointer;
    // the list under the map is the way in without a mouse
    const map = L.map('maps-map', { preferCanvas: true, scrollWheelZoom: false, worldCopyJump: true,
      keyboard: false, minZoom: 2, maxZoom: 12, zoomSnap: 0.5 });
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    }).addTo(map);
    // the wheel scrolls the page until the map is clicked
    map.on('click', () => map.scrollWheelZoom.enable());
    map.on('mouseout', () => map.scrollWheelZoom.disable());
    const corners = (b) => [[b[1], b[0]], [b[3], b[2]]];
    const COUNTRY = { color: '#e4b639', weight: 1.5, fillColor: '#e4b639', fillOpacity: 0.14, bubblingMouseEvents: false };
    const REGION = { color: '#e4b639', weight: 1, fillColor: '#e4b639', fillOpacity: 0.26, bubblingMouseEvents: false };
    const BARE = { color: '#9a9186', weight: 1, dashArray: '4 4', fillColor: '#9a9186', fillOpacity: 0.04, bubblingMouseEvents: false };
    const card = (country, section, doc) => {
      const box = make('div', 'maps-pop');
      const name = named(country, section);
      box.appendChild(make('strong', '', name));
      if (name !== country.title) box.appendChild(make('span', '', country.title));
      box.appendChild(make('span', '', bare(section) ? 'No roads or buildings here: you can leave it out.' : holds(section.stats)));
      box.appendChild(download(section, 'maps-pop-get', 'Download this region · ' + size(section.size)));
      if (doc.whole && doc.sections.length > 1) {
        box.appendChild(download(doc.whole, 'maps-pop-all', 'or all of ' + country.title + ' · ' + size(doc.whole.size)));
      }
      return box;
    };
    const open = (entry) => {
      if (entry.opened) return entry.opened;
      entry.opened = indexOf(entry.country).then((doc) => {
        map.removeLayer(entry.box);
        // bare regions first: where two boxes meet the one with roads takes the click
        doc.sections.filter((section) => section.bounds).sort((a, b) => bare(b) - bare(a)).forEach((section) => {
          const style = bare(section) ? BARE : REGION;
          const box = L.rectangle(corners(section.bounds), style).addTo(map);
          box.bindTooltip(named(entry.country, section) + ' · ' + size(section.size), { sticky: true });
          box.bindPopup(() => card(entry.country, section, doc));
          box.on('mouseover', () => box.setStyle({ fillOpacity: style.fillOpacity + 0.2 }));
          box.on('mouseout', () => box.setStyle({ fillOpacity: style.fillOpacity }));
        });
      }).catch(() => {
        entry.opened = null;
      });
      return entry.opened;
    };
    const all = L.latLngBounds([]);
    const entries = countries.filter((country) => country.bounds).map((country) => {
      const box = L.rectangle(corners(country.bounds), COUNTRY).addTo(map);
      const entry = { country, box };
      box.bindTooltip(country.title + ' · ' + size((country.whole || country).size), { sticky: true });
      box.on('click', () => {
        map.fitBounds(box.getBounds(), { maxZoom: 9 });
        open(entry);
      });
      all.extend(box.getBounds());
      return entry;
    });
    map.on('moveend', () => {
      if (map.getZoom() < 6) return;
      const view = map.getBounds();
      entries.forEach((entry) => {
        if (view.intersects(entry.box.getBounds())) open(entry);
      });
    });
    map.on('click', (event) => {
      const at = event.latlng.wrap();
      const place = at.lat.toFixed(3) + ', ' + at.lng.toFixed(3);
      const box = make('div', 'maps-pop');
      box.appendChild(make('strong', '', 'No map here yet'));
      box.appendChild(make('span', '', 'The maps the server will build next are named above the map.'));
      const ask = make('a', 'maps-pop-ask', 'Ask for this place (' + place + ')');
      ask.href = ASK + '?title=' + encodeURIComponent('Map request: ' + place);
      ask.target = '_blank';
      ask.rel = 'noopener';
      box.appendChild(ask);
      L.popup().setLatLng(event.latlng).setContent(box).openOn(map);
    });
    if (all.isValid()) map.fitBounds(all.pad(0.1), { maxZoom: 6 });
    else map.setView([50, 15], 4);
    return {
      // bring a country (or one box of it) into view and open its regions
      show(country, bounds) {
        const entry = entries.find((one) => one.country.id === country.id);
        document.getElementById('maps-map-box').scrollIntoView({ behavior: 'smooth', block: 'center' });
        map.fitBounds(corners(bounds || country.bounds), { maxZoom: 9, padding: [24, 24] });
        if (entry) open(entry);
      },
    };
  };
  // atlas(): a promise of the map, started on first need
  let atlas = () => Promise.reject(new Error('no map'));
  const mapped = (countries) => {
    const holder = document.getElementById('maps-map-box');
    if (!holder || !('IntersectionObserver' in window)) return;
    holder.hidden = false;
    let started = null;
    const start = () => {
      if (started) return started;
      started = new Promise((resolve, reject) => {
        const style = document.createElement('link');
        style.rel = 'stylesheet';
        style.href = LEAFLET + '.css';
        style.integrity = 'sha256-p4NxAoJBhIIN+hmNHrzRCf9tD/miZyoHS5obTRR9BMY=';
        style.crossOrigin = '';
        const code = document.createElement('script');
        code.src = LEAFLET + '.js';
        code.integrity = 'sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo=';
        code.crossOrigin = '';
        code.onload = () => resolve(chart(window.L, countries));
        code.onerror = () => {   // the list under it still works
          holder.hidden = true;
          reject(new Error('no map'));
        };
        document.head.appendChild(style);
        document.head.appendChild(code);
      });
      started.catch(() => {});
      return started;
    };
    atlas = start;
    const seen = new IntersectionObserver((found) => {
      if (found.some((one) => one.isIntersecting)) {
        seen.disconnect();
        start();
      }
    }, { rootMargin: '600px' });
    seen.observe(holder);
  };
  const show = (country, bounds) => atlas().then((map) => map.show(country, bounds)).catch(() => {});

  // ---- the ranking: the published countries side by side, by one number at a time
  const MEASURES = [
    { label: 'Buildings', of: (s) => s.buildings, say: whole },
    { label: 'Roads, km', of: (s) => s.road_km, say: km },
    { label: 'Mapped ground, km²', of: (s) => s.area_km2, say: (v) => whole(v) + ' km²' },
    { label: 'Buildings per km²', of: (s) => s.area_km2 ? s.buildings / s.area_km2 : 0, say: whole },
    { label: 'Trees, signs and street objects', of: (s) => s.points, say: whole },
    { label: 'Motorways and trunk roads, km', v: 2, of: (s) => s.highway_km, say: km },
    { label: 'Roads in tunnels, km', v: 2, of: (s) => s.tunnel_km, say: km },
    { label: 'Roads on bridges, km', v: 2, of: (s) => s.bridge_km, say: km },
    { label: 'Tallest building, m', v: 2, of: (s) => s.tallest_m || 0, say: metres },
    { label: 'Highest ground, m', v: 2, of: (s) => s.highest_m || 0, say: metres },
    { label: 'Pedestrian crossings', v: 2, of: (s) => s.crossings, say: whole },
    { label: 'Benches', v: 2, of: (s) => s.benches, say: whole },
  ];
  const ranking = (countries) => {
    const box = document.getElementById('maps-rank-box');
    const by = document.getElementById('maps-rank-by');
    const rows = document.getElementById('maps-rank');
    const note = document.getElementById('maps-rank-note');
    const pool = (measure) => countries.filter((country) => counts(country, measure.v));
    const offered = MEASURES.filter((measure) => pool(measure).length >= 2);
    if (!box || !by || !rows || !note || !offered.length) return;
    const draw = (measure) => {
      const counted = pool(measure);
      const sorted = counted.map((country) => [country, measure.of(country.stats) || 0]).sort((a, b) => b[1] - a[1]).slice(0, 10);
      const top = sorted.length ? sorted[0][1] : 0;
      rows.textContent = '';
      sorted.forEach(([country, value]) => {
        const item = make('li');
        const row = make('button', 'maps-rank-row');
        row.type = 'button';
        row.title = country.title + ': ' + holds(country.stats) + '. Click to see it on the map.';
        row.appendChild(make('span', 'maps-rank-name', country.title));
        const track = make('span', 'maps-rank-track');
        const bar = make('span', 'maps-rank-bar');
        bar.style.width = (top && value ? Math.max(0.5, 100 * value / top) : 0).toFixed(1) + '%';
        track.appendChild(bar);
        row.appendChild(track);
        row.appendChild(make('span', 'maps-rank-value', measure.say(value)));
        row.addEventListener('click', () => show(country));
        item.appendChild(row);
        rows.appendChild(item);
      });
      const left = countries.length - counted.length;
      note.textContent = (counted.length > 10 ? 'The first 10 of ' + counted.length + '. ' : '')
        + (left ? plural(left, 'map') + (left === 1 ? ' is' : ' are') + ' still waiting for this number.' : '');
    };
    const chosen = by.value;
    by.textContent = '';
    offered.forEach((measure) => by.appendChild(make('option', '', measure.label)));
    if (offered.some((measure) => measure.label === chosen)) by.value = chosen;
    by.onchange = () => draw(offered.find((measure) => measure.label === by.value) || offered[0]);
    by.onchange();
    box.hidden = false;
  };

  // ---- the road trip: every road of a map driven once, at the speed the visitor picks
  const trip = (countries, server) => {
    const box = document.getElementById('maps-trip-box');
    const pick = document.getElementById('maps-trip-map');
    const speed = document.getElementById('maps-trip-speed');
    const out = document.getElementById('maps-trip-out');
    const counted = countries.filter((country) => country.stats && country.stats.road_km);
    if (!box || !pick || !speed || !out || !counted.length) return;
    const chosen = pick.value;
    pick.textContent = '';
    const every = make('option', '', 'Every published map');
    every.value = '';
    pick.appendChild(every);
    counted.forEach((country) => {
      const option = make('option', '', country.title);
      option.value = country.id;
      pick.appendChild(option);
    });
    pick.value = counted.some((country) => country.id === chosen) ? chosen : '';
    // what the roads of the chosen maps are: one bar cut by the kind of way, widest roads first
    const kinds = document.getElementById('maps-trip-kinds');
    const sorts = (asked) => {
      if (!kinds) return;
      const split = asked.filter((country) => counts(country, 2));
      kinds.hidden = !split.length;
      kinds.textContent = '';
      if (!split.length) return;
      const sum = (key) => split.reduce((total, country) => total + (country.stats[key] || 0), 0);
      const parts = [['Motorways and trunk roads', sum('highway_km'), '#ffe9a8'], ['Main roads', sum('main_km'), '#d9a520'],
        ['Streets and smaller ways', sum('street_km') + sum('path_km'), '#8f661a']];
      const all = parts.reduce((total, part) => total + part[1], 0);
      if (!all) {
        kinds.hidden = true;
        return;
      }
      const share = (value) => (!value || value / all >= 0.1 ? Math.round(100 * value / all) : (100 * value / all).toFixed(1)) + '%';
      kinds.appendChild(make('span', 'maps-kinds-title', 'What these roads are'
        + (split.length < asked.length ? ' (in the ' + plural(split.length, 'map') + ' counted so far)' : '')));
      const bar = make('div', 'maps-kinds-bar');
      bar.setAttribute('role', 'img');
      bar.setAttribute('aria-label', parts.map(([label, value]) => label + ' ' + share(value)).join(', '));
      parts.forEach(([label, value, colour]) => {
        if (!value) return;
        const part = make('span');
        part.style.flexGrow = value;
        part.style.backgroundColor = colour;
        part.title = label + ': ' + km(value) + ' (' + share(value) + ')';
        bar.appendChild(part);
      });
      kinds.appendChild(bar);
      parts.forEach(([label, value, colour]) => {
        const row = make('div', 'maps-kinds-row');
        const swatch = make('span', 'maps-kinds-swatch');
        swatch.style.backgroundColor = colour;
        row.appendChild(swatch);
        row.appendChild(make('span', '', label));
        row.appendChild(make('span', 'maps-kinds-value', km(value) + ' · ' + share(value)));
        kinds.appendChild(row);
      });
      kinds.appendChild(make('span', 'maps-kinds-spans', km(sum('bridge_km')) + ' of it on bridges, ' + km(sum('tunnel_km')) + ' in tunnels.'));
    };
    const built = {};
    ((server && server.recent) || []).forEach((job) => {
      const id = String(job.place || '').split('/').pop();
      if (!(id in built)) built[id] = job.seconds;
    });
    const tell = () => {
      const one = counted.find((country) => country.id === pick.value);
      const length = one ? one.stats.road_km : counted.reduce((total, country) => total + country.stats.road_km, 0);
      const pace = Number(speed.value) || 90;
      document.getElementById('maps-trip-pace').textContent = pace + ' km/h';
      const lines = [whole(length) + ' km of roads and paths in ' + (one ? one.title : plural(counted.length, 'map')) + '.',
        'Driving each of them once at ' + pace + ' km/h, without a stop: ' + span(length / pace * 3600) + '.'];
      const round = length / EARTH_KM;
      if (round >= 0.05) lines.push('That is ' + (round >= 1 ? round.toFixed(1) + ' times' : Math.round(round * 100) + '% of the way') + ' round the Earth.');
      const seconds = one ? built[one.id] : (server && server.build_seconds);
      if (seconds) lines.push('The server built ' + (one ? 'this map' : 'its maps') + ' in ' + span(seconds) + '.');
      out.textContent = '';
      lines.forEach((line, n) => out.appendChild(make(n === 1 ? 'strong' : 'span', '', line)));
      sorts(one ? [one] : counted);
    };
    pick.onchange = tell;
    speed.oninput = tell;
    tell();
    box.hidden = false;
  };

  // ---- the list and the search over it
  const cards = [];
  const listed = (countries) => {
    countries.forEach((country) => {
      const box = make('details', 'maps-country');
      const head = make('summary');
      head.appendChild(make('span', 'maps-country-title', country.title));
      const meta = make('span', 'maps-country-meta');
      // with a one-file download the button carries the size: beside it, only how many regions there are
      if (country.sections > 1) meta.appendChild(make('span', '', plural(country.sections, 'region')));
      else if (!country.whole) meta.appendChild(make('span', '', size(country.size)));
      if (country.whole) {
        const get = download(country.whole, 'maps-country-get', 'Download · ' + size(country.whole.size));
        get.title = 'All of ' + country.title + ' in one file';
        get.addEventListener('click', (event) => event.stopPropagation());   // the link, not the fold
        meta.appendChild(get);
      } else if (country.sections > 1) {
        meta.appendChild(make('span', '', size(country.size)));
      }
      head.appendChild(meta);
      const holder = make('div', 'maps-sections');
      const tools = make('div', 'maps-country-tools');
      if (country.stats) tools.appendChild(make('span', '', holds(country.stats)));
      const where = make('button', 'maps-where', 'Show on the map');
      where.type = 'button';
      where.addEventListener('click', () => show(country));
      tools.appendChild(where);
      box.appendChild(head);
      box.appendChild(tools);
      box.appendChild(holder);
      const card = { country, box, loaded: null };
      card.load = () => {
        if (!card.loaded) card.loaded = regions(country, holder);
        return card.loaded;
      };
      box.addEventListener('toggle', () => {
        if (box.open) card.load();
        else if (holder.querySelector('.maps-status')) card.loaded = null;
      });
      cards.push(card);
      list.appendChild(box);
    });
  };
  const search = (countries) => {
    const input = document.getElementById('maps-find');
    const note = document.getElementById('maps-find-note');
    if (!input || !note) return;
    document.getElementById('maps-find-box').hidden = false;
    let every = null;   // the regions of every country, read when the search is first used
    const names = () => {
      if (!every) {
        every = Promise.all(countries.map((country) => indexOf(country).then((doc) => ({ country, doc })).catch(() => null)))
          .then((found) => found.filter(Boolean));
      }
      return every;
    };
    let turn = 0;
    const run = (go) => {
      const asked = input.value.trim().toLowerCase();
      const mine = ++turn;
      if (!asked) {
        cards.forEach((card) => { card.box.hidden = false; });
        note.textContent = '';
        return;
      }
      names().then((found) => {
        if (mine !== turn) return;
        const hits = [];
        found.forEach(({ country, doc }) => {
          const regions = doc.sections.filter((section) => !bare(section) && named(country, section).toLowerCase().includes(asked));
          if (country.title.toLowerCase().includes(asked) || regions.length) hits.push({ country, regions });
        });
        cards.forEach((card) => { card.box.hidden = !hits.some((hit) => hit.country.id === card.country.id); });
        const places = hits.reduce((total, hit) => total + hit.regions.length, 0);
        note.textContent = hits.length
          ? plural(hits.length, 'map') + (places ? ', ' + plural(places, 'region') : '') + '. Press Enter to see the first on the map.'
          : 'Nothing published by that name yet. Click the place on the map to ask for it.';
        if (go && hits.length) {
          const first = hits[0];
          show(first.country, first.regions.length === 1 ? first.regions[0].bounds : null);
          const card = cards.find((one) => one.country.id === first.country.id);
          if (card) card.box.open = true;
        }
      });
    };
    input.addEventListener('input', () => run(false));
    input.addEventListener('keydown', (event) => {
      if (event.key === 'Enter') {
        event.preventDefault();
        run(true);
      }
    });
  };

  // What the build server is doing: read beside the index, and the page works without it.
  // Both files are asked for again on every visit (the edge answers "not changed" in a few bytes):
  // a copy a browser kept for hours would show a server that stopped.
  const FRESH = { cache: 'no-cache' };
  const server = fetch(ROOT + 'status.json', FRESH).then((answer) => answer.ok ? answer.json() : null).catch(() => null);

  fetch(ROOT + 'index.json', FRESH).then((answer) => {
    if (!answer.ok) throw new Error(answer.status);
    return answer.json();
  }).then((index) => {
    const countries = (index.countries || []).slice().sort((a, b) => a.title.localeCompare(b.title));
    tiles(index, null);
    if (!countries.length) {
      status.textContent = 'No maps are published yet.';
      return;
    }
    mapped(countries);
    ranking(countries);
    trip(countries, null);
    server.then((doc) => {
      if (doc) {
        tiles(index, doc);
        building(index, doc);
        trip(countries, doc);
      }
    });
    const total = countries.reduce((sum, country) => sum + country.size, 0);
    status.textContent = plural(countries.length, 'map') + ', ' + size(total) + ' in all. Updated ' + day(index.updated) + '.';
    listed(countries);
    search(countries);
  }).catch(() => {
    status.textContent = 'The list of maps did not load. Reload the page to try again.';
  });
})();
