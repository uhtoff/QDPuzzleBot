# Manual checklist — extension 1.2.2 board tab reuse

Setup: staging (with this branch) deployed to puzzbot.com; extension 1.2.2 loaded unpacked
over the fixed folder (stetson `$HOME\puzzbot-ext`; fedora "C:\Users\russh\Puzzle Chat Chrome"),
origin set to puzzbot.com. Chrome first, then Firefox.

1. Board of hunt H open (plus another tab in that window). Click a Discord "Open in dashboard"
   image link for H → existing tab comes forward, NO reload (scroll/filters kept), image
   opens, new tab closes.
2. Same link again after closing the editor → image opens again.
3. Two different links clicked quickly → both go to the board tab; nothing wrongly closed
   (the first may be superseded — known minor).
4. Board of H closed → link opens in a new tab as before.
5. Middle-click from the board (opened from a dashboard tab) → second tab stays.
6. Link landing as the only tab of a new window → stays.
7. Link for a different hunt → new tab as before.
8. With a second board of H open elsewhere: reload a board tab; open an image in it (query
   set then cleared); Hunts list → back to H in the same tab → nothing closes.
9. Restart the browser with two board tabs of H → both survive the restore.
10. Pinned Images list link in Discord → same as 1.
11. 1.2.2 against live (quarantinedecrypters.com, dashboard without data-puzzbot-links) →
    board tab reloads to the link in place, new tab closes.
12. Firefox, check 1 specifically (no reload): confirms the content-script → page
    postMessage passes `event.source === window` there.
