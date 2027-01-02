#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
import html
import os
from applist import print_apptable


def _read_fw_version():
    for p in ("/etc/fw-ver.txt", "/etc/ftc-version"):
        if os.path.isfile(p):
            try:
                with open(p, "r", encoding="utf-8") as fh:
                    ver = fh.read().strip()
                    if ver:
                        return ver
            except OSError:
                pass
    return ""


fw_ver = _read_fw_version()
meta_badge = f"FW {html.escape(fw_ver)}" if fw_ver else ""
www_dir = os.path.dirname(os.path.realpath(__file__))

tool_cards = []
if os.path.isfile(os.path.join(www_dir, "screenshare.html")):
    tool_cards.append("""        <a class="tool-card" href="screenshare.html">
          <div class="tool-icon">
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="2" y="3" width="20" height="14" rx="2"/><line x1="8" y1="21" x2="16" y2="21"/><line x1="12" y1="17" x2="12" y2="21"/></svg>
          </div>
          <div class="tool-meta">
            <div class="tool-title">Live Cockpit</div>
            <div class="tool-desc">Display, touch, I/O &amp; camera</div>
          </div>
        </a>""")
if os.path.isfile(os.path.join(www_dir, "terminal.html")):
    tool_cards.append("""        <a class="tool-card" href="terminal.html">
          <div class="tool-icon green">
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="4 17 10 11 4 5"/><line x1="12" y1="19" x2="20" y2="19"/></svg>
          </div>
          <div class="tool-meta">
            <div class="tool-title">Terminal</div>
            <div class="tool-desc">Interactive browser shell</div>
          </div>
        </a>""")
if os.path.isfile(os.path.join(www_dir, "files.html")):
    tool_cards.append("""        <a class="tool-card" href="files.html">
          <div class="tool-icon amber">
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/></svg>
          </div>
          <div class="tool-meta">
            <div class="tool-title">File Explorer</div>
            <div class="tool-desc">Upload, download &amp; editor</div>
          </div>
        </a>""")
tool_cards.append("""        <a class="tool-card" href="screenshot.html">
          <div class="tool-icon purple">
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2z"/><circle cx="12" cy="13" r="4"/></svg>
          </div>
          <div class="tool-meta">
            <div class="tool-title">Screenshot</div>
            <div class="tool-desc">Capture current TXT screen</div>
          </div>
        </a>""")
tools_html = "\n".join(tool_cards)

print("Content-Type: text/html; charset=utf-8")
print("Cache-Control: no-store")
print("")

print(f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>fischertechnik TXT – Community Firmware</title>
  <link rel="icon" href="/favicon.ico" type="image/x-icon" />
  <style>
    :root {{
      --panel: rgba(8, 38, 76, 0.48);
      --card: rgba(255, 255, 255, 0.12);
      --card-hover: rgba(255, 255, 255, 0.22);
      --border: rgba(255, 255, 255, 0.24);
      --text: #ffffff;
      --muted: rgba(255, 255, 255, 0.8);
      --accent: #fcce04;
      --ok: #4ade80;
    }}

    * {{ box-sizing: border-box; }}

    html, body {{
      margin: 0;
      padding: 0;
      min-height: 100%;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      color: var(--text);
      background: linear-gradient(to bottom, #448acc 0%, #5c96cc 20%, #0c6acc 100%);
      background-repeat: no-repeat;
      background-attachment: fixed;
    }}

    header {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      padding: 12px 18px;
      background: rgba(6, 36, 74, 0.52);
      backdrop-filter: blur(6px);
      border-bottom: 1px solid var(--border);
      flex-wrap: wrap;
      position: sticky;
      top: 0;
      z-index: 20;
    }}

    .brand {{
      display: flex;
      align-items: center;
      gap: 12px;
      flex-wrap: wrap;
    }}

    .brand h1 {{
      margin: 0;
      font-size: 22px;
      font-weight: 800;
      letter-spacing: 0.3px;
      white-space: nowrap;
      text-shadow:
        1.5px  0px 0 #fff,
       -1.5px  0px 0 #fff,
        0px  1.5px 0 #fff,
        0px -1.5px 0 #fff,
       -1.5px -1.5px 0 #fff,
        1.5px -1.5px 0 #fff,
       -1.5px  1.5px 0 #fff,
        1.5px  1.5px 0 #fff,
        3px 3px 6px rgba(0, 0, 0, 0.45);
    }}

    .ft-r {{ color: red; }}
    .ft-b {{ color: #046ab4; }}
    .ft-y {{ color: #fcce04; }}

    .pill {{
      font-size: 12.5px;
      font-weight: 600;
      color: #ffffff;
      padding: 4px 11px;
      border-radius: 999px;
      background: rgba(255, 255, 255, 0.16);
      border: 1px solid rgba(255, 255, 255, 0.34);
      white-space: nowrap;
      text-decoration: none;
    }}
    a.pill:hover {{
      background: rgba(255, 255, 255, 0.28);
      color: #ffffff;
    }}
    .pill-ftc {{
      color: #fcce04;
      background: rgba(252, 206, 4, 0.18);
      border-color: rgba(252, 206, 4, 0.65);
      font-weight: 700;
    }}
    a.pill-ftc:hover {{
      background: rgba(252, 206, 4, 0.3);
      color: #fff08a;
    }}

    main {{
      max-width: 1120px;
      margin: 18px auto 32px auto;
      padding: 0 16px;
      display: flex;
      flex-direction: column;
      gap: 18px;
    }}

    .section-card {{
      background: var(--panel);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 16px;
      box-shadow: 0 10px 28px rgba(0, 0, 0, 0.32);
    }}

    .section-head {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      margin-bottom: 14px;
      flex-wrap: wrap;
    }}

    .section-head h2 {{
      margin: 0;
      font-size: 15px;
      font-weight: 700;
      letter-spacing: 0.3px;
      color: #e2e8f0;
    }}

    .tools-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
      gap: 12px;
    }}

    .tool-card {{
      display: flex;
      align-items: center;
      gap: 14px;
      padding: 14px 16px;
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 10px;
      text-decoration: none;
      color: var(--text);
      transition: transform 0.12s ease, background 0.12s ease, border-color 0.12s ease;
    }}
    .tool-card:hover {{
      background: var(--card-hover);
      border-color: rgba(56, 189, 248, 0.55);
      transform: translateY(-2px);
    }}

    .tool-icon {{
      width: 42px;
      height: 42px;
      border-radius: 10px;
      display: flex;
      align-items: center;
      justify-content: center;
      flex-shrink: 0;
      background: rgba(56, 189, 248, 0.14);
      border: 1px solid rgba(56, 189, 248, 0.3);
      color: #7dd3fc;
    }}
    .tool-icon.green {{
      background: rgba(34, 197, 94, 0.14);
      border-color: rgba(34, 197, 94, 0.32);
      color: #86efac;
    }}
    .tool-icon.amber {{
      background: rgba(250, 204, 21, 0.14);
      border-color: rgba(250, 204, 21, 0.32);
      color: #fde047;
    }}
    .tool-icon.purple {{
      background: rgba(168, 85, 247, 0.14);
      border-color: rgba(168, 85, 247, 0.32);
      color: #d8b4fe;
    }}

    .tool-meta {{
      min-width: 0;
    }}
    .tool-title {{
      font-size: 14.5px;
      font-weight: 700;
      margin-bottom: 2px;
    }}
    .tool-desc {{
      font-size: 12px;
      color: var(--muted);
      line-height: 1.3;
    }}

    .filter-input {{
      background: rgba(0, 0, 0, 0.35);
      border: 1px solid var(--border);
      color: var(--text);
      border-radius: 8px;
      padding: 6px 11px;
      font-size: 13px;
      min-width: 200px;
      outline: none;
    }}
    .filter-input:focus {{ border-color: var(--accent); }}

    .alert-warn {{
      margin-bottom: 12px;
      padding: 10px 14px;
      border-radius: 8px;
      background: rgba(250, 204, 21, 0.12);
      border: 1px solid rgba(250, 204, 21, 0.4);
      color: #fde047;
      font-size: 13px;
      font-weight: 600;
    }}

    .app-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(124px, 1fr));
      gap: 10px;
    }}

    .app-card {{
      position: relative;
      display: flex;
      flex-direction: column;
      align-items: center;
      text-align: center;
      gap: 6px;
      padding: 14px 10px 12px 10px;
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 10px;
      text-decoration: none;
      color: var(--text);
      transition: transform 0.12s ease, background 0.12s ease, border-color 0.12s ease;
    }}
    .app-card:hover {{
      background: var(--card-hover);
      border-color: rgba(56, 189, 248, 0.5);
      transform: translateY(-2px);
    }}
    .app-card.running {{
      border-color: rgba(34, 197, 94, 0.75);
      box-shadow: 0 0 14px rgba(34, 197, 94, 0.22);
    }}

    .run-badge {{
      position: absolute;
      top: 6px;
      right: 6px;
      font-size: 10px;
      font-weight: 700;
      padding: 2px 6px;
      border-radius: 999px;
      background: rgba(34, 197, 94, 0.22);
      border: 1px solid rgba(34, 197, 94, 0.6);
      color: #86efac;
    }}

    .app-icon {{
      width: 56px;
      height: 56px;
      object-fit: contain;
      border-radius: 10px;
    }}

    .app-name {{
      font-size: 13px;
      font-weight: 600;
      line-height: 1.25;
      word-break: break-word;
    }}

    .app-cat {{
      font-size: 11px;
      color: var(--muted);
    }}

    .upload-form {{
      display: flex;
      align-items: center;
      gap: 12px;
      flex-wrap: wrap;
    }}

    .file-picker {{
      display: inline-flex;
      align-items: center;
      gap: 10px;
      padding: 9px 14px;
      border-radius: 8px;
      background: rgba(0, 0, 0, 0.3);
      border: 1px dashed rgba(255, 255, 255, 0.28);
      cursor: pointer;
      font-size: 13px;
      color: #cbd5e1;
      flex: 1 1 260px;
    }}
    .file-picker:hover {{
      border-color: var(--accent);
      color: #fff;
    }}

    .btn {{
      appearance: none;
      border: 1px solid rgba(56, 189, 248, 0.55);
      background: rgba(56, 189, 248, 0.22);
      color: #e0f2fe;
      padding: 9px 16px;
      border-radius: 8px;
      font-size: 13.5px;
      font-weight: 700;
      cursor: pointer;
      transition: background 0.12s ease;
    }}
    .btn:hover {{ background: rgba(56, 189, 248, 0.35); }}
  </style>
</head>
<body>
  <header>
    <div class="brand">
      <h1><span class="ft-r">fischer</span><span class="ft-b">technik</span> <span class="ft-y">TXT</span></h1>
      <a class="pill pill-ftc" href="https://github.com/ftCommunity/ftcommunity-TXT" target="_blank" rel="noopener">ftCommunity &middot; community edition</a>
    </div>
    <div class="brand">
      {f'<span class="pill">{meta_badge}</span>' if meta_badge else ''}
    </div>
  </header>

  <main>
    <section class="section-card">
      <div class="section-head">
        <h2>Web Tools</h2>
      </div>
      <div class="tools-grid">
{tools_html}
      </div>
    </section>

    <section class="section-card">
      <div class="section-head">
        <h2>Installed Apps</h2>
        <input class="filter-input" id="app-filter" type="search" placeholder="Filter apps..." />
      </div>
""")

print_apptable()

print("""
    </section>

    <section class="section-card">
      <div class="section-head">
        <h2>App Upload (ZIP)</h2>
      </div>
      <form class="upload-form" action="upload.py" method="post" enctype="multipart/form-data">
        <label class="file-picker">
          <input name="appfile" id="appfile-input" type="file" accept=".zip,application/zip" style="display:none" required />
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" y1="3" x2="12" y2="15"/></svg>
          <span id="appfile-label">Choose a ZIP file containing a TXT app...</span>
        </label>
        <button class="btn" type="submit">Upload &amp; Install</button>
      </form>
    </section>
  </main>

  <script>
    (function () {
      const filter = document.getElementById("app-filter");
      const cards = document.querySelectorAll("#app-grid .app-card");
      if (filter) {
        filter.addEventListener("input", () => {
          const q = filter.value.trim().toLowerCase();
          cards.forEach((c) => {
            const hay = c.dataset.search || "";
            c.style.display = !q || hay.includes(q) ? "" : "none";
          });
        });
      }
      const inp = document.getElementById("appfile-input");
      const lbl = document.getElementById("appfile-label");
      if (inp && lbl) {
        inp.addEventListener("change", () => {
          lbl.textContent = inp.files && inp.files[0] ? inp.files[0].name : "Choose a ZIP file containing a TXT app...";
        });
      }
    })();
  </script>
</body>
</html>""")
