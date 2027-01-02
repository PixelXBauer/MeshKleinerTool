// khronos.js -- OPTIONALE Zusatzpruefung mit dem offiziellen Khronos glTF-Validator.
// Nur aktiv, wenn im MeshKleinerTool-Ordner einmal `npm install gltf-validator` lief.
// Aufruf: node texopt/khronos.js <datei.glb>  -> eine JSON-Zeile {ok, fehler, warnungen, meldungen}
'use strict';
const fs = require('fs');
const path = require('path');

let validator;
try {
  validator = require(require.resolve('gltf-validator', { paths: [path.resolve(__dirname, '..'), process.cwd()] }));
} catch (e) {
  console.log(JSON.stringify({ ok: true, fehlt: true }));
  process.exit(0);
}

const datei = process.argv[2];
validator.validateBytes(new Uint8Array(fs.readFileSync(datei)), { maxIssues: 50 })
  .then((r) => {
    const msgs = (r.issues && r.issues.messages) || [];
    const fehler = msgs.filter((m) => m.severity === 0).map((m) => m.code + ' ' + (m.pointer || '') + ': ' + m.message);
    console.log(JSON.stringify({
      ok: r.issues.numErrors === 0,
      fehler,
      warnungen: r.issues.numWarnings,
      meldungen: msgs.slice(0, 20).map((m) => m.code),
    }));
  })
  .catch((e) => { console.log(JSON.stringify({ ok: false, fehler: ['Validator-Abbruch: ' + e] })); });
