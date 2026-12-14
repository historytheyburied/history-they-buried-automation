# HyperFrames migration path (not wired yet)

Evaluated 2026-12-14: heygen-com/hyperframes, Apache-2.0, Node >=22.19 +
FFmpeg, HTML/CSS/GSAP -> deterministic MP4 via headless Chrome.
`npx hyperframes init` works; local render could not run in the Muse
sandbox because HyperFrames refuses the group-writable ~/.cache and no
Chrome is installed. GitHub Actions runners have a private HOME, so it
would likely work there after `hyperframes browser ensure` (Chrome
download ~150 MB, cache it with actions/cache).

Decision: keep the working FFmpeg/PIL/ASS dossier modules for now
(render time is measured and predictable). Templates in templates/ mirror
the module beats (chapter decode, board, newspaper) driven by the same
package JSON fields (on_screen_text, popups, stamp word), so a later
swap only replaces motion.module_clip() with a HyperFrames render call
per module scene and keeps FFmpeg assembly/audio/QC unchanged.
Vendor GSAP locally before wiring (no CDN dependency in CI).
Do NOT use Remotion (license limits) or GPU AI video (no GPU on Actions).
