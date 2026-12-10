#!/usr/bin/env bash
# Phase 0 documentation consistency gate. Exits non-zero on any failure.
set -uo pipefail
cd "$(dirname "$0")/.."

fail=0
pass() { printf '  PASS  %s\n' "$1"; }
bad()  { printf '  FAIL  %s\n' "$1"; fail=1; }

echo "[1] Required documents exist and are non-empty"
required=(README.md CLAUDE.md CHANGELOG.md .gitignore
  docs/PRODUCT_REQUIREMENTS.md docs/ARCHITECTURE.md docs/REQUIREMENT_TRACEABILITY.md
  docs/API.md docs/DATABASE.md docs/AI_ENGINE_REGISTRY.md docs/AI_PIPELINE.md
  docs/GEOMETRY_PROCESSING.md docs/SCENE_AND_ASSEMBLY.md docs/SECURITY.md
  docs/TESTING.md docs/DEPLOYMENT.md docs/DEVELOPMENT_SETUP.md docs/TROUBLESHOOTING.md
  docs/IMPLEMENTATION_PLAN.md docs/DECISIONS.md docs/adr/README.md
  docs/phase-reports/PHASE_0_REPORT.md)
for f in "${required[@]}"; do [[ -s "$f" ]] && pass "$f" || bad "missing or empty: $f"; done

echo "[2] Every requirement ID is in the traceability matrix"
ids=$(grep -oE '^\| (POL|FR|NFR|IN|ENG|PUR|STR|ASM|GEO|STL|EXP|QR|JOB|SEC|UX|OPS|BEN|DOC)-[0-9]+' docs/PRODUCT_REQUIREMENTS.md | sed 's/^| //' | sort -u)
count=0; missing=0
for id in $ids; do
  count=$((count+1))
  grep -qE "^\| ${id} \|" docs/REQUIREMENT_TRACEABILITY.md || { bad "untraced: $id"; missing=$((missing+1)); }
done
[[ $count -gt 0 && $missing -eq 0 ]] && pass "$count requirement IDs traced"
[[ $count -eq 0 ]] && bad "no requirement IDs found"

echo "[3] Traceability has no IDs absent from requirements"
for id in $(grep -oE '^\| [A-Z]+-[0-9]+' docs/REQUIREMENT_TRACEABILITY.md | sed 's/^| //' | sort -u); do
  grep -qE "^\| ${id} \|" docs/PRODUCT_REQUIREMENTS.md || bad "orphan trace row: $id"
done
pass "orphan check complete"

echo "[4] Every referenced ADR exists"
for n in $(grep -rhoE 'ADR-[0-9]{4}' README.md CLAUDE.md docs | sort -u | sed 's/ADR-//'); do
  ls docs/adr/"$n"-*.md >/dev/null 2>&1 && pass "ADR-$n" || bad "ADR-$n referenced but missing"
done

echo "[5] Every referenced decision D-xx exists"
for d in $(grep -rhoE '\bD-[0-9]{2}\b' README.md CLAUDE.md docs | sort -u); do
  grep -qE "^\| ${d} \|" docs/DECISIONS.md || bad "$d referenced but not defined"
done
pass "decision references checked"

echo "[6] Terminology consistency"
terms=(3D_PRINT GAMING_REALTIME WEBSITE_GLTF ANIMATION_RIGGING AR_VR GENERAL_EDITABLE
  SINGLE_MESH SEPARATE_PARTS HYBRID_ASSEMBLY ARTICULATED_ASSEMBLY
  CREATED INPUT_VALIDATION QUEUED INFERENCE_RUNNING GEOMETRY_PROCESSING QUALITY_CHECK EXPORTING SUCCEEDED FAILED CANCELLED EXPIRED)
for t in "${terms[@]}"; do
  grep -rqw "$t" docs/PRODUCT_REQUIREMENTS.md docs/AI_PIPELINE.md docs/GEOMETRY_PROCESSING.md docs/SCENE_AND_ASSEMBLY.md \
    && pass "$t" || bad "term not found in core docs: $t"
done
# common misspellings that would signal drift
if grep -rqE 'THREE_D_PRINT|3DPRINT|WEB_GLTF|SINGLEMESH|INFERENCE_PROCESSING' docs; then bad "variant spelling found"; else pass "no variant spellings"; fi

echo "[7] No duplicate ADR folder"
n=$(find docs -maxdepth 1 -type d -iname adr | wc -l | tr -d ' ')
[[ "$n" == "1" ]] && pass "single docs/adr" || bad "found $n adr folders"

echo "[8] No secrets, env files or weights in files git would track"
# Only files that are committed or would be committed (respects .gitignore), so local
# .venv/, node_modules/ and an ignored .env are not scanned. Outside a git checkout
# (e.g. a copied tree), fall back to scanning everything except dependency folders.
if git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  tracked=$(git ls-files --cached --others --exclude-standard)
else
  tracked=$(find . -type f -not -path './.git/*' -not -path '*/node_modules/*' -not -path './.venv/*' -not -path '*/.next/*' | sed 's|^\./||')
fi
hits=$(printf '%s\n' "$tracked" | grep -E '(^|/)\.env(\..+)?$|\.(safetensors|ckpt|pth|pt|pem|key)$' | grep -v '\.env\.example$' || true)
[[ -z "$hits" ]] && pass "no env files, keys or weights" || bad "found: $hits"
secret_re='(AKIA[0-9A-Z]{16}|hf_[A-Za-z0-9]{30,}|sk-[A-Za-z0-9]{20,}|-----BEGIN [A-Z ]*PRIVATE KEY)'
leaks=$(printf '%s\n' "$tracked" | while IFS= read -r f; do [[ -f "$f" ]] && grep -IlE "$secret_re" "$f"; done || true)
[[ -z "$leaks" ]] && pass "no secret patterns" || bad "possible secret pattern in: $leaks"

echo
if [[ $fail -eq 0 ]]; then echo "PHASE 0 VERIFICATION: PASS"; else echo "PHASE 0 VERIFICATION: FAIL"; fi
exit $fail
