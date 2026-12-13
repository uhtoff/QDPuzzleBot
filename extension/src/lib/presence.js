// Which puzzles the solver is looking at right now, for the dashboard's per-puzzle presence count.
// A puzzle counts while one of its tabs is the front tab of any window; two windows on the same
// puzzle are still one person on that puzzle.

// A registry entry that stands for a puzzle's own sheet or page. Board entries (no id), drawer
// entries and the hunt spreadsheet do not.
export function countsForPresence(entry) {
  return !!entry && entry.id != null && !!entry.channel_id && !entry.drawer && entry.hunt_sheet !== true;
}

// Sorted, unique channel ids of the puzzles behind the active tabs.
export function presenceChannels(activeTabIds, registry) {
  const out = new Set();
  for (const tabId of activeTabIds) {
    const entry = registry.get(tabId);
    if (countsForPresence(entry)) out.add(String(entry.channel_id));
  }
  return [...out].sort();
}

const same = (a, b) => a && a.length === b.length && a.every((c, i) => c === b[i]);

// Sends the full presence set, debounced, and only when it changed since the last send.
export function createPresenceSender({ send, delayMs = 1000, setTimer = setTimeout, clearTimer = clearTimeout }) {
  let timer = null;
  let last = null;
  const emit = (channels) => {
    last = channels;
    send({ type: "presence", channels });
  };
  return {
    update(channels) {
      if (timer !== null) clearTimer(timer);
      timer = setTimer(() => {
        timer = null;
        if (!same(last, channels)) emit(channels);
      }, delayMs);
    },
    // A new socket: the server knows nothing of what an old one said.
    connected(channels) {
      if (timer !== null) clearTimer(timer);
      timer = null;
      emit(channels);
    },
  };
}
