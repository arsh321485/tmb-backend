'use strict';
// Polls every source on its own schedule, merges new records into a persistent
// store (deduplicated by id), prunes old ones, and tracks per-source health.
// A failing source keeps serving its last good data; it only shows as
// "not live" once its data is older than 3 polling intervals.

const fs = require('fs');
const path = require('path');
const { SOURCES } = require('./sources');

const DAY = 864e5;

class Collector {
  constructor({ dataFile, log = console } = {}) {
    this.dataFile = dataFile;
    this.log = log;
    this.items = new Map();          // id -> item
    this.status = {};                // source key -> health
    this.timers = [];
    this.retries = {};
    this.started = false;
    this.running = new Set();
    this.version = 0;                // bumps on every change
    this.updatedAt = new Date().toISOString();
    this.listeners = new Set();
    for (const k of Object.keys(SOURCES)) {
      this.status[k] = { lastAttempt: null, lastSuccess: null, lastError: null, failures: 0, fetched: 0 };
    }
    this._load();
  }

  _load() {
    try {
      const j = JSON.parse(fs.readFileSync(this.dataFile, 'utf8'));
      for (const it of j.items || []) this.items.set(it.id, it);
      for (const k of Object.keys(this.status)) Object.assign(this.status[k], (j.status || {})[k] || {});
      this.log.info(`[store] loaded ${this.items.size} items from ${this.dataFile}`);
    } catch (e) {
      if (e.code !== 'ENOENT') this.log.warn('[store] could not read store, starting empty:', e.message);
    }
  }

  _save() {
    const tmp = this.dataFile + '.tmp';
    fs.mkdirSync(path.dirname(this.dataFile), { recursive: true });
    fs.writeFileSync(tmp, JSON.stringify({ savedAt: new Date().toISOString(), status: this.status, items: [...this.items.values()] }));
    fs.renameSync(tmp, this.dataFile);   // atomic replace
  }

  async refresh(key) {
    const src = SOURCES[key];
    if (!src || this.running.has(key)) return;
    this.running.add(key);
    const st = this.status[key];
    st.lastAttempt = new Date().toISOString();
    try {
      const fetched = (await src.fetch()).filter(x => x && x.id && x.d && x.title);
      if (!fetched.length) throw new Error('upstream returned no usable records');
      const now = new Date().toISOString();
      let added = 0;
      for (const it of fetched) {
        const prev = this.items.get(it.id);
        if (!prev) added++;
        this.items.set(it.id, { ...it, firstSeen: prev ? prev.firstSeen : now });
      }
      this._prune();
      Object.assign(st, { lastSuccess: now, lastError: null, failures: 0, fetched: fetched.length });
      this.version++;
      this.updatedAt = now;
      this._save();
      this.log.info(`[${key}] ok: ${fetched.length} records, ${added} new`);
      if (added) for (const fn of this.listeners) { try { fn({ source: key, added }); } catch (e) { /* ignore */ } }
    } catch (e) {
      st.failures++;
      st.lastError = e.name === 'AbortError' ? 'timeout' : (e.message + (e.cause && e.cause.code ? ' (' + e.cause.code + ')' : ''));
      // Retry sooner than the normal interval: 1, 2, 4, 8… minutes, capped at the interval.
      const every = Math.max(1, SOURCES[key].intervalMin);
      if (this.started) { clearTimeout(this.retries[key]); this.retries[key] = setTimeout(() => this.refresh(key), Math.min(every, 2 ** (st.failures - 1)) * 6e4); }
      this.version++;
      this.updatedAt = new Date().toISOString();
      this.log.warn(`[${key}] failed (${st.failures}x): ${st.lastError}`);
    } finally {
      this.running.delete(key);
    }
  }

  _prune() {
    const now = Date.now();
    for (const [id, it] of this.items) {
      const keep = (SOURCES[it.type] || {}).retainDays || 90;
      if (now - Date.parse(it.d) > keep * DAY) this.items.delete(id);
    }
  }

  start() {
    this.started = true;
    const keys = Object.keys(SOURCES);
    keys.forEach((k, i) => {
      const every = Math.max(1, SOURCES[k].intervalMin) * 6e4;
      // Stagger first runs; skip the immediate run if the stored data is still fresh.
      const last = Date.parse(this.status[k].lastSuccess || 0);
      const due = Math.max(0, last + every - Date.now());
      const first = setTimeout(() => this.refresh(k), Math.min(due, every) + i * 1500);
      const repeat = setInterval(() => this.refresh(k), every);
      this.timers.push(first, repeat);
    });
  }

  stop() {
    this.started = false;
    this.timers.forEach(t => { clearTimeout(t); clearInterval(t); }); this.timers = [];
    Object.values(this.retries).forEach(clearTimeout); this.retries = {};
  }

  onNew(fn) { this.listeners.add(fn); return () => this.listeners.delete(fn); }

  isLive(key) {
    const st = this.status[key];
    if (!st.lastSuccess) return false;
    const every = Math.max(1, SOURCES[key].intervalMin) * 6e4;
    return Date.now() - Date.parse(st.lastSuccess) < every * 3 + 5 * 6e4;
  }

  sourceStatus() {
    const out = {};
    for (const k of Object.keys(SOURCES)) {
      const st = this.status[k];
      out[k] = {
        name: SOURCES[k].name,
        href: SOURCES[k].href,
        live: this.isLive(k),
        count: 0,
        lastSuccess: st.lastSuccess,
        lastError: st.lastError,
        everyMinutes: SOURCES[k].intervalMin
      };
    }
    for (const it of this.items.values()) if (out[it.type]) out[it.type].count++;
    return out;
  }

  query({ type, days, limit, q, since } = {}) {
    let it = [...this.items.values()];
    if (type) { const set = new Set(String(type).split(',')); it = it.filter(x => set.has(x.type)); }
    if (days) { const cut = Date.now() - days * DAY; it = it.filter(x => Date.parse(x.d) >= cut); }
    if (since) { const s = Date.parse(since); if (!isNaN(s)) it = it.filter(x => Date.parse(x.firstSeen || x.d) > s); }
    if (q) { const s = String(q).toLowerCase(); it = it.filter(x => (x.title + ' ' + x.meta).toLowerCase().includes(s)); }
    it.sort((a, b) => Date.parse(b.d) - Date.parse(a.d));
    return limit ? it.slice(0, limit) : it;
  }

  stats() {
    const now = Date.now();
    const all = [...this.items.values()];
    const w = (t, ms) => all.filter(x => x.type === t && now - Date.parse(x.d) < ms);
    const b30 = w('breach', 30 * DAY), k30 = w('kev', 30 * DAY);
    return {
      ransomware24h: w('ransomware', DAY).length,
      ransomwareTotal: all.filter(x => x.type === 'ransomware').length,
      attacks7d: w('attack', 7 * DAY).length,
      breaches30d: b30.length,
      accounts30d: b30.reduce((s, x) => s + (x.n || 0), 0),
      kev30d: k30.length,
      kevRansomware30d: k30.filter(x => x.rw).length,
      countries: new Set(all.map(x => x.c).filter(Boolean)).size
    };
  }
}

module.exports = { Collector };
