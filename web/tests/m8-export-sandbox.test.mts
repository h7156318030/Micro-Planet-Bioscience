import { test } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import {
  MCP_APP_CSP,
  MCP_APP_SANDBOX,
  buildSandboxedMcpHtml,
  parseMvsjScene,
  resolveMvsjStructureUrl,
  structureProxyUrl,
  validateMcpUiUri,
} from "../src/lib/api/export-v2.ts";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const webRoot = path.resolve(__dirname, "..");

test("validateMcpUiUri accepts ui:// and rejects non-ui:// schemes", () => {
  assert.equal(validateMcpUiUri("ui://demo/widget"), "ui://demo/widget");
  assert.equal(validateMcpUiUri("  ui://bio/viewer?id=1  "), "ui://bio/viewer?id=1");
  for (const bad of ["", "ui://", "https://example.com", "http://127.0.0.1:8765", "javascript:alert(1)", "data:text/html,hi"]) {
    assert.throws(() => validateMcpUiUri(bad), /ui:\/\//);
  }
});

test("buildSandboxedMcpHtml enforces strict CSP and strips attacker CSP/base tags", () => {
  const malicious = `
    <html>
      <head>
        <base href="https://evil.com/">
        <meta http-equiv="Content-Security-Policy" content="default-src *">
      </head>
      <body><div>Widget</div></body>
    </html>
  `;
  const wrapped = buildSandboxedMcpHtml(malicious);
  assert.ok(wrapped.includes(`<meta http-equiv="Content-Security-Policy" content="${MCP_APP_CSP}">`));
  assert.ok(wrapped.includes("connect-src 'none'"));
  assert.ok(!wrapped.includes("default-src *"));
  assert.ok(!/<base\b/i.test(wrapped));

  const fragment = buildSandboxedMcpHtml("<p>Hello</p>");
  assert.ok(fragment.startsWith("<!doctype html>"));
  assert.ok(fragment.includes(`<meta http-equiv="Content-Security-Policy" content="${MCP_APP_CSP}">`));
  assert.ok(fragment.includes("<p>Hello</p>"));
});

test("McpAppFrame source enforces allow-scripts + no-referrer and forbids privilege escalation flags", () => {
  assert.equal(MCP_APP_SANDBOX, "allow-scripts");
  const frameSrc = fs.readFileSync(path.join(webRoot, "src/components/results/mcp-app-frame.tsx"), "utf-8");
  assert.ok(frameSrc.includes("sandbox={MCP_APP_SANDBOX}"));
  assert.ok(frameSrc.includes('referrerPolicy="no-referrer"'));
  assert.ok(frameSrc.includes("srcDoc={state.wrappedHtml}"));
  for (const forbidden of ["allow-same-origin", "allow-top-navigation", "allow-forms"]) {
    assert.ok(!frameSrc.includes(forbidden), `Forbidden sandbox flag ${forbidden} found in mcp-app-frame.tsx`);
  }
});

test("parseMvsjScene parses MolViewSpec v1 scenes and extracts highlights", () => {
  const sample = {
    metadata: { version: "1", title: "TP53 1TUP", generator: "Micro-Planet Bioscience 0.2.1" },
    root: {
      kind: "root",
      children: [
        {
          kind: "download",
          params: { url: "https://files.rcsb.org/download/1TUP.cif" },
          children: [
            {
              kind: "parse",
              params: { format: "mmcif" },
              children: [
                {
                  kind: "structure",
                  params: { type: "model" },
                  children: [
                    {
                      kind: "representation",
                      params: { type: "cartoon" },
                      children: [{ kind: "color", params: { color: "#2a9d8f" } }],
                    },
                    {
                      kind: "component",
                      params: { selector: { label_seq_id: 175, label_asym_id: "B" } },
                      children: [
                        {
                          kind: "representation",
                          params: { type: "ball_and_stick" },
                          children: [{ kind: "color", params: { color: "#e76f51" } }],
                        },
                        { kind: "label", params: { text: "R175H" } },
                      ],
                    },
                    {
                      kind: "component",
                      params: { selector: { label_seq_id: 248 } },
                      children: [
                        {
                          kind: "representation",
                          params: { type: "ball_and_stick" },
                          children: [{ kind: "color", params: { color: "#e76f51" } }],
                        },
                      ],
                    },
                  ],
                },
              ],
            },
          ],
        },
      ],
    },
  };

  const parsed = parseMvsjScene(JSON.stringify(sample));
  assert.equal(parsed.version, "1");
  assert.equal(parsed.title, "TP53 1TUP");
  assert.equal(parsed.format, "cif");
  assert.equal(parsed.representation, "cartoon");
  assert.equal(parsed.color, "#2a9d8f");
  assert.equal(parsed.structureUrl, "https://files.rcsb.org/download/1TUP.cif");
  assert.equal(parsed.highlights.length, 2);
  assert.deepEqual(parsed.highlights[0], {
    residue: 175,
    chain: "B",
    compId: undefined,
    representation: "ball_and_stick",
    color: "#e76f51",
    label: "R175H",
  });
  assert.equal(parsed.highlights[1].residue, 248);
  assert.equal(parsed.labels[0]?.text, "R175H");
});

test("resolveMvsjStructureUrl routes allowlisted hosts through structureProxyUrl and blocks others", () => {
  const rcsb = "https://files.rcsb.org/download/1TUP.cif";
  const af = "https://alphafold.ebi.ac.uk/files/AF-P04637-F1-model_v4.cif";
  assert.equal(resolveMvsjStructureUrl(rcsb), structureProxyUrl(rcsb));
  assert.equal(resolveMvsjStructureUrl(af), structureProxyUrl(af));
  assert.ok(resolveMvsjStructureUrl(rcsb).includes("/api/export/structure-proxy?url="));

  for (const bad of [
    "http://files.rcsb.org/download/1TUP.cif",
    "https://evil.com/1TUP.cif",
    "https://files.rcsb.org.evil.com/1TUP.cif",
    "https://user:pass@files.rcsb.org/download/1TUP.cif",
    "https://files.rcsb.org:8443/download/1TUP.cif",
    "javascript:alert(1)",
  ]) {
    assert.throws(() => resolveMvsjStructureUrl(bad));
  }
});

test("MolViewSpecView uses bundled 3Dmol with zero external CDN URLs", () => {
  const src = fs.readFileSync(path.join(webRoot, "src/components/results/molviewspec-view.tsx"), "utf-8");
  assert.ok(src.includes("/vendor/3Dmol-2.5.4.min.js"));
  for (const cdn of ["unpkg.com", "jsdelivr.net", "cdnjs.cloudflare.com", "3dmol.org"]) {
    assert.ok(!src.toLowerCase().includes(cdn), `Unexpected external CDN reference ${cdn}`);
  }
});

test("UI components wire M8 controls and FilePreview routing cleanly", () => {
  const exportMenu = fs.readFileSync(path.join(webRoot, "src/components/results/export-menu.tsx"), "utf-8");
  assert.ok(exportMenu.includes("Download Marimo notebook (.py)"));
  assert.ok(exportMenu.includes("Download Typst report (.typ)"));

  const projectPage = fs.readFileSync(path.join(webRoot, "src/app/project/page.tsx"), "utf-8");
  assert.ok(projectPage.includes("Download Reproducibility Bundle (.zip)"));
  assert.ok(projectPage.includes("Export RO-Crate (.json)"));

  const viewers = fs.readFileSync(path.join(webRoot, "src/components/results/viewers.tsx"), "utf-8");
  assert.ok(viewers.includes("Export .mvsj"));

  const preview = fs.readFileSync(path.join(webRoot, "src/components/results/file-preview.tsx"), "utf-8");
  assert.ok(preview.includes("MolViewSpecView"));
  assert.ok(preview.includes("McpAppFileView"));
  assert.ok(preview.indexOf("isMcpUiArtifact(file)") < preview.indexOf('file.kind === "html"'));
});
