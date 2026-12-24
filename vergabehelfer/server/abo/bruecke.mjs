// Nimmt über eine Leitung im Dateisystem Text und Antwortform entgegen und fragt damit das ChatGPT-Abo.
// Die Leitung entsteht erst nach der Anmeldung; bis dahin ist die KI im Vergabehelfer aus.
import { spawn, spawnSync } from 'node:child_process';
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { createServer } from 'node:http';
import { join } from 'node:path';

const LEITUNG = process.env.LEITUNG ?? '/leitung/abo.sock';
const AUS = ['shell_tool', 'unified_exec', 'apps', 'plugins', 'remote_plugin', 'browser_use', 'browser_use_external', 'browser_use_full_cdp_access', 'in_app_browser', 'computer_use',
  'image_generation', 'view_image', 'multi_agent', 'hooks', 'goals', 'code_mode_host', 'tool_suggest', 'skill_mcp_dependency_install', 'workspace_dependencies', 'sleep_tool', 'shell_snapshot'];
const ERLAUBT = new Set(['agent_message', 'reasoning']);
// Kommt bei jedem Start, weil code_mode_host oben abgeschaltet ist. Kein Schritt der KI.
const HINWEIS = 'Code Mode is unavailable because code-mode host is disabled';
const GRENZE = 200_000;
let laufend = 0;

function fragen({ text, schema, sekunden }) {
  const ordner = mkdtempSync('/tmp/abo-');
  const form = join(ordner, 'form.json'), ziel = join(ordner, 'antwort.json');
  writeFileSync(form, JSON.stringify(schema));
  const werte = ['exec', '--ephemeral', '--ignore-user-config', '--ignore-rules', '--skip-git-repo-check', '-s', 'read-only', '-C', ordner, '--json', '--output-schema', form, '-o', ziel,
    '-c', 'model_reasoning_effort="low"', '-c', 'web_search="disabled"', ...(process.env.ABO_MODELL ? ['-m', process.env.ABO_MODELL] : []), ...AUS.flatMap(n => ['--disable', n]), '-'];
  return new Promise((gut, schlecht) => {
    const lauf = spawn('codex', werte, { stdio: ['pipe', 'pipe', 'pipe'], detached: true });
    let zeilen = '', fehler = '';
    const ende = setTimeout(() => { try { process.kill(-lauf.pid, 'SIGKILL'); } catch {} }, Math.min(Math.max(Number(sekunden) || 60, 5), 85) * 1000);
    lauf.stdout.on('data', d => { zeilen += d; });
    lauf.stderr.on('data', d => { fehler = (fehler + d).slice(-600); });
    lauf.on('error', schlecht);
    lauf.on('close', code => {
      clearTimeout(ende);
      try {
        if (code !== 0) throw new Error(`Codex endete mit ${code}: ${fehler.replace(/\s+/g, ' ')}`);
        // Hat das Modell trotz Sperre etwas anderes getan als geantwortet, wird die Antwort verworfen.
        for (const z of zeilen.split('\n').filter(Boolean)) {
          const schritt = JSON.parse(z).item, art = schritt?.type;
          if (art === 'error' && schritt.message?.startsWith(HINWEIS)) continue;
          if (art && !ERLAUBT.has(art)) throw new Error(`Unerlaubter Schritt: ${art}`);
        }
        gut(JSON.parse(readFileSync(ziel, 'utf8')));
      } catch (e) { schlecht(e); } finally { rmSync(ordner, { recursive: true, force: true }); }
    });
    lauf.stdin.on('error', () => {});
    lauf.stdin.end(text);
  });
}

const dienst = createServer(async (anfrage, antwort) => {
  const aus = (stand, inhalt) => antwort.writeHead(stand, { 'Content-Type': 'application/json' }).end(JSON.stringify(inhalt));
  if (anfrage.method !== 'POST') return aus(405, {});
  if (laufend >= 2) return aus(429, {});
  laufend++;
  try {
    let roh = '';
    for await (const teil of anfrage) { roh += teil; if (roh.length > GRENZE) return aus(413, {}); }
    const daten = JSON.parse(roh);
    if (typeof daten.text !== 'string' || typeof daten.schema !== 'object' || !daten.schema) return aus(400, {});
    aus(200, await fragen(daten));
  } catch (e) {
    console.error(new Date().toISOString(), e.message);
    if (!antwort.headersSent) aus(502, {});
  } finally { laufend--; }
});

const angemeldet = () => spawnSync('codex', ['login', 'status'], { timeout: 20_000 }).status === 0;
function beginnen() {
  if (!angemeldet()) return setTimeout(beginnen, 20_000);
  process.umask(0o007);
  rmSync(LEITUNG, { force: true });
  dienst.listen(LEITUNG, () => console.error('Brücke bereit'));
}
rmSync(LEITUNG, { force: true });
console.error('Wartet auf Anmeldung, falls nötig');
beginnen();
for (const s of ['SIGTERM', 'SIGINT']) process.on(s, () => { rmSync(LEITUNG, { force: true }); process.exit(0); });
