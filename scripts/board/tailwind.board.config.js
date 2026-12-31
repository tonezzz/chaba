// Tailwind build config for the board page's PRECOMPILED utilities
// stylesheet (tw.board.css). The board used to load
// cdn.tailwindcss.com, whose runtime observer re-scanned the DOM after
// every board render and re-injected the generated <style> — the
// whole-column flash. All board markup lives in scripts/render-board2.py
// (PAGE + JS templates), so that file is the entire content scan set.
module.exports = {
  content: ["./scripts/render-board2.py"],
};
