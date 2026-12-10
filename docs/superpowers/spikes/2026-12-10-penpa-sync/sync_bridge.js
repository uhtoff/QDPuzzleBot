// THROWAWAY spike: keep this penpa in sync with others via the relay.
(function () {
    const LAYERS = ["pu_q", "pu_q_col", "pu_a", "pu_a_col"];
    let ws, last = null, lastPu = null, lastShape = null, applying = false, ready = false;
    let tickMs = 0, sent = 0, recv = 0, peers = 0;

    const badge = document.createElement("div"); badge.id = "syncbadge";
    badge.style.cssText = "position:fixed;right:6px;bottom:6px;z-index:99999;background:#222;color:#fff;font:12px monospace;padding:4px 8px;border-radius:4px;opacity:.85";
    document.body.appendChild(badge);
    function show(status) {
        badge.textContent = `${status} · peers ${peers} · tick ${tickMs.toFixed(1)}ms · sent ${sent} · recv ${recv}`;
    }

    function shape() { return JSON.stringify([pu.gridtype, pu.nx, pu.ny, pu.space]); }

    function snap() {
        const s = {};
        for (const L of LAYERS) {
            s[L] = {};
            for (const arr in pu[L]) {
                if (arr.startsWith("command_")) continue;
                const v = pu[L][arr];
                if (Array.isArray(v) || typeof v !== "object" || v === null) {
                    s[L][arr] = { "*": JSON.stringify(v) };
                } else {
                    const o = {};
                    for (const k in v) o[k] = JSON.stringify(v[k]);
                    s[L][arr] = o;
                }
            }
        }
        return s;
    }

    function diff(a, b) { // ops turning a into b
        const ops = {};
        for (const L of LAYERS) {
            const A = a[L] || {}, B = b[L] || {};
            const arrs = new Set([...Object.keys(A), ...Object.keys(B)]);
            for (const arr of arrs) {
                const x = A[arr] || {}, y = B[arr] || {};
                for (const k in y) if (x[k] !== y[k]) ops[`${L}|${arr}|${k}`] = y[k];
                for (const k in x) if (!(k in y)) ops[`${L}|${arr}|${k}`] = null;
            }
        }
        return ops;
    }

    function applyOps(ops) {
        for (const key in ops) {
            const [L, arr, k] = key.split("|");
            const val = ops[key];
            if (k === "*") {
                pu[L][arr] = val === null ? [] : JSON.parse(val);
            } else {
                if (!pu[L][arr] || Array.isArray(pu[L][arr])) pu[L][arr] = {};
                if (val === null) delete pu[L][arr][k];
                else pu[L][arr][k] = JSON.parse(val);
            }
        }
    }

    function rebaseline() { last = snap(); lastPu = pu; lastShape = shape(); }

    async function loadRemote(base, ops) {
        applying = true;
        try {
            if (base) await load(base.split("#")[1]);
            applyOps(ops || {});
            pu.redraw();
            rebaseline();
        } finally { applying = false; }
    }

    function sendBase() {
        const cur = snap();
        const ops = diff({}, cur);
        ws.send(JSON.stringify({ t: "base", base: pu.maketext(), ops }));
        last = cur; lastPu = pu; lastShape = shape();
        sent++;
    }

    function tick() {
        if (!ready || applying || ws.readyState !== 1) return;
        const t0 = performance.now();
        if (pu !== lastPu || shape() !== lastShape) {
            sendBase();
        } else {
            const cur = snap();
            const ops = diff(last, cur);
            if (Object.keys(ops).length) {
                ws.send(JSON.stringify({ t: "ops", ops }));
                sent++;
            }
            last = cur;
        }
        tickMs = performance.now() - t0;
        show("live");
    }

    function connect() {
        ws = new WebSocket((location.protocol === "https:" ? "wss://" : "ws://") + location.host + "/ws");
        ws.onmessage = async (ev) => {
            const msg = JSON.parse(ev.data);
            if (msg.peers !== undefined) peers = msg.peers;
            if (msg.t === "init") {
                if (msg.base) await loadRemote(msg.base, msg.ops);
                else { rebaseline(); sendBase(); }
                ready = true;
            } else if (msg.t === "base") {
                recv++; await loadRemote(msg.base, msg.ops);
            } else if (msg.t === "ops") {
                recv++;
                applying = true;
                try {
                    applyOps(msg.ops);
                    pu.redraw();
                    // fold remote values into baseline so they are not echoed
                    for (const key in msg.ops) {
                        const [L, arr, k] = key.split("|");
                        last[L] = last[L] || {};
                        last[L][arr] = last[L][arr] || {};
                        if (msg.ops[key] === null) delete last[L][arr][k];
                        else last[L][arr][k] = msg.ops[key];
                    }
                } finally { applying = false; }
            }
            show("live");
        };
        ws.onclose = () => { ready = false; show("disconnected — reload"); };
    }

    const wait = setInterval(() => {
        if (typeof pu !== "undefined" && pu && pu.pu_q && typeof pu.maketext === "function") {
            clearInterval(wait);
            connect();
            setInterval(tick, 100);
        }
    }, 100);
    show("starting");
})();
